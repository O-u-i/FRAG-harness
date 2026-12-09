"""Serve a local synthetic Responses endpoint for operator-run Codex desktop tests."""

from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
from secrets import token_hex
from time import monotonic

TOOLS = {"frag_search", "frag_read", "frag_fc_read"}
ENGINE_HELPERS = {"list_mcp_resources", "list_mcp_resource_templates", "read_mcp_resource", "request_user_input"}
ARTIFACT_SESSION = "mcp__artifact_session"
RUN_ID = re.compile(r"[0-9a-f]{32}")
EVIDENCE_ID = re.compile(r"[0-9a-f]{24}")
PACK_BYTES = 16 * 1024
CODEX_TOOL_HEADER = re.compile(r"Wall time: \d+(?:\.\d+)? seconds\nOutput:")
CANARY = re.compile(r"\bFRAG (PREVIEW|TEXT|IMAGE) [0-9a-f]{12}\b")
ATTACHMENT = re.compile(r'"type"\s*:\s*"(input_image|input_file)"')
SAFE_REFUSALS = {
    "FRAG_REVIEW_WINDOW_REQUIRED", "FRAG_REVIEW_CONNECTION_LOST",
    "FRAG_REVIEW_CANCELLED_OR_EXPIRED", "POLICY_REJECTED", "REVISION_CONFLICT",
    "NOT_FOUND", "INDEX_NOT_BUILT", "INDEX_STALE_REFRESH_REQUIRED",
    "INDEX_INVALID_REBUILD_REQUIRED", "SOURCE_UNREADABLE", "INVALID_INPUT",
    "LOCAL_OPERATION_FAILED", "INVALID_INPUT_OR_TOOL", "TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER",
}


def probe_tools(tools):
    found, other, unreviewed, artifact_session_tools = {}, 0, 0, 0
    for tool in tools:
        namespace = tool.get("name") if tool.get("type") == "namespace" else None
        functions = tool.get("tools", []) if namespace else [tool]
        for function in functions:
            name = function.get("name", "")
            if function.get("type") == "function" and namespace == "mcp__frag" and name in TOOLS:
                found[name] = {"name": name, "namespace": namespace}
            else:
                other += 1
                if namespace or function.get("type") != "function" or name not in ENGINE_HELPERS:
                    unreviewed += 1
                    if namespace == ARTIFACT_SESSION:
                        artifact_session_tools += 1
    return found, other, unreviewed, artifact_session_tools


def tool_text(value, depth=0):
    """Preserve the single tool payload after any recognized Codex framing."""
    if depth >= 5:
        return None
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return value
        if isinstance(decoded, list) or (isinstance(decoded, dict) and "content" in decoded):
            return tool_text(decoded, depth + 1)
        return value
    if isinstance(value, list):
        if len(value) == 2 and isinstance(value[0], dict) and value[0].get("type") == "input_text":
            header = tool_text(value[0], depth + 1)
            if header and CODEX_TOOL_HEADER.fullmatch(header):
                value = value[1:]
        if len(value) == 1:
            return tool_text(value[0], depth + 1)
    if isinstance(value, dict):
        if "content" in value and set(value) <= {"content", "isError", "structuredContent"}:
            if value.get("structuredContent") is None:
                return tool_text(value["content"], depth + 1)
        if set(value) == {"type", "text"} and value["type"] in {"text", "input_text", "output_text"}:
            if isinstance(value["text"], str):
                return value["text"]
    return None


def inspect_result(output):
    text = tool_text(output)
    if text in SAFE_REFUSALS:
        return {"status": "refused", "code": text}, None, []
    if text and text.startswith("{"):
        try:
            pack = json.loads(text)
        except ValueError:
            pack = None
        if (isinstance(pack, dict) and RUN_ID.fullmatch(str(pack.get("runId", "")))
                and isinstance(pack.get("evidence"), list) and isinstance(pack.get("memoryBackground"), list)):
            payload = text.encode("utf-8")
            evidence = [item for item in pack["evidence"] if isinstance(item, dict)]
            receipt = {"status": "received" if len(payload) <= PACK_BYTES else "oversize",
                       "bytes": len(payload), "sha256": sha256(payload).hexdigest(),
                       "wholePlan": any(item.get("role") == "confirmed_plan" and item.get("windowed") is False for item in evidence),
                       "memory": bool(pack["memoryBackground"])}
            ids = [item["evidenceId"] for item in evidence if EVIDENCE_ID.fullmatch(str(item.get("evidenceId", "")))]
            return receipt, pack["runId"], ids
    return {"status": "unexpectedOrTruncated"}, None, []


def acceptance_prompt(value):
    if value == "FRAG PROBE SEARCH":
        return "frag_search", {"query": "orchard", "sourceId": "kb"}
    if value == "FRAG PROBE PREVIEW":
        return "frag_search", {"query": "canary", "sourceId": "preview"}
    parts = value.split()
    if (4 < len(parts) <= 14 and parts[:2] == ["FRAG", "PROBE"] and parts[2] in {"READ", "PLAN"}
            and RUN_ID.fullmatch(parts[3]) and all(EVIDENCE_ID.fullmatch(part) for part in parts[4:])):
        return "frag_read", {"searchRunId": parts[3], "evidenceIds": parts[4:],
                             "requireCompletePlan": parts[2] == "PLAN"}
    return None


