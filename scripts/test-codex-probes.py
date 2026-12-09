"""Regression checks for the synthetic desktop acceptance probes."""

import asyncio
from contextlib import contextmanager, redirect_stdout
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tomllib
import unittest


SCRIPTS = Path(__file__).resolve().parent
DESKTOP = runpy.run_path(str(SCRIPTS / "codex-desktop-probe.py"))
SURFACE = SCRIPTS / "codex-surface-probe.py"
MARKER = "FRAG PREVIEW 0123456789ab"


@contextmanager
def browser_probe():
    with subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(SURFACE), "browser"],
                          stdout=subprocess.PIPE, text=True, encoding="utf-8") as child:
        try:
            line = child.stdout.readline()
            match = re.search(r"http://127\.0\.0\.1:(\d+)(/preview-[0-9a-f]+)", line)
            if not match:
                raise AssertionError("The synthetic browser route did not start.")
            connection = HTTPConnection("127.0.0.1", int(match[1]), timeout=5)
            try:
                yield connection, match[2]
            finally:
                connection.close()
        finally:
            child.terminate()
            child.wait(5)


class ProbeTests(unittest.TestCase):
    def test_provider_config_selects_the_visible_credential_free_probe_model(self):
        with DESKTOP["Probe"]() as probe:
            config = tomllib.loads(DESKTOP["provider_config"](probe))
            provider = config["model_providers"][config["model_provider"]]
            self.assertEqual(provider["base_url"], f"http://127.0.0.1:{probe.server_port}{probe.path}")
            self.assertFalse(provider["requires_openai_auth"])
            self.assertNotIn("env_key", provider)
        catalog = Path(config["model_catalog_json"])
        self.assertEqual(catalog, SCRIPTS / "codex-probe-models.json")
        model, = json.loads(catalog.read_text(encoding="utf-8"))["models"]
        self.assertEqual(model["slug"], config["model"])
        self.assertEqual(model["display_name"], "FRAG synthetic loopback")
        self.assertEqual(model["shell_type"], "disabled")

    def test_only_project_frag_namespace_is_used_for_calls(self):
        function = {"name": "frag_search", "type": "function"}
        found, other, unreviewed, artifact_session = DESKTOP["probe_tools"]([
            function, {"name": "read_mcp_resource", "type": "function"},
            {"type": "namespace", "name": "mcp__frag", "tools": [function]},
            {"type": "namespace", "name": "mcp__another", "tools": [function]},
        ])
        self.assertEqual(found, {"frag_search": {"name": "frag_search", "namespace": "mcp__frag"}})
        self.assertEqual((other, unreviewed, artifact_session), (3, 2, 0))

    def test_unexpected_context_reports_categories_only(self):
        output = StringIO()
        with DESKTOP["Probe"]() as probe, redirect_stdout(output):
            reply = probe.response({"input": [{"role": "user", "content": [
                {"type": "input_text", "text": MARKER}, {"type": "input_image", "image_url": "synthetic-image"},
            ]}]}, "fixture")
            self.assertIn("isolation result", reply["content"][0]["text"])
        self.assertIn('"canaries": ["PREVIEW"]', output.getvalue())
        self.assertIn('"attachments": ["input_image"]', output.getvalue())
        for value in (MARKER, "synthetic-image"):
            self.assertNotIn(value, output.getvalue())

    def test_route_with_frag_available_returns_without_waiting_for_review(self):
        output = StringIO()
        with DESKTOP["Probe"]() as probe, redirect_stdout(output):
            reply = probe.response({
                "input": [{"role": "user", "content": "FRAG PROBE ROUTE"}],
                "tools": [{"type": "namespace", "name": "mcp__frag", "tools": [
                    {"type": "function", "name": "frag_search"},
                ]}],
            }, "fixture")
            self.assertEqual(reply["type"], "message")
            self.assertIn("loopback confirmed", reply["content"][0]["text"])
            self.assertFalse(probe.pending)
        receipt = json.loads(output.getvalue())
        self.assertEqual((receipt["status"], receipt["fragTools"], receipt["unreviewedTools"]),
                         ("routed", ["frag_search"], 0))

    def test_unreviewed_tool_catalog_blocks_synthetic_frag_calls(self):
        artifact = {"type": "namespace", "name": "mcp__artifact_session",
                    "tools": [{"type": "function", "name": "synthetic_artifact_helper"}]}
        unknown = {"type": "function", "name": "unexpected_tool"}
        request = {"tools": [
            {"type": "namespace", "name": "mcp__frag", "tools": [{"type": "function", "name": "frag_search"}]},
            unknown,
            artifact,
        ]}
        output = StringIO()
        with DESKTOP["Probe"]() as probe, redirect_stdout(output):
            for prompt in ("FRAG PROBE ROUTE", "FRAG PROBE SEARCH"):
                request["input"] = [{"role": "user", "content": prompt}]
                reply = probe.response(request, "fixture")
                self.assertEqual(reply["type"], "message")
                self.assertIn("unreviewed tools", reply["content"][0]["text"])
                self.assertFalse(probe.pending)
            receipt = json.loads(output.getvalue())
            self.assertEqual(receipt["unreviewedTools"], 2)
            self.assertEqual(receipt["artifactSessionTools"], 1)
            self.assertNotIn("synthetic_artifact_helper", output.getvalue())
            request["tools"].remove(unknown)
            self.assertEqual(probe.response(request, "fixture")["type"], "message")
            self.assertFalse(probe.pending)
            request["tools"].remove(artifact)
            self.assertEqual(probe.response(request, "fixture")["name"], "frag_search")

    def test_browser_only_serves_the_dummy_page(self):
        with browser_probe() as (connection, route):
            connection.request("GET", "/")
            response = connection.getresponse()
            self.assertEqual(response.status, 404)
            response.read()
            connection.request("GET", route)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            page = response.read().decode("utf-8")
            self.assertRegex(page, r"FRAG PREVIEW [0-9a-f]{12}")
            self.assertIn("Approve dummy preview", page)

    def test_panel_advertises_a_dummy_entrypoint_and_never_returns_its_marker_in_tool_output(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.shared.exceptions import McpError

        async def check():
            params = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(SURFACE), "panel"])
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                tool, = (await session.list_tools()).tools
                self.assertEqual(tool.meta["openai/ui"]["entrypoints"], [{"type": "thread"}])
                self.assertEqual(tool.meta["ui"]["visibility"], ["app"])
                self.assertEqual((await session.call_tool(tool.name, {})).content, [])
                uri = tool.meta["ui"]["resourceUri"]
                self.assertRegex((await session.read_resource(uri)).contents[0].text, r"FRAG PREVIEW [0-9a-f]{12}")
                with self.assertRaises(McpError):
                    await session.read_resource("ui://frag-dummy/other.html")

        asyncio.run(asyncio.wait_for(check(), 15))


if __name__ == "__main__":
    unittest.main()
