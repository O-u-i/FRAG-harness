"""Build the x64 WinForms shell with the pinned signed NuGet input."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "integrations/codex/windows"
PIN = json.loads((SOURCE / "webview2.json").read_text())
DLLS = {
    "Microsoft.Web.WebView2.Core.dll": "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll": "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "WebView2Loader.dll": "runtimes/win-x64/native/WebView2Loader.dll",
    "WebView2-LICENSE.txt": "LICENSE.txt",
    "WebView2-NOTICE.txt": "NOTICE.txt",
}
REVIEW_CONFIG = "FragReview.exe.config"
REVIEW_ICON = "frag-mark.ico"
REVIEW_SOURCES = ("ReviewWindow.cs", "ReviewWindow.manifest", REVIEW_CONFIG, REVIEW_ICON)
REVIEW_FILES = ("FragReview.exe", REVIEW_CONFIG, *DLLS, "review-receipt.json")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(package, output):
    if not package.is_file() or package.is_symlink() or digest(package) != PIN["sha256"]:
        raise ValueError("Use the exact reviewed WebView2 SDK archive.")
    if not output.resolve().is_relative_to((ROOT / ".tmp/runs").resolve()) or output.exists():
        raise ValueError("Use a new build subdirectory in an allocated FRAG run.")
    output.mkdir()
    with zipfile.ZipFile(package) as archive:
        for name, source in DLLS.items():
            (output / name).write_bytes(archive.read(source))
    framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    references = ("System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.Web.Extensions.dll")
    managed = list(DLLS)[:2]
    subprocess.run([str(framework / "csc.exe"), "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
        "/win32manifest:" + str(SOURCE / "ReviewWindow.manifest"),
        "/win32icon:" + str(SOURCE / REVIEW_ICON),
        "/out:" + str(output / "FragReview.exe"), *(f"/r:{framework / name}" for name in references),
        *(f"/r:{output / name}" for name in managed), str(SOURCE / "ReviewWindow.cs")], check=True)
    (output / REVIEW_CONFIG).write_bytes((SOURCE / REVIEW_CONFIG).read_bytes())
    receipt = {"sdk": PIN, "sources": {name: digest(SOURCE / name) for name in REVIEW_SOURCES},
        "files": {name: digest(output / name) for name in REVIEW_FILES[:-1]}}
    (output / REVIEW_FILES[-1]).write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.sdk.resolve(), args.output.resolve())
