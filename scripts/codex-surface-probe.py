"""Serve one synthetic approval fixture for the Windows Codex desktop gate."""

import argparse
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from secrets import token_hex

TITLE = "FRAG dummy preview"
URI = "ui://frag-dummy/preview.html"
MIME = "text/html;profile=mcp-app"
TOOL = "open_dummy_preview"

PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>FRAG dummy preview</title>
<h1>FRAG dummy preview</h1>
<pre tabindex="0" aria-label="Synthetic JSON preview">{
  "source": "dummy-only",
  "marker": "FRAG PREVIEW __MARKER__"
}</pre>
<button type="button" id="approve">Approve dummy preview</button>
<p id="status" role="status">Pending</p>
<script>
  const button = document.getElementById('approve');
  button.addEventListener('click', () => {
    document.getElementById('status').textContent = 'Dummy approval recorded.';
    button.disabled = true;
  });
  if (parent !== window) {
    function connect(event) {
      if (event.source !== parent || event.data?.jsonrpc !== '2.0'
          || event.data.id !== 1 || !event.data.result) return;
      window.removeEventListener('message', connect);
      parent.postMessage({jsonrpc: '2.0', method: 'ui/notifications/initialized'}, '*');
    }
    window.addEventListener('message', connect);
    parent.postMessage({
      jsonrpc: '2.0', id: 1, method: 'ui/initialize',
      params: {protocolVersion: '2026-01-26', appInfo: {name: 'FRAG dummy preview', version: '1.0.0'},
               appCapabilities: {}}
    }, '*');
  }
</script>
</html>
"""


async def panel(page):
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.lowlevel.helper_types import ReadResourceContents
    from mcp.server.stdio import stdio_server
    from mcp.shared.exceptions import McpError

    server = Server("frag-dummy-surface", version="1.0.0")

    @server.list_tools()
    async def tools():
        return [types.Tool(name=TOOL, title=TITLE,
                           inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                           annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
                           _meta={"ui": {"resourceUri": URI, "visibility": ["app"]},
                                  "openai/ui": {"entrypoints": [{"type": "thread"}]}})]

    @server.call_tool()
    async def open_preview(name, arguments):
        if name != TOOL or arguments:
            raise McpError(types.ErrorData(code=types.INVALID_PARAMS, message="Unknown dummy tool or arguments."))
        return types.CallToolResult(content=[])

    @server.list_resources()
    async def resources():
        return [types.Resource(name=TITLE, uri=URI, mimeType=MIME)]

    @server.read_resource()
    async def read(uri):
        if str(uri) != URI:
            raise McpError(types.ErrorData(code=types.INVALID_PARAMS, message="Unknown dummy resource."))
        return [ReadResourceContents(content=page, mime_type=MIME)]

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def browser(page):
    route = "/preview-" + token_hex(12)
    body = page.encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path != route or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"Open this synthetic-only page in the desktop browser: http://127.0.0.1:{server.server_port}{route}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("surface", choices=("panel", "browser"))
    args = parser.parse_args()
    page = PAGE.replace("__MARKER__", token_hex(6))
    try:
        if args.surface == "panel":
            asyncio.run(panel(page))
        else:
            browser(page)
    except KeyboardInterrupt:
        pass
