import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
import os
import sys
from threading import Event
from types import SimpleNamespace

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

from frag_api import codex_review
from frag_api.codex_host import CodexHost, read_configuration_file
from frag_api.codex_mcp import call
from frag_api.codex_protocol import MAX_WIRE_BYTES, endpoint, open_identity, project_paths, publish_endpoint, receive, send, tool_arguments
from frag_api.errors import PolicyRejectedError, RuntimeConflictError
from frag_api.request_spec import strict_json
from frag_api.services.evidence_tools import MAX_PACK_BYTES


def project(tmp_path, name):
    root = tmp_path / name
    (root / ".git").mkdir(parents=True)
    return root


async def until(check, timeout=8):
    async with asyncio.timeout(timeout):
        while not (value := check()):
            await asyncio.sleep(.02)
    return value


def text(result):
    assert len(result.content) == 1 and result.content[0].type == "text"
    assert result.structuredContent is None
    return result.content[0].text


@asynccontextmanager
async def client(root, private, install, flags=(), *, raw=False, cwd=None):
    pythonpath = str(Path(__file__).resolve().parents[1])
    connection = StdioServerParameters(command=sys.executable, cwd=str(cwd or root),
        args=["-B", "-X", "utf8", "-m", "frag_api.codex_mcp", "--workspace", str(root),
            "--private-root", str(private), "--installation", str(install), *flags],
        env={"PYTHONPATH": pythonpath, "PYTHON_DOTENV_DISABLED": "1"})
    async with stdio_client(connection) as (reader, writer):
        async with ClientSession(reader, writer) as mcp:
            await mcp.initialize()
            yield (mcp, writer) if raw else mcp


async def prepare(scope, host):
    (scope / "out-of-scope.md").write_text("orchard false synthetic detail", encoding="utf8")
    fixture = scope / "plan.md"
    fixture.write_text("# Orchard\n" + "Synthetic orchard apple café 苹果 🍎. " * 342, encoding="utf8")
    assert not (await host.manage("source-save", {"id": "kb", "root": str(scope), "approved": True,
        "includedPaths": ["plan.md"]})).get("error")
    assert (await host.manage("source-build", {"sourceId": "kb"}))["value"]["documentCount"] == 1
    return fixture


async def handoff(mcp, host, tool, args, *, approve=True):
    before = set(host.reviews.open)
    pending = asyncio.create_task(mcp.call_tool(tool, args))
    key = await until(lambda: next(iter(set(host.reviews.open) - before), None))
    queue = await host.manage("review-queue", {})
    assert queue["pending"] == [{"runId": key, "tool": tool}]
    exact = await host.manage("review-preview", {"runId": key})
    assert exact["bytes"] == len(exact["payload"].encode("utf-8"))
    assert exact["digest"] == sha256(exact["payload"].encode("utf-8")).hexdigest()
    with pytest.raises(PolicyRejectedError):
        await host.manage("review-decision", {"runId": key, "digest": "0" * 64, "approve": True})
    assert not pending.done()
    decision = {"runId": key, "digest": exact["digest"], "approve": approve}
    assert await host.manage("review-decision", decision) == {"recorded": True}
    result = await pending
    return exact, result


@pytest.mark.parametrize("changes_during_read", [False, True])
def test_import_compares_change_times_only_within_the_same_stat_source(tmp_path, monkeypatch, changes_during_read):
    path = tmp_path / "connection.env"
    text = 'FINANCE_CORE_PLUGIN_RECORDS_JSON={"synthetic-vault":[]}\n'
    path.write_bytes(text.encode("utf-8-sig"))
    path_info = path.lstat()
    native_fstat = os.fstat
    observations = 0

    def fstat(fd):
        nonlocal observations
        info = native_fstat(fd)
        if not os.path.samestat(info, path_info):
            return info
        observations += 1
        # Windows can report a different ctime for the handle of the same file.
        return os.stat_result(info, {"st_mtime_ns": info.st_mtime_ns,
            "st_ctime_ns": path_info.st_ctime_ns + (observations if changes_during_read else 1)})

    monkeypatch.setattr(os, "fstat", fstat)
    if changes_during_read:
        with pytest.raises(PolicyRejectedError):
            read_configuration_file(path)
        assert observations == 2
    else:
        assert read_configuration_file(path) == text


