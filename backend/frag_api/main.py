"""Private evidence and management API; never exposed to a browser."""
from asyncio import get_running_loop
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import hmac
from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from frag_api import errors
from frag_api.fc_connection import authorized_records, configured_reader, import_configuration, ensure_bundled_reader
from frag_api.fc_reader import _checked_package
from frag_api.request_spec import fingerprint, strict_json
from frag_api.repositories.tool_store import ToolStore
from frag_api.repositories.workflow_store import WorkflowStore
from frag_api.schemas import memory as m
from frag_api.schemas.native import SourceProfile, SearchInput, ReadInput, FcInput, CompleteInput, ToolRun, RunLookupInput, PlanConfirmationInput
from frag_api.services.context_source_service import ContextSourceError
from frag_api.services.evidence_tools import EvidenceTools, PREVIEW_SECONDS
from frag_api.services.runtime_policy import redact_value

VERSION = "1.16.0"
ERROR_CODES = {
    errors.PolicyRejectedError: (403, "POLICY_REJECTED"),
    errors.RuntimeConflictError: (409, "REVISION_CONFLICT"),
    errors.RuntimeNotFoundError: (404, "NOT_FOUND"),
    errors.RagIndexNotReadyError: (409, "INDEX_NOT_BUILT"),
    errors.RagIndexStaleError: (409, "INDEX_STALE_REFRESH_REQUIRED"),
    errors.RagIndexBuildError: (409, "INDEX_INVALID_REBUILD_REQUIRED"),
    errors.PluginValidationError: (409, "FC_ARTIFACT_OR_CONFIG_INVALID"),
    ContextSourceError: (422, "SOURCE_UNREADABLE"),
    ValidationError: (422, "INVALID_INPUT"),
    ValueError: (422, "INVALID_INPUT"),
}

def error_reply(error):
    status, code = ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))
    return JSONResponse({"error": {"code": code}}, status_code=status)

