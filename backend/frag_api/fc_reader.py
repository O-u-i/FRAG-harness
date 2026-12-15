"""Pinned official FC reader only. No plugin catalog, mounted routes or plugin UI."""
from __future__ import annotations

import hashlib
import json
import re
import stat
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import CodeType, ModuleType
from typing import Callable

from frag_api.errors import PluginValidationError
from frag_api.request_spec import strict_json
from frag_api.schemas.plugin import (
    PluginEvidenceRequest, PluginEvidenceResponse, PluginScopes, FcConnectionCatalog,
)

FC_VERSION = "1.13.0"
# Released predecessor pointers eligible for automatic replacement, never for execution.
FC_PREDECESSORS = frozenset(f"1.{minor}.0" for minor in range(13))
FC_API_VERSION = "3.13.0"
FC_ARCHIVE_SHA256 = "0067e79e241b7612f679d90a470d142267729ced05ab5a5792ac5975c77c24ae"
FC_INSTALLED_DIGEST = "fe846600bbf5698601aef80e2b93dc8ddbfb1ab01028d48279ea2344862b7fe4"
PLUGIN_ID = "finance-core"
PROTOCOL2_MIN_HOST_VERSION = "1.15.1"
MAX_EVIDENCE_BYTES = 64 * 1024
FILE_LIMITS = {"manifest.json": 64 * 1024, "adapter.py": 2 * 1024 * 1024, "ui.js": 5 * 1024 * 1024}
MAX_POINTER_BYTES = 16 * 1024


