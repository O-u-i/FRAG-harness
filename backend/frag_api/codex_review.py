"""Pending reviews belong only to their original in-flight tool invocation."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from time import monotonic
from uuid import uuid4

from frag_api.errors import PolicyRejectedError, RuntimeConflictError
from frag_api.main import ERROR_CODES
from frag_api.request_spec import canonical_json
from frag_api.schemas.native import CompleteInput, ToolRun
from frag_api.services.evidence_tools import MAX_PACK_BYTES, MAX_PENDING, PREVIEW_SECONDS


@dataclass(frozen=True, repr=False)
class Review:
    tool: str
    payload: str
    digest: str
    size: int
    deadline: float
    decision: asyncio.Future


class CodexReviews:
    def __init__(self, tools, *, timeout=PREVIEW_SECONDS):
        self.tools = tools
        self.timeout = timeout
        self.open = {}
        self.active = 0
        self.revision = 0
        self.preparing = set()

    async def drain(self):
        await asyncio.gather(*self.preparing, return_exceptions=True)

    def current(self, run_id):
        review = self.open.get(run_id)
        if review is None or review.decision.done() or monotonic() >= review.deadline:
            raise RuntimeConflictError()
        return review

    def queue(self):
        return [{"runId": run_id, "tool": review.tool}
            for run_id, review in self.open.items() if not review.decision.done() and monotonic() < review.deadline]

    def preview(self, run_id):
        review = self.current(run_id)
        return {"runId": run_id, "tool": review.tool, "payload": review.payload,
            "digest": review.digest, "bytes": review.size}

    def decide(self, run_id, digest, approve):
        review = self.current(run_id)
        if digest != review.digest or type(approve) is not bool:
            raise PolicyRejectedError()
        review.decision.set_result(approve)

    def fail_late_preparation(self, task, status, code):
        if not task.cancelled() and task.exception() is None:
            self.tools.finish_without_pack(task.result()["runId"], status, code, missing_ok=True)

    async def invoke(self, name, value, *, caller_open):
        if self.active >= MAX_PENDING or len(self.preparing) >= MAX_PENDING:
            raise PolicyRejectedError()
        self.active += 1
        run_id = None
        deadline = monotonic() + self.timeout
        status, code = "failed", "TOOL_RESULT_FAILED"
        action = {"frag_search": self.tools.search, "frag_read": self.tools.read, "frag_fc_read": self.tools.fc_read}[name]
        prepare = asyncio.create_task(asyncio.to_thread(action, value))
        self.preparing.add(prepare)
        prepare.add_done_callback(self.preparing.discard)
        try:
            async with asyncio.timeout(self.timeout):
                try:
                    pack = await asyncio.shield(prepare)
                except Exception as error:
                    self.tools.repository.save(ToolRun(id=uuid4().hex, tool=name, input={},
                        status="failed", createdAt=datetime.now(timezone.utc).isoformat(),
                        errorCode=ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1]))
                    raise
                run_id = pack["runId"]
                payload = canonical_json(pack)
                data = payload.encode("utf-8")
                if len(data) > MAX_PACK_BYTES:
                    raise PolicyRejectedError()
                digest = sha256(data).hexdigest()
                decision = asyncio.get_running_loop().create_future()
                self.open[run_id] = Review(name, payload, digest, len(data), deadline, decision)
                if not await decision:
                    status, code = "cancelled", None
                    return None
                release = await asyncio.to_thread(self.tools.check_completion,
                    CompleteInput(runId=run_id, approvedDigest=digest))
                if monotonic() >= deadline:
                    raise TimeoutError()
                if canonical_json(release[1].pack) != payload:
                    raise PolicyRejectedError()
                # Refuse an observed disconnect even if revalidation and EOF
                # completed in the same event-loop cycle.
                if not caller_open():
                    status, code = "cancelled", None
                    return None
                # After commit, the Run does not prove native receipt.
                self.tools.release(*release)
                status = "completed"
                return payload
        except TimeoutError:
            status, code = "interrupted", "PREVIEW_EXPIRED"
            return None
        except asyncio.CancelledError:
            status, code = "cancelled", None
            raise
        except Exception as error:
            code = ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1]
            raise
        finally:
            self.active -= 1
            self.revision += 1
            if run_id:
                self.open.pop(run_id, None)
                if status != "completed":
                    self.tools.finish_without_pack(run_id, status, code, missing_ok=True)
            elif not prepare.done():
                prepare.add_done_callback(lambda task: self.fail_late_preparation(task, status, code))
            else:
                self.fail_late_preparation(prepare, status, code)