@pytest.mark.parametrize("enable_fc", [False, True])
def test_mcp_stdio_catalog_and_gated_handoff(tmp_path, enable_fc):
    async def run():
        root = project(tmp_path, "dedicated")
        private, install, scope = [tmp_path/name for name in ("private-state", "installation", "sources")]
        install.mkdir()
        scope.mkdir()
        workspace, state, identity = project_paths(root, private, install)
        open_identity(state, identity)
        host = CodexHost(workspace, state, install, enable_fc=enable_fc)
        repo = host.api.state.tools.repository
        flags = ["--enable-fc"] if enable_fc else []
        async with host.api.router.lifespan_context(host.api):
            server = await asyncio.start_server(host.client, "127.0.0.1", 0, limit=MAX_WIRE_BYTES)
            async with server:
                port = server.sockets[0].getsockname()[1]
                publish_endpoint(state, identity, port, host.key)
                await prepare(scope, host)
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                await send(writer, {"action": "overview", "body": {}})
                assert await reader.read() == b""
                writer.close()
                await writer.wait_closed()
                assert await host.manage("source-save", {"id": "bad", "root": str(private), "approved": True}) == {
                    "error": "POLICY_REJECTED"}
                async with client(root, private, install, flags) as mcp:
                    names = {tool.name for tool in (await mcp.list_tools()).tools}
                    assert names == {"frag_search", "frag_read"} | ({"frag_fc_read"} if enable_fc else set())
                    for name, args in [("review-queue", {}), ("source-build", {"sourceId": "kb"}),
                            ("frag_search", {"query": "orchard", "chatId": "untrusted", "resumeCode": "do-not-echo"})]:
                        result = await mcp.call_tool(name, args)
                        assert result.isError and text(result) == "INVALID_INPUT_OR_TOOL"
                    assert not host.reviews.queue()
                    async with client(root, private, install, flags) as other_chat:
                        pending = asyncio.create_task(mcp.call_tool("frag_search", {"query": "orchard"}))
                        key = await until(lambda: next(iter(host.reviews.open), None))
                        exact = host.reviews.preview(key)
                        first_id = strict_json(exact["payload"])["evidence"][0]["evidenceId"]
                        blocked = await other_chat.call_tool("frag_read", {"searchRunId": key,
                            "evidenceIds": [first_id]})
                        assert blocked.isError and text(blocked) == "POLICY_REJECTED"
                        assert not pending.done()
                        host.reviews.decide(key, exact["digest"], True)
                        result = await pending
                    assert not result.isError and text(result) == exact["payload"]
                    search = strict_json(text(result))
                    assert search["evidence"] and {item["relativePath"] for item in search["evidence"]} == {"plan.md"}
                    assert "false synthetic detail" not in text(result)
                    assert repo.get(exact["runId"]).result_digest == exact["digest"]
                    assert repo.get(exact["runId"]).output_tokens is None
                    evidence = search["evidence"][0]["evidenceId"]
                    assert (await host.manage("plan-confirm", {"runId": exact["runId"], "evidenceId": evidence,
                        "confirmed": True}))["value"]["confirmedPlans"]
                    confirmed, result = await handoff(mcp, host, "frag_search", {"query": "orchard"})
                    ep = strict_json(text(result))["evidence"][0]["evidenceId"]
                    exact, result = await handoff(mcp, host, "frag_read", {"searchRunId": confirmed["runId"],
                        "evidenceIds": [ep], "requireCompletePlan": True})
                    assert not result.isError and text(result) == exact["payload"]
                    assert 15 * 1024 < exact["bytes"] <= MAX_PACK_BYTES
                    pack = strict_json(text(result))
                    assert pack["requiredEvidenceIds"] == [item["evidenceId"] for item in pack["evidence"]]
                    assert "苹果 🍎" in pack["evidence"][0]["text"]
                    with pytest.raises(RuntimeConflictError):
                        await host.manage("review-decision", {"runId": exact["runId"], "digest": exact["digest"], "approve": True})
                    other = project(tmp_path, "other")
                    async with client(other, private, install) as other_mcp:
                        blocked = await other_mcp.call_tool("frag_read", {"searchRunId": confirmed["runId"], "evidenceIds": [ep]})
                        assert blocked.isError and text(blocked) == "FRAG_REVIEW_WINDOW_REQUIRED"
                    async with client(root, private, install, ["--evidence-max-tokens", "25"]) as capped:
                        blocked = await capped.call_tool("frag_search", {"query": "orchard"})
                        assert blocked.isError and text(blocked) == "TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER"
                    assert not any(path.name == "runtime.sqlite3" for path in root.rglob("*"))
                with pytest.raises((McpError, RuntimeError, ExceptionGroup)):
                    async with client(root, private, install, cwd=other):
                        pytest.fail("MCP must not start outside its configured project")
    asyncio.run(run())