def _is_reparse_point(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    except OSError as error:
        raise PluginValidationError("Cannot validate the FC reader path.") from error
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


@dataclass(frozen=True)
class FcReader:
    version: str
    directory: Path
    read_evidence: object
    id: str = PLUGIN_ID
    name: str = "Finance Core"
    digest: str = ""
    list_scopes: Callable | None = None
    source_revision: str = ""
    revision_reader: Callable | None = None
    catalog_reader: Callable | None = None
    configuration_check: Callable | None = None

    def connection_options(self) -> dict:
        try:
            self.ensure_current()
            response = self.catalog_reader()
            # Catalogs contain metadata only; up to 500 items with 500-character labels.
            if len(json.dumps(response, ensure_ascii=False, allow_nan=False).encode()) > 2 * 1024 * 1024:
                raise PluginValidationError()
            parsed = FcConnectionCatalog.model_validate(response)
            self.ensure_current()
            return parsed.model_dump(by_alias=True)
        except Exception as error:
            raise PluginValidationError() from error

    def ensure_current(self) -> None:
        try:
            if self.configuration_check is not None:
                self.configuration_check()
            package = _checked_package(self.directory.parents[2], self.id)
            if (package is None or package[0]["version"] != self.version or package[2] != self.digest
                    or self.revision_reader() != self.source_revision):
                raise PluginValidationError()
        except Exception as error:
            raise PluginValidationError() from error

    def read_selected(self, scope_id: str, record_ids: list[str]) -> list[dict]:
        try:
            request = PluginEvidenceRequest(pluginId=self.id, scopeId=scope_id, recordIds=record_ids)
            self.ensure_current()
            response = self.read_evidence(request.model_dump(by_alias=True))
            if len(json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_EVIDENCE_BYTES:
                raise PluginValidationError()
            parsed = PluginEvidenceResponse.model_validate(response)
            if (parsed.plugin_id != self.id or parsed.scope_id != scope_id
                    or {item.record_id for item in parsed.records} != set(record_ids)):
                raise PluginValidationError()
            self.ensure_current()
            by_id = {item.record_id: item.model_dump(by_alias=True) for item in parsed.records}
            return [by_id[value] for value in record_ids]
        except Exception as error:
            raise PluginValidationError() from error

    def selected_scopes(self, scope_id: str | None = None) -> dict:
        try:
            if scope_id is not None and (not isinstance(scope_id, str) or not scope_id or len(scope_id) > 500):
                raise PluginValidationError()
            self.ensure_current()
            response = self.list_scopes(scope_id)
            if len(json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_EVIDENCE_BYTES:
                raise PluginValidationError()
            parsed = PluginScopes.model_validate(response)
            if scope_id is not None:
                parsed.scopes = [item for item in parsed.scopes if item.id == scope_id]
                if len(parsed.scopes) != 1:
                    raise PluginValidationError()
            self.ensure_current()
            return parsed.model_dump(by_alias=True)
        except Exception as error:
            raise PluginValidationError() from error


def reader_pointer(root: Path) -> dict | None:
    path = root / PLUGIN_ID / "current.json"
    if any(_is_reparse_point(node) for node in (path, *path.parents, path.parent / "versions")):
        raise PluginValidationError("Unsafe FC reader pointer path.")
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise PluginValidationError("Cannot inspect the FC reader pointer.") from error
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_POINTER_BYTES:
        raise PluginValidationError("Unsafe FC reader pointer file.")
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_POINTER_BYTES + 1)
        if len(raw) > MAX_POINTER_BYTES:
            raise PluginValidationError("Oversized FC reader pointer.")
        value = strict_json(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError) as error:
        raise PluginValidationError("Invalid FC reader pointer JSON.") from error
    if (not isinstance(value, dict) or set(value) != {"enabled", "version"}
            or type(value["enabled"]) is not bool or not isinstance(value["version"], str)):
        raise PluginValidationError("Invalid FC reader pointer fields.")
    return value


def _checked_package(root: Path, plugin_id: str) -> tuple[dict, Path, str, dict[str, bytes]] | None:
    if plugin_id != PLUGIN_ID:
        raise PluginValidationError()
    current = reader_pointer(root)
    if current is None or not current["enabled"]:
        return None
    version = current["version"]
    if version != FC_VERSION:
        raise PluginValidationError("FC reader pointer does not match the pinned Host.")
    directory = (root / plugin_id / "versions" / version).resolve()
    if _is_reparse_point(root / plugin_id / "versions" / version) or not directory.is_relative_to(root.resolve()) or not directory.is_dir():
        raise PluginValidationError()
    entries = list(directory.iterdir())
    if any(_is_reparse_point(item) or not item.is_file() for item in entries):
        raise PluginValidationError()
    if {item.name for item in entries} != {"manifest.json", "adapter.py", "ui.js"}:
        raise PluginValidationError()
    if any(item.stat().st_size > FILE_LIMITS[item.name] for item in entries):
        raise PluginValidationError()
    contents = {name: (directory / name).read_bytes() for name in FILE_LIMITS}
    if any(len(data) > FILE_LIMITS[name] for name, data in contents.items()):
        raise PluginValidationError()
    digest = hashlib.sha256(b"\0".join(contents[name] for name in sorted(FILE_LIMITS))).hexdigest()
    if digest != FC_INSTALLED_DIGEST:
        raise PluginValidationError()
    try:
        manifest = json.loads(contents["manifest.json"].decode("utf-8-sig"))
    except (UnicodeError, ValueError) as error:
        raise PluginValidationError() from error
    if not isinstance(manifest, dict):
        raise PluginValidationError()
    protocol = manifest.get("protocolVersion")
    if manifest.get("id") != plugin_id or type(protocol) is not int or protocol != 2:
        raise PluginValidationError()
    if manifest.get("version") != version or manifest.get("minHostVersion") != PROTOCOL2_MIN_HOST_VERSION:
        raise PluginValidationError()
    if manifest.get("fcApiVersion") != FC_API_VERSION:
        raise PluginValidationError()
    allowed = {"id", "name", "protocolVersion", "version", "minHostVersion", "capabilities", "files", "fcApiVersion"}
    if (set(manifest) != allowed or not isinstance(manifest.get("name"), str)
            or not manifest["name"] or len(manifest["name"]) > 100
            or manifest.get("capabilities") != ["evidence.read"]):
        raise PluginValidationError()
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != {"ui.js", "adapter.py"}:
        raise PluginValidationError()
    for name, expected in files.items():
        path = directory / name
        if _is_reparse_point(path) or not path.is_file() or not isinstance(expected, str) or re.fullmatch(r"[a-fA-F0-9]{64}", expected) is None:
            raise PluginValidationError()
        if hashlib.sha256(contents[name]).hexdigest() != expected.lower():
            raise PluginValidationError()
    return manifest, directory, digest, contents


@lru_cache(maxsize=1)
def _compiled_adapter(source: bytes) -> CodeType:
    """Reuse only verified official code. Never share a module or its connection settings."""
    return compile(source, "<finance-core/adapter.py>", "exec")


def load_fc(root: Path, configuration: dict[str, str] | None = None) -> FcReader | None:
    plugin_id = PLUGIN_ID
    package = _checked_package(root, plugin_id)
    if package is None:
        return None
    manifest, directory, digest, contents = package
    adapter_path = directory / "adapter.py"
    module = ModuleType(f"frag_plugin_{plugin_id.replace('-', '_')}")
    module.__file__ = str(adapter_path)
    try:
        exec(_compiled_adapter(contents["adapter.py"]), module.__dict__)
        if configuration is not None:
            module.configure_connection(configuration)
        reader = module.read_evidence_request
        scope_reader = module.list_scopes
        revision_reader = module.source_revision
    except Exception as error:
        raise PluginValidationError() from error
    if not callable(reader) or not callable(revision_reader) or not callable(scope_reader):
        raise PluginValidationError()
    try:
        source_revision = revision_reader()
        if not isinstance(source_revision, str) or re.fullmatch(r"[a-f0-9]{64}", source_revision) is None:
            raise PluginValidationError()
    except Exception as error:
        raise PluginValidationError() from error
    return FcReader(version=manifest["version"], directory=directory, read_evidence=reader,
                        id=plugin_id, name=manifest.get("name", "Finance Core"),
                        digest=digest, list_scopes=scope_reader,
                        source_revision=source_revision, revision_reader=revision_reader,
                        catalog_reader=getattr(module, 'connection_catalog', None))


def install_fc(archive: Path, state: Path):
    """Install only the byte-pinned released FC artifact, never an arbitrary plugin."""
    import zipfile
    expected = FC_ARCHIVE_SHA256
    state = state.absolute()
    if any(_is_reparse_point(path) for path in (state, *state.parents)) or not state.is_dir():
        raise PluginValidationError()
    if archive.stat().st_size > 20 * 1024 * 1024 or _is_reparse_point(archive):
        raise PluginValidationError()
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise PluginValidationError()
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        if len(source.namelist()) != 3 or set(source.namelist()) != set(FILE_LIMITS):
            raise PluginValidationError()
        contents = {name: source.read(name) for name in FILE_LIMITS}
    root = state / "plugins"
    directory = root / PLUGIN_ID / "versions" / FC_VERSION
    current = root / PLUGIN_ID / "current.json"
    if any(_is_reparse_point(path) for path in (directory, *directory.parents, current)):
        raise PluginValidationError()
    if current.exists() and (not current.is_file() or current.stat().st_nlink != 1 or current.stat().st_size > MAX_POINTER_BYTES):
        raise PluginValidationError()
    if directory.exists():
        if {p.name for p in directory.iterdir()} != set(contents):
            raise PluginValidationError()
        for name, value in contents.items():
            path = directory / name
            if (_is_reparse_point(path) or not path.is_file()
                    or path.stat().st_size != len(value) or path.read_bytes() != value):
                raise PluginValidationError()
    else:
        directory.mkdir(parents=True)
        for name, value in contents.items():
            (directory / name).write_bytes(value)
    # A failed write must not truncate a working pointer. Installation grants no read scope.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=current.parent,
                           prefix=".fc-reader-", delete_on_close=False) as pending:
        json.dump({"enabled": True, "version": FC_VERSION}, pending)
        pending.close()
        Path(pending.name).replace(current)
    _checked_package(root, PLUGIN_ID)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=f"Install the pinned official FC {FC_VERSION} reader. Stop this project's backend first.")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    install_fc(args.archive, args.state_dir)
    print("FC reader installed. Import the connection and explicitly enable finance-core in FRAG Settings.")
