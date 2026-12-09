"""Project identity and the restricted Codex tool contract."""
import hashlib
import hmac
import os
from pathlib import Path
import re
from secrets import token_hex

from frag_api.errors import PolicyRejectedError
from frag_api.fc_connection import private_acl
from frag_api.host import checked_paths, no_links
from frag_api.request_spec import canonical_json, strict_json
from frag_api.schemas.native import FcInput, ReadInput, SearchInput

TOOL_SCHEMAS = {"frag_search": SearchInput, "frag_read": ReadInput, "frag_fc_read": FcInput}
TOOL_DESCRIPTIONS = {
    "frag_search": "Search a human-authorized, already-built FRAG index. Evidence awaits approval in FRAG Review.",
    "frag_read": "Read selected IDs from an approved completed FRAG Search. Whole confirmed plans are optional.",
    "frag_fc_read": "Read the human-selected Finance Core subset for one Vault. For an exact dated published Living "
                    "balance, use operation published_balance with account (exact FC name) and observedDate (YYYY-MM-DD); "
                    "do not list first or substitute another date or ordinary balance. Other reads use approved IDs; "
                    "a list is not factual evidence. Results require FRAG Review approval.",
}
MAX_INPUT_BYTES = 64 * 1024
MAX_WIRE_BYTES = 128 * 1024
IDENTITY_FILE = ".frag-codex-project"
ENDPOINT_FILE = "active-mcp.json"
HEX = re.compile(r"[0-9a-f]{64}")


def project_paths(workspace, private_root, installation):
    # A different namespace from VS Code, even if the parent directory is the same.
    workspace, private_root = checked_paths(workspace, private_root, installation, create=False)
    if not (workspace / ".git").is_dir():
        raise ValueError("FRAG requires a dedicated local project root.")
    identity = hashlib.sha256(os.path.normcase(str(workspace)).encode("utf-8")).hexdigest()
    _, state = checked_paths(workspace, private_root / "codex-projects" / identity, installation, create=False)
    return workspace, state, identity


def open_identity(state, identity):
    state.mkdir(parents=True, exist_ok=True)
    marker = state / IDENTITY_FILE
    no_links(marker)
    if not marker.exists():
        if any(state.iterdir()):
            raise PolicyRejectedError("Existing state is not a FRAG Codex project.")
        try:
            with marker.open("x", encoding="ascii") as file:
                file.write(identity)
        except FileExistsError:
            pass
    if marker.stat().st_size != len(identity) or marker.read_text(encoding="ascii") != identity:
        raise PolicyRejectedError("Private state belongs to another project.")
    for item in state.iterdir():
        no_links(item)
        if item.is_file() and item.stat().st_nlink != 1:
            raise PolicyRejectedError("Linked state is not supported.")


def endpoint(state, identity):
    path = state / ENDPOINT_FILE
    try:
        for item in (state / IDENTITY_FILE, path):
            no_links(item)
        if (state / IDENTITY_FILE).stat().st_size != len(identity) or (state / IDENTITY_FILE).read_text("ascii") != identity:
            return None
        if not path.is_file() or path.stat().st_nlink != 1:
            return None
        with path.open("rb") as file:
            data = file.read(1025)
        if len(data) > 1024:
            return None
        value = strict_json(data)
        if (set(value) == {"project", "port", "key"} and value["project"] == identity
                and type(value["port"]) is int and 1024 <= value["port"] <= 65535
                and isinstance(value["key"], str) and HEX.fullmatch(value["key"])):
            return value
    except (OSError, TypeError, ValueError, KeyError):
        pass
    return None


def publish_endpoint(state, identity, port, key):
    path = state / ENDPOINT_FILE
    no_links(path)
    temporary = path.with_suffix(f".{token_hex(8)}.new")
    no_links(temporary)
    data = canonical_json({"project": identity, "port": port, "key": key})
    try:
        if os.name == "nt":
            if not private_acl(temporary, create=True):
                raise PolicyRejectedError("Could not protect the endpoint file.")
            temporary.write_text(data, encoding="utf-8")
        else:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
                file.write(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def proof(key, label, *values):
    return hmac.digest(bytes.fromhex(key), "\0".join((label, *values)).encode("utf-8"), "sha256").hex()


async def receive(reader):
    data = await reader.readline()
    if not data.endswith(b"\n") or len(data) > MAX_WIRE_BYTES:
        raise ValueError("Invalid frame.")
    return strict_json(data)


async def send(writer, value):
    data = canonical_json(value).encode("utf-8") + b"\n"
    if len(data) > MAX_WIRE_BYTES:
        raise ValueError("Invalid frame.")
    writer.write(data)
    await writer.drain()


def tool_arguments(name, arguments, *, enable_fc):
    if name not in TOOL_SCHEMAS or (name == "frag_fc_read" and not enable_fc) or not isinstance(arguments, dict):
        raise PolicyRejectedError()
    if len(canonical_json(arguments).encode("utf-8")) > MAX_INPUT_BYTES:
        raise ValueError()
    return TOOL_SCHEMAS[name].model_validate(arguments)
