"""FRAG Codex Host: human management on inherited pipes, delivery on loopback."""
import argparse
import asyncio
from contextlib import suppress
import ctypes
import hmac
import os
from pathlib import Path
from secrets import token_hex
import stat
import sys
from uuid import uuid4

import httpx
from frag_api.codex_protocol import (
    HEX, MAX_INPUT_BYTES, MAX_WIRE_BYTES, open_identity, project_paths,
    proof, publish_endpoint, receive, send, tool_arguments,
)
from frag_api.codex_review import CodexReviews
from frag_api.errors import PolicyRejectedError
from frag_api.fc_connection import MAX_CONFIGURATION_BYTES
from frag_api.host import no_links, separate
from frag_api.main import VERSION, ERROR_CODES, create_app
from frag_api.request_spec import canonical_json, strict_json

MANAGEMENT = frozenset({
    "overview", "run-get", "plan-confirm", "source-save", "source-status", "source-build",
    "fc-connection-check", "memory-candidate", "memory-conflict", "memory-resolve", "memory-recommend",
    "memory-versions", "memory-revise", "memory-promote", "memory-retire",
})
PREFERENCES = {"theme": "system", "density": "compact", "motion": True, "runLimit": 50, "advanced": False}


def read_configuration_file(filename):
    path = Path(filename)
    no_links(path)

    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                stat.S_ISREG(info.st_mode), info.st_nlink)

    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_CONFIGURATION_BYTES:
        raise PolicyRejectedError()
    expected = stamp(before)
    with path.open("rb") as file:
        opened = os.fstat(file.fileno())
        if stamp(opened) != expected:
            raise PolicyRejectedError()
        content = file.read(MAX_CONFIGURATION_BYTES + 1)
        current, after = os.fstat(file.fileno()), path.lstat()
        # Windows can report different ctimes for the path and the open handle.
        if (len(content) != before.st_size or stamp(current) != expected or stamp(after) != expected
                or opened.st_ctime_ns != current.st_ctime_ns or before.st_ctime_ns != after.st_ctime_ns):
            raise PolicyRejectedError()
    return content.decode("utf-8-sig")


def has_management_pipe():
    if os.name != "nt":
        return stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode)
    import msvcrt
    get_file_type = ctypes.windll.kernel32.GetFileType
    get_file_type.argtypes = [ctypes.c_void_p]
    return get_file_type(msvcrt.get_osfhandle(sys.stdin.fileno())) == 3