def test_mcp_no_leak_on_cancel_timeout_revision_drift_or_restart(tmp_path):
    async def run():
        root, private, install, scope = project(tmp_path, "dedicated"), tmp_path/"private", tmp_path/"host", tmp_path/"sources"
        install.mkdir()
        scope.mkdir()
        workspace, state, identity = project_paths(root, private, install)
        open_identity(state, identity)
        host = CodexHost(workspace, state, install)
        repo = host.api.state.tools.repository
        async with host.api.router.lifespan_context(host.api):
            server = await asyncio.start_server(host.client, "127.0.0.1", 0, limit=MAX_WIRE_BYTES)
            async with server, client(root, private, install, raw=True) as (mcp, writer):
                publish_endpoint(state, identity, server.sockets[0].getsockname()[1], host.key)
                fixture = await prepare(scope, host)
                reviewed, result = await handoff(mcp, host, "frag_search", {"query": "orchard"}, approve=False)
                assert result.isError and text(result) == "FRAG_REVIEW_CANCELLED_OR_EXPIRED"
                assert repo.get(reviewed["runId"]).status == "cancelled" and not repo.get(reviewed["runId"]).pack

                request_id = "cancel-this-call"
                request = {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                    "params": {"name": "frag_search", "arguments": {"query": "orchard"}}}
                from mcp.shared.message import SessionMessage
                await writer.send(SessionMessage(types.JSONRPCMessage.model_validate(request)))
                key = await until(lambda: next(iter(host.reviews.open), None))
                assert not repo.get(key).pack
                cancel = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": request_id}}
                await writer.send(SessionMessage(types.JSONRPCMessage.model_validate(cancel)))
                await until(lambda: repo.get(key).status == "cancelled")
                assert not repo.get(key).pack

                host.reviews.timeout = .12
                result = await mcp.call_tool("frag_search", {"query": "orchard"})
                assert result.isError and text(result) == "FRAG_REVIEW_CANCELLED_OR_EXPIRED"
                assert repo.runs()[0].status == "interrupted"
                host.reviews.timeout = 10
                pending = asyncio.create_task(mcp.call_tool("frag_search", {"query": "orchard"}))
                key = await until(lambda: next(iter(host.reviews.open), None))
                exact = await host.manage("review-preview", {"runId": key})
                fixture.write_text("# Changed\norchard revised", encoding="utf8")
                await host.manage("review-decision", {"runId": key, "digest": exact["digest"], "approve": True})
                result = await pending
                assert result.isError and text(result) == "INDEX_STALE_REFRESH_REQUIRED"
                assert repo.get(key).status == "failed" and not repo.get(key).pack
                assert (await host.manage("source-build", {"sourceId": "kb"})).get("value")

                pending = asyncio.create_task(mcp.call_tool("frag_search", {"query": "orchard"}))
                key = await until(lambda: next(iter(host.reviews.open), None))
                exact = await host.manage("review-preview", {"runId": key})
                profile = repo.profile("kb")
                changed = await host.manage("source-save",
                    profile.model_dump(by_alias=True) | {"enabled": False})
                assert changed["value"]["enabled"] is False
                assert await host.manage("review-decision", {"runId": key, "digest": exact["digest"],
                    "approve": True}) == {"recorded": True}
                result = await pending
                assert result.isError and text(result) == "POLICY_REJECTED"
                refused = repo.get(key)
                assert refused.status == "failed" and refused.pack is None and refused.result_digest is None
                assert not host.reviews.queue()
                assert (await host.manage("source-save",
                    changed["value"] | {"enabled": True}))["value"]["enabled"] is True
                assert (await host.manage("source-build", {"sourceId": "kb"})).get("value")

                lost = asyncio.create_task(call(state, identity, "frag_search", {"query": "orchard"}))
                key = await until(lambda: next(iter(host.reviews.open), None))
                previous = host.reviews.preview(key)
                for handler in list(host.handlers):
                    handler.cancel()
                assert await lost == {"error": "FRAG_REVIEW_CONNECTION_LOST"}
        reopened = CodexHost(workspace, state, install)
        try:
            assert not reopened.reviews.queue()
            with pytest.raises(RuntimeConflictError):
                await reopened.manage("review-decision", {"runId": key, "digest": previous["digest"], "approve": True})
            run = reopened.api.state.tools.repository.get(key)
            assert run.status in {"cancelled", "interrupted"} and run.pack is None
        finally:
            reopened.api.state.tools.repository.close()
    asyncio.run(run())


