"""MCP stdio adapter. No direct state writes, management, resources or resume codes."""
import argparse
import asyncio
from contextlib import suppress
import hmac
import logging
from pathlib import Path
from secrets import token_hex

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from frag_api.codex_protocol import MAX_WIRE_BYTES, HEX, TOOL_SCHEMAS, TOOL_DESCRIPTIONS, endpoint, project_paths, proof, receive, send, tool_arguments
from frag_api.schemas.governance import HOST_VERSION
from frag_api.request_spec import canonical_json
from frag_api.services.evidence_tools import MAX_PACK_BYTES, PREVIEW_SECONDS


async def call(state, identity, name, arguments):
    address = endpoint(state, identity)
    if not address:
        return {"error": "FRAG_REVIEW_WINDOW_REQUIRED"}
    writer = None
    key = address["key"]
    try:
        async with asyncio.timeout(5):
            reader, writer = await asyncio.open_connection("127.0.0.1", address["port"], limit=MAX_WIRE_BYTES)
            nonce = token_hex(32)
            await send(writer, {"nonce": nonce})
            response = await receive(reader)
            challenge = response["challenge"]
            if not HEX.fullmatch(challenge) or not hmac.compare_digest(response["proof"], proof(key, "host", nonce, challenge)):
                return {"error": "FRAG_REVIEW_WINDOW_REQUIRED"}
            value = canonical_json([name, arguments])
            await send(writer, {"tool": name, "arguments": arguments, "proof": proof(key, "call", nonce, challenge, value)})
        async with asyncio.timeout(PREVIEW_SECONDS + 5):
            result = await receive(reader)
        if (set(result) == {"payload"} and isinstance(result["payload"], str)
                and len(result["payload"].encode("utf-8")) <= MAX_PACK_BYTES):
            return result
        if set(result) == {"error"} and isinstance(result["error"], str) and result["error"] in SAFE_ERRORS:
            return result
    except (OSError, TimeoutError, ValueError, KeyError, TypeError):
        pass
    finally:
        if writer:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()
    return {"error": "FRAG_REVIEW_CONNECTION_LOST"}


SAFE_ERRORS = frozenset({
    "POLICY_REJECTED", "REVISION_CONFLICT", "NOT_FOUND", "INDEX_NOT_BUILT",
    "INDEX_STALE_REFRESH_REQUIRED", "INDEX_INVALID_REBUILD_REQUIRED", "FC_ARTIFACT_OR_CONFIG_INVALID",
    "SOURCE_UNREADABLE", "INVALID_INPUT", "LOCAL_OPERATION_FAILED", "FRAG_REVIEW_CANCELLED_OR_EXPIRED",
})


def create_server(state, identity, *, enable_fc=False, evidence_max_tokens=0):
    server = Server("frag-evidence", version=HOST_VERSION)

    @server.list_tools()
    async def tools():
        return [types.Tool(name=name, description=TOOL_DESCRIPTIONS[name],
            inputSchema=schema.model_json_schema(by_alias=True),
            annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False))
            for name, schema in TOOL_SCHEMAS.items() if enable_fc or name != "frag_fc_read"]

    @server.call_tool(validate_input=False)
    async def invoke(name, arguments):
        try:
            if evidence_max_tokens:
                result = {"error": "TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER"}
            else:
                value = tool_arguments(name, arguments, enable_fc=enable_fc)
                result = await call(state, identity, name, value.model_dump(by_alias=True))
        except Exception:
            # Do not echo arguments, evidence, protocol errors or private paths.
            result = {"error": "INVALID_INPUT_OR_TOOL"}
        return types.CallToolResult(isError="error" in result, content=[
            types.TextContent(type="text", text=result.get("payload") or result["error"])])

    return server


def main():
    # Low-level SDK diagnostics can include untrusted tool names and arguments.
    logging.getLogger("mcp").disabled = True
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workspace", "private-root", "installation"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--enable-fc", action="store_true")
    parser.add_argument("--evidence-max-tokens", type=int, default=0)
    args = parser.parse_args()
    if args.evidence_max_tokens < 0:
        parser.error("Evidence token cap must be nonnegative.")
    try:
        workspace, state, identity = project_paths(args.workspace, args.private_root, args.installation)
        if Path.cwd().resolve() != workspace:
            raise ValueError()
    except (OSError, ValueError):
        parser.error("FRAG requires its dedicated local Codex project.")
    server = create_server(state, identity, enable_fc=args.enable_fc, evidence_max_tokens=args.evidence_max_tokens)

    async def run():
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    asyncio.run(run())


if __name__ == "__main__":
    main()