class CodexHost:
    def __init__(self, workspace, state, installation, *, enable_fc=False, review_timeout=None):
        self.workspace, self.state, self.installation = workspace, state, installation
        self.enable_fc = enable_fc
        self.key = token_hex(32)
        management_key = token_hex(32)
        self.api = create_app(state, management_key, installation=installation if enable_fc else None,
            check_source_root=self.check_source_root, allow_finance_core=enable_fc)
        self.management_key = management_key
        self.reviews = CodexReviews(self.api.state.tools, **({} if review_timeout is None else {"timeout": review_timeout}))
        self.handlers = set()
        self.preferences = dict(PREFERENCES)

    def check_source_root(self, root):
        no_links(root)
        root = root.resolve(strict=True)
        if not root.is_dir() or not all(separate(root, path) for path in (self.workspace, self.state.parent.parent, self.installation)):
            raise PolicyRejectedError()

    async def manage(self, action, body):
        if not isinstance(body, dict):
            raise ValueError()
        if action == "review-queue" and not body:
            return {"pending": self.reviews.queue(), "revision": self.reviews.revision}
        if action == "review-preview" and set(body) == {"runId"}:
            return self.reviews.preview(body["runId"])
        if action == "review-decision" and set(body) == {"runId", "digest", "approve"}:
            self.reviews.decide(body["runId"], body["digest"], body["approve"])
            return {"recorded": True}
        if action == "locations-info" and not body:
            return {"stateRoot": str(self.state), "hostRoot": str(self.installation),
                "storageRoot": str(self.state.parent), "storageSource": "FRAG for Codex",
                "runtimeDatabase": str(self.state / "runtime.sqlite3"), "indexRoot": str(self.state / "rag/native"),
                "evidenceMaxTokens": 0}
        if action == "ui-preferences-read" and not body:
            return self.preferences
        if action == "ui-preferences-save" and set(body) == set(PREFERENCES):
            if (body["theme"] not in ("system", "dracula", "living") or body["density"] not in ("compact", "comfortable")
                    or type(body["motion"]) is not bool or type(body["advanced"]) is not bool
                    or type(body["runLimit"]) is not int or body["runLimit"] not in (25, 50, 100, 200)):
                raise ValueError()
            self.preferences = body
            return body
        if action == "fc-import-file" and self.enable_fc and set(body) == {"path"}:
            path = Path(body["path"])
            if path.is_relative_to(self.workspace) or path.is_relative_to(self.installation):
                raise PolicyRejectedError()
            action, body = "fc-connection-import", {"configuration": read_configuration_file(path)}
        elif action not in MANAGEMENT or (action.startswith("fc-") and not self.enable_fc):
            raise PolicyRejectedError()
        # Some management operations call the reader or build a large index. Run
        # off the owning loop so tool disconnects/deadlines can still be observed.
        async def request():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.api),
                    base_url="http://frag.internal", headers={"authorization": "Bearer " + self.management_key}) as local:
                response = await local.post("/api/manage/" + action, json=body)
                return {"value": response.json()} if response.is_success else {"error": response.json()["error"]["code"]}
        return await asyncio.to_thread(lambda: asyncio.run(request()))

    async def client(self, reader, writer):
        handler = asyncio.current_task()
        if len(self.handlers) >= 48:
            writer.close()
            return
        self.handlers.add(handler)
        delivery = closed = None
        try:
            async with asyncio.timeout(5):
                hello = await receive(reader)
                nonce = hello["nonce"]
                if set(hello) != {"nonce"} or not isinstance(nonce, str) or not HEX.fullmatch(nonce):
                    return
                challenge = token_hex(32)
                await send(writer, {"challenge": challenge, "proof": proof(self.key, "host", nonce, challenge)})
                request = await receive(reader)
                if set(request) != {"tool", "arguments", "proof"} or not hmac.compare_digest(
                        request["proof"], proof(self.key, "call", nonce, challenge,
                            canonical_json([request["tool"], request["arguments"]]))):
                    return
            name = request["tool"]
            try:
                value = tool_arguments(name, request["arguments"], enable_fc=self.enable_fc)
                closed = asyncio.create_task(reader.read(1))
                delivery = asyncio.create_task(self.reviews.invoke(name, value,
                    caller_open=lambda: not (closed.done() or reader.at_eof())))
                ready, _ = await asyncio.wait((delivery, closed), return_when=asyncio.FIRST_COMPLETED)
                if closed in ready:
                    return
                payload = delivery.result()
                response = {"payload": payload} if payload is not None else {"error": "FRAG_REVIEW_CANCELLED_OR_EXPIRED"}
            except Exception as error:
                response = {"error": ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1]}
            await send(writer, response)
        except (OSError, ValueError, KeyError, TypeError, TimeoutError):
            pass
        finally:
            for task in (delivery, closed):
                if task:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()
            self.handlers.discard(handler)

    async def run(self, identity):
        async with self.api.router.lifespan_context(self.api):
            server = await asyncio.start_server(self.client, "127.0.0.1", 0, limit=MAX_WIRE_BYTES)
            async with server:
                path = publish_endpoint(self.state, identity, server.sockets[0].getsockname()[1], self.key)
                try:
                    await self.human_pipe()
                finally:
                    server.close()
                    handlers = self.handlers.copy()
                    for handler in handlers:
                        handler.cancel()
                    await asyncio.gather(*handlers, return_exceptions=True)
                    await self.reviews.drain()
                    path.unlink(missing_ok=True)

    async def human_pipe(self):
        # This pipe is inherited by the trusted native window, not by Codex.
        while line := await asyncio.to_thread(sys.stdin.buffer.readline, MAX_INPUT_BYTES + 1):
            serial = None
            try:
                if len(line) > MAX_INPUT_BYTES or not line.endswith(b"\n"):
                    return
                value = strict_json(line)
                serial = value["id"]
                if type(serial) is not int or set(value) != {"id", "action", "body"}:
                    raise ValueError()
                result = await self.manage(value["action"], value["body"])
                if not (isinstance(result, dict) and ("value" in result or "error" in result)):
                    result = {"value": result}
            except Exception as error:
                result = {"error": ERROR_CODES.get(type(error), (500, "LOCAL_OPERATION_FAILED"))[1]}
            sys.stdout.buffer.write(canonical_json({"id": serial, **result}).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workspace", "private-root", "installation"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--enable-fc", action="store_true")
    args = parser.parse_args()
    try:
        workspace, state, identity = project_paths(args.workspace, args.private_root, args.installation)
        if not has_management_pipe():
            raise PolicyRejectedError()
        open_identity(state, identity)
        asyncio.run(CodexHost(workspace, state, args.installation, enable_fc=args.enable_fc).run(identity))
    except Exception:
        print(f"FRAG {VERSION}: private Codex Host unavailable.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