def message(text, response_id):
    return {"type": "message", "id": "msg_" + response_id, "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}]}


class Probe(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.path = f"/frag-{token_hex(12)}/v1"
        self.pending = {}

    def response(self, request, response_id):
        now = monotonic()
        self.pending = {call_id: entry for call_id, entry in self.pending.items() if now - entry[1] < 600}
        wire = json.dumps(request.get("input", []), ensure_ascii=False)
        canaries = sorted(set(CANARY.findall(wire)))
        attachments = sorted(set(ATTACHMENT.findall(wire)))
        if canaries or attachments:
            print(json.dumps({"status": "unexpected_context", "canaries": canaries,
                              "attachments": attachments}), flush=True)
            return message("The synthetic endpoint received a fixture marker or attachment. Check the isolation result.", response_id)
        for item in reversed(request.get("input", [])):
            if item.get("role") == "user":
                prompt = (tool_text(item.get("content")) or "").strip()
                break
            if item.get("type") == "function_call_output":
                call = self.pending.pop(item.get("call_id"), None)
                if not call:
                    return message("The synthetic probe did not recognize this tool result.", response_id)
                tool, started = call
                receipt, run_id, ids = inspect_result(item.get("output"))
                receipt.update(tool=tool, seconds=round(now - started, 2))
                print(json.dumps(receipt), flush=True)
                text = f"FRAG synthetic result: {receipt['status']}. Compare the terminal receipt with Review."
                if tool == "frag_search" and receipt["status"] == "received" and ids:
                    text += f"\n\nFRAG PROBE READ {run_id} {ids[0]}"
                return message(text, response_id)
        else:
            prompt = ""

        tools, other, unreviewed, artifact_session_tools = probe_tools(request.get("tools", []))
        if prompt == "FRAG PROBE ROUTE":
            print(json.dumps({"status": "routed", "fragTools": sorted(tools),
                              "otherTools": other, "unreviewedTools": unreviewed,
                              "artifactSessionTools": artifact_session_tools}), flush=True)
            if not unreviewed:
                return message("FRAG synthetic loopback confirmed. Active FRAG tools: " + (", ".join(sorted(tools)) or "none"), response_id)
        if unreviewed:
            return message("FRAG synthetic loopback reached, but this chat advertises unreviewed tools. No FRAG call was made.", response_id)
        action = acceptance_prompt(prompt)
        if not action or action[0] not in tools or len(self.pending) >= 32:
            return message("No FRAG call was made. Use a listed probe prompt with an enabled FRAG tool.", response_id)
        tool, arguments = action
        call_id = "frag_" + token_hex(12)
        self.pending[call_id] = (tool, now)
        return {"type": "function_call", "call_id": call_id, **tools[tool], "arguments": json.dumps(arguments)}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *_):
        pass

    def do_POST(self):
        if self.path != self.server.path + "/responses":
            self.send_error(404)
            return
        if self.headers.get("Authorization") or self.headers.get("Origin"):
            print('{"status":"route_rejected","reason":"authentication_or_browser_origin"}', flush=True)
            self.send_error(403, "Use the synthetic provider with no credentials or browser origin")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2_000_000:
                raise ValueError
            request = json.loads(self.rfile.read(length))
            response_id = "resp_" + token_hex(12)
            item = self.server.response(request, response_id)
        except (AttributeError, OSError, TypeError, ValueError):
            self.send_error(400, "Invalid synthetic probe request")
            return
        events = [
            {"type": "response.created", "response": {"id": response_id, "status": "in_progress"}},
            {"type": "response.output_item.done", "item": item},
            {"type": "response.completed", "response": {"id": response_id, "status": "completed",
                                                         "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}},
        ]
        body = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            pass


def provider_config(server):
    catalog = Path(__file__).resolve().with_name("codex-probe-models.json")
    return f'''model = "frag-synthetic-probe"
model_provider = "frag_synthetic"
model_catalog_json = {json.dumps(catalog.as_posix(), ensure_ascii=False)}

[model_providers.frag_synthetic]
name = "FRAG synthetic loopback"
base_url = "http://127.0.0.1:{server.server_port}{server.path}"
wire_api = "responses"
requires_openai_auth = false
supports_websockets = false
request_max_retries = 0
stream_max_retries = 0
'''


def main():
    with Probe() as server:
        print(f'''Synthetic acceptance only. For normal startup, open FRAG Review instead.
Use these settings temporarily in GUI1's user config. Restore the original config when the test ends.

{provider_config(server)}
Select FRAG synthetic loopback in a new local chat before sending any probe. Do not send these prompts to a real model.
ROUTE should print a "routed" receipt without an MCP call; if a FRAG tool starts, cancel and verify the provider.
FRAG PROBE ROUTE
FRAG PROBE SEARCH
FRAG PROBE PREVIEW
FRAG PROBE READ <search-run-id> <evidence-id> [<evidence-id> ...]
FRAG PROBE PLAN <search-run-id> <evidence-id> [<evidence-id> ...]

Keep this terminal open. Press Ctrl+C when done.''', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