def test_mcp_observed_disconnect_during_revalidation_never_commits(tmp_path):
    async def run():
        root, private, install, scope = project(tmp_path, "dedicated"), tmp_path/"private", tmp_path/"host", tmp_path/"sources"
        install.mkdir()
        scope.mkdir()
        workspace, state, identity = project_paths(root, private, install)
        open_identity(state, identity)
        host = CodexHost(workspace, state, install)
        open_call = True
        async with host.api.router.lifespan_context(host.api):
            await prepare(scope, host)
            pending = asyncio.create_task(host.reviews.invoke("frag_search",
                tool_arguments("frag_search", {"query": "orchard"}, enable_fc=False),
                caller_open=lambda: open_call))
            key = await until(lambda: next(iter(host.reviews.open), None))
            preview = host.reviews.preview(key)
            host.reviews.decide(key, preview["digest"], True)
            open_call = False
            assert await pending is None
            result = host.api.state.tools.repository.get(key)
            assert result.status == "cancelled" and result.pack is None
    asyncio.run(run())


@pytest.mark.parametrize("phase", ["preparation", "revalidation", "check_error", "cleanup_error"])
def test_cancelled_review_retains_worker_slot_and_drains_before_shutdown(monkeypatch, caplog, phase):
    monkeypatch.setattr(codex_review, "MAX_PENDING", 1)
    started, resume = Event(), Event()
    finished, released, unhandled = [], [], []
    approving = phase in {"revalidation", "check_error"}
    pack = {"runId": "synthetic", "detail": "private-evidence-marker"}

    def block():
        started.set()
        assert resume.wait(8)

    def search(_):
        if not approving:
            block()
        return pack

    def check(_):
        block()
        if phase == "check_error":
            raise RuntimeError("private-revalidation-marker")
        return None, SimpleNamespace(pack=pack), None

    def finish(key, status, code, *, missing_ok):
        finished.append((key, status, code))
        if phase == "cleanup_error":
            raise RuntimeError("private-cleanup-marker")

    async def run():
        asyncio.get_running_loop().set_exception_handler(lambda _, context: unhandled.append(context))
        tools = SimpleNamespace(search=search, read=None, fc_read=None, check_completion=check,
            finish_without_pack=finish, release=lambda *args: released.append(args))
        reviews = codex_review.CodexReviews(tools)
        pending = asyncio.create_task(reviews.invoke("frag_search", {}, caller_open=lambda: True))
        try:
            if approving:
                await until(reviews.queue)
                reviews.decide("synthetic", reviews.preview("synthetic")["digest"], True)
            await until(started.is_set)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            assert not reviews.queue()
            revision = reviews.revision
            drain = asyncio.create_task(reviews.drain())
            await asyncio.sleep(0)
            assert not drain.done()
            with pytest.raises(PolicyRejectedError):
                await asyncio.wait_for(reviews.invoke("frag_search", {}, caller_open=lambda: True), 1)
        finally:
            resume.set()
        await drain
        assert finished == [("synthetic", "cancelled", None)]
        if phase == "preparation":
            assert reviews.revision > revision  # Refresh Runs after the late record is saved.

    asyncio.run(run())
    assert not released and not unhandled
    assert "private-" not in caplog.text
    if phase == "cleanup_error":
        assert "FRAG review cleanup failed" in caplog.text


def test_existing_unrelated_state_is_refused(tmp_path):
    root, install = project(tmp_path, "project"), tmp_path/"host"
    install.mkdir()
    _, state, identity = project_paths(root, tmp_path/"private", install)
    state.mkdir(parents=True)
    (state/"unrelated").write_text("Synthetic old state.", encoding="ascii")
    with pytest.raises(PolicyRejectedError):
        open_identity(state, identity)
    assert not endpoint(state, identity)