def create_app(state: Path, secret: str, *, installation: Path | None = None, check_source_root=None,
        allow_finance_core=True):
    if len(secret) < 32:
        raise ValueError("An ephemeral extension token is required.")
    store = ToolStore(state / "runtime.sqlite3")
    try:
        if installation is not None and allow_finance_core:
            # Obtain the project's sole-owner lease before changing reader files.
            ensure_bundled_reader(installation, state)
        fc = configured_reader(state) if allow_finance_core else None
        fc_state = ('connected' if fc else 'connection_required') if allow_finance_core and _checked_package(state / 'plugins', 'finance-core') else 'not_installed_or_disabled'
    except (errors.PluginValidationError, OSError, ValueError):
        fc, fc_state = None, "connection_required"
    tools = EvidenceTools(store, state / "rag/native", fc)
    workflows = WorkflowStore(store)
    expiry_timers = {}
    selection_nonce = uuid4().hex

    def schedule_expiry(run_id):
        def expire():
            expiry_timers.pop(run_id, None)
            tools.expire_preview(run_id)
        expiry_timers[run_id] = get_running_loop().call_later(PREVIEW_SECONDS, expire)

    def clear_expiry(run_id):
        timer = expiry_timers.pop(run_id, None)
        if timer:
            timer.cancel()

    def connection_revision(candidate, options):
        # Opaque, process-scoped management reference; never expose a credential digest.
        return fingerprint([selection_nonce, candidate.approval_binding,
            options["workspace"], options["readGrant"], options["items"]])

    def connection_metadata(candidate, options):
        return redact_value({**options, 'approvalCurrent': store.fc_approval_binding() == candidate.approval_binding,
            'connectionRevision': connection_revision(candidate, options)},
            tools.redaction_secrets)

    @asynccontextmanager
    async def lifespan(_):
        try:
            yield
        finally:
            for timer in expiry_timers.values():
                timer.cancel()
            store.close()
    app = FastAPI(title="FRAG Evidence Tools", version=VERSION, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url=None)
    app.state.tools = tools
    app.state.workflows = workflows
    @app.middleware("http")
    async def private_api(request: Request, call_next):
        if request.headers.get("origin") or not hmac.compare_digest(request.headers.get("authorization", ""), "Bearer " + secret):
            return JSONResponse({"error": {"code": "PRIVATE_EXTENSION_API"}}, status_code=403)
        body = bytearray()
        async for part in request.stream():
            body.extend(part)
            if len(body) > 64 * 1024:
                return JSONResponse({"error": {"code": "INPUT_TOO_LARGE"}}, status_code=413)
        request._body = bytes(body)
        try:
            return await call_next(request)
        except Exception as error:
            return error_reply(error)
    @app.post("/api/tools/{name}")
    async def invoke(name: str, request: Request):
        body = strict_json(await request.body())
        if name == "complete":
            complete = CompleteInput.model_validate(body)
            try:
                if complete.cancelled or complete.failure:
                    return tools.complete(complete)
                prepared = await run_in_threadpool(tools.check_completion, complete)
                # Let a cancellation request win while evidence is revalidated. After the
                # serialized commit cancellation cannot undo handoff or imply consumption.
                if await request.is_disconnected():
                    tools.finish_without_pack(complete.run_id, "cancelled", missing_ok=True)
                    raise errors.RuntimeConflictError()
                return tools.release(*prepared)
            except Exception as error:
                tools.finish_without_pack(complete.run_id, "failed",
                    ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1], missing_ok=True)
                raise
            finally:
                clear_expiry(complete.run_id)
        schemas = {"frag_search": SearchInput, "frag_read": ReadInput, "frag_fc_read": FcInput}
        methods = {"frag_search": tools.search, "frag_read": tools.read, "frag_fc_read": tools.fc_read}
        if name not in schemas:
            raise errors.RuntimeNotFoundError()
        value = schemas[name].model_validate(body)
        try:
            pack = await run_in_threadpool(methods[name], value)
        except Exception as error:
            store.save(ToolRun(id=uuid4().hex, tool=name, input={},
                createdAt=datetime.now(timezone.utc).isoformat(), status="failed",
                errorCode=ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1]))
            raise
        schedule_expiry(pack["runId"])
        if await request.is_disconnected():
            tools.finish_without_pack(pack["runId"], "cancelled", missing_ok=True)
            clear_expiry(pack["runId"])
            raise errors.RuntimeConflictError()
        return pack
    @app.post("/api/manage/{action}")
    async def manage(action: str, request: Request):
        nonlocal fc_state
        body = strict_json(await request.body())
        if not isinstance(body, dict):
            raise ValueError()
        if action == "overview" and not body:
            tools.expire_previews()
            memory = tools.memory.records()
            with store.connection() as db:
                records = [{**item.model_dump(by_alias=True), "legacyReadOnly": not bool(db.execute("SELECT 1 FROM tool_runs WHERE id=?", (item.provenance_run_id,)).fetchone())} for item in memory]
            state_label = fc_state
            if tools.fc is not None:
                try:
                    tools.fc.check_file()
                    state_label = ("saved_authorization" if tools.fc.approval_binding == store.fc_approval_binding()
                        else "connected_selection_required")
                except (errors.PluginValidationError, OSError):
                    state_label = "connection_required"
            return {"version": VERSION, "sources": store.profiles(), "runs": store.runs(),
                "memory": records, "fcState": state_label, "workflowReceipts": workflows.receipts(),
                "recommendations": {"available": False, "reasonCode": "CARRIER_UNAVAILABLE"}}
        if action == 'fc-connection-import' and set(body) == {'configuration'}:
            candidate, options = import_configuration(state, body['configuration'])
            tools.fc = candidate
            tools.redaction_secrets = tuple(dict.fromkeys((*tools.redaction_secrets, candidate.secret)))
            return connection_metadata(candidate, options)
        if action == 'fc-connection-check' and not body:
            if tools.fc is None:
                raise errors.PluginValidationError()
            return connection_metadata(tools.fc, tools.fc.connection_options())
        if action == "run-get":
            return store.get(RunLookupInput.model_validate(body).run_id)
        if action == "plan-confirm":
            return tools.confirm_plan(PlanConfirmationInput.model_validate(body))
        if action == "source-save":
            connection = body.pop("connectionRevision", None)
            profile = SourceProfile.model_validate(body)
            binding = None
            if profile.kind == "local":
                if connection is not None:
                    raise errors.PolicyRejectedError()
                if check_source_root is not None:
                    check_source_root(Path(profile.root))
                from frag_api.services.source_index import SourceIndex
                SourceIndex(profile, tools.index_root)
            elif profile.enabled:
                candidate = tools.fc
                if profile.fc_selection is None or candidate is None:
                    raise errors.PolicyRejectedError()
                options = candidate.connection_options()
                if connection != connection_revision(candidate, options):
                    raise errors.RuntimeConflictError()
                if set(authorized_records(options, profile.fc_selection)) != set(profile.fc_selection.record_ids):
                    raise errors.PolicyRejectedError()
                binding = candidate.approval_binding
            return store.save_profile(profile, fc_binding=binding)
        if action in {"source-status", "source-build"} and set(body) == {"sourceId"} and isinstance(body["sourceId"], str):
            index = tools.index(body["sourceId"])
            return index.build() if action == "source-build" else index.status()
        if action == "memory-candidate":
            return tools.memory.candidate(m.MemoryCandidateRequest.model_validate(body))
        if action == "memory-conflict":
            return tools.memory.conflict(m.MemoryConflictRequest.model_validate(body))
        if action == "memory-resolve":
            return tools.memory.conflict(m.MemoryConflictResolutionRequest.model_validate(body), resolve=True)
        if action == "memory-recommend":
            value = m.MemoryRecommendRequest.model_validate(body)
            return tools.memory.recommend(value.query, tools.memory.sources(store.get(value.run_id)))
        if action.startswith("memory-") and isinstance(body.get("memoryId"), str):
            memory_id = body.pop("memoryId")
            if action == "memory-versions" and not body:
                return tools.memory.versions(memory_id)
            if action == "memory-revise":
                return tools.memory.revise(memory_id, m.MemoryRevisionRequest.model_validate(body))
            if action == "memory-promote":
                return tools.memory.promote(memory_id, m.MemoryPromotionRequest.model_validate(body))
            if action == "memory-retire":
                return tools.memory.retire(memory_id, m.MemoryVersionRequest.model_validate(body))
        raise errors.PolicyRejectedError()
    @app.get("/api/health")
    def health():
        return {"service": "frag-harness", "serviceVersion": VERSION}
    return app
