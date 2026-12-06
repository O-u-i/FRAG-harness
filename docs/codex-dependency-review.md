# Codex dependency review

Review for FRAG 1.16.0, December 6, 2026. The existing FastAPI, SQLite, React
and VS Code paths are retained. No OpenAI SDK, Codex SDK, model backend,
or App Server client is added.

| Input | Need | License and delivery |
| --- | --- | --- |
| MCP Python SDK **1.30.0** | Supported MCP `stdio`, schema and request cancellation. No HTTP MCP or server-to-client elicitation is used. | MIT, confirmed against the upstream tag and exact wheel. Optional `codex` extra; locked by `uv.lock`; wheels are installed, not repackaged. |
| Microsoft.Web.WebView2 **1.0.4370.26** | In-process WinForms rendering of existing React with a restricted native message bridge; no HTTP management endpoint. | BSD-3-Clause, confirmed in the reviewed NuGet archive. The x64 loader and WinForms/Core assemblies ship with the original license and notices. The OS Evergreen Runtime is neither bundled nor installed by FRAG. |

New transitive distributions in the Windows lock were reviewed via wheel
metadata and license files: MIT (`attrs`, `httpx-sse`, `jsonschema`,
`jsonschema-specifications`, `pydantic-settings`, `pyjwt`, `referencing`,
`rpds-py`); MIT-0 (`cffi`); BSD-3-Clause (`pycparser`, `sse-starlette`);
Apache-2.0 (`python-multipart`); Apache-2.0 OR BSD-3-Clause (`cryptography`);
and the upstream PSF and component notices in `pywin32`. None of those
wheels are copied into the FRAG archives. The FC reader's byte pin and
existing notices are unchanged.

Primary references: [MCP SDK license](https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/LICENSE),
[WebView2 package license](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4370.26/License),
and [Microsoft distribution guidance](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution).
Re-review any changed pin or new redistribution surface; a local build
passed by a maintainer is not acceptance of an installed release.
