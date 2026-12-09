"""Private FC configuration and explicit GUI sub-selection. No secrets in API results."""
import base64
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from urllib.parse import urlsplit
from uuid import uuid4

from frag_api.errors import PluginValidationError, PolicyRejectedError
from frag_api.fc_reader import FC_INSTALLED_DIGEST, FC_VERSION, _checked_package, load_fc
from frag_api.request_spec import fingerprint, strict_json
from frag_api.schemas.plugin import FC_ITEM_PATTERN, PUBLISHED_LIVING_BALANCE

KEYS = ('FINANCE_CORE_PLUGIN_API_URL', 'FINANCE_CORE_PLUGIN_UI_URL',
        'FINANCE_CORE_PLUGIN_READ_TOKEN', 'FINANCE_CORE_PLUGIN_RECORDS_JSON')
MAX_CONFIGURATION_BYTES = 16 * 1024


def checked_file(state, must_exist=True):
    path = Path(state) / 'fc.env'
    for node in (path, *path.parents):
        if node.is_symlink() or (node.exists() and getattr(node.lstat(), 'st_file_attributes', 0) & 0x400):
            raise PluginValidationError()
    if path.exists():
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_CONFIGURATION_BYTES:
            raise PluginValidationError()
    elif must_exist:
        raise PluginValidationError()
    return path


def private_acl(path, create=False):
    if os.name != 'nt':
        if create:
            path.chmod(0o600)
        info = path.stat()
        return info.st_uid == os.getuid() and not stat.S_IMODE(info.st_mode) & 0o077
    # Native Windows ACLs, hidden helper, no credentials in command arguments/stdout.
    script = """$ErrorActionPreference='Stop'; $p='PATH'; $me=[Security.Principal.WindowsIdentity]::GetCurrent().User;
$allowed=@($me.Value,'S-1-5-18','S-1-5-32-544');
CREATE
$acl=Get-Acl -LiteralPath $p;
if (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $allowed) {exit 2};
foreach($r in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
 if($r.AccessControlType -eq 'Allow' -and $r.IdentityReference.Value -notin $allowed) {exit 2}
};
"""
    creation = """
$security=[Security.AccessControl.FileSecurity]::new(); $security.SetAccessRuleProtection($true,$false); $security.SetOwner($me);
foreach($sid in $allowed) {$security.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new($sid),[Security.AccessControl.FileSystemRights]::FullControl,[Security.AccessControl.AccessControlType]::Allow))};
$stream=[IO.FileSystemAclExtensions]::Create([IO.FileInfo]::new($p),[IO.FileMode]::CreateNew,[Security.AccessControl.FileSystemRights]::FullControl,[IO.FileShare]::None,4096,[IO.FileOptions]::None,$security);
$stream.Dispose();
""" if create else ''
    script = script.replace('CREATE', creation).replace('PATH', str(path).replace("'", "''"))
    try:
        result = subprocess.run(['pwsh', '-NoProfile', '-EncodedCommand', base64.b64encode(script.encode('utf-16-le')).decode()],
            capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def parse_configuration(text):
    try:
        if not isinstance(text, str) or len(text.encode('utf-8')) > MAX_CONFIGURATION_BYTES:
            raise PluginValidationError()
        values = {}
        for line in text.removeprefix('\ufeff').splitlines():
            if not line.strip() or line.startswith('#'):
                continue
            key, separator, value = line.partition('=')
            if not separator or key not in KEYS or key in values or not value or value != value.strip():
                raise PluginValidationError()
            values[key] = value
        values.setdefault(KEYS[1], 'http://127.0.0.1:5174')
        if set(values) != set(KEYS) or any(not 33 <= ord(c) <= 126 for c in values[KEYS[2]]):
            raise PluginValidationError()
        for key in KEYS[:2]:
            url = urlsplit(values[key])
            if (url.scheme != 'http' or url.hostname not in {'127.0.0.1', 'localhost'} or not url.port
                    or url.username or url.password or url.path not in {'', '/'} or url.query or url.fragment
                    or any(ord(c) <= 32 or ord(c) >= 127 for c in values[key])):
                raise PluginValidationError()
            values[key] = f'http://{url.hostname}:{url.port}'
        selection = strict_json(values[KEYS[3]])
        if (not isinstance(selection, dict) or len(selection) != 1
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', next(iter(selection)))):
            raise PluginValidationError()
        records = next(iter(selection.values()))
        if (not isinstance(records, list) or len(records) > 10
                or any(not isinstance(key, str) or not 1 <= len(key) <= 128 for key in records)
                or len(set(records)) != len(records)):
            raise PluginValidationError()
        values[KEYS[3]] = json.dumps(selection, separators=(',', ':'))
        return values
    except (OSError, ValueError, UnicodeError) as error:
        raise PluginValidationError() from error


def file_stamp(state):
    info = checked_file(state).stat()
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size


def read_configuration(state):
    path = checked_file(state)
    if not private_acl(path):
        raise PluginValidationError()
    before = file_stamp(state)
    try:
        with path.open('rb') as handle:
            content = handle.read(MAX_CONFIGURATION_BYTES + 1)
        values = parse_configuration(content.decode('utf-8-sig'))
        if before != file_stamp(state):
            raise PluginValidationError()
        return values, before
    except (OSError, ValueError, UnicodeError) as error:
        raise PluginValidationError() from error


@dataclass(frozen=True, repr=False)
class FcConnection:
    state: Path
    values: dict[str, str]
    stamp: tuple
    workspace_id: str = field(init=False)
    approval_binding: str = field(init=False)
    source_revision: str = field(init=False)
    version: str = field(init=False, default=FC_VERSION)
    digest: str = field(init=False, default=FC_INSTALLED_DIGEST)

    def __post_init__(self):
        workspace = next(iter(strict_json(self.values[KEYS[3]])))
        object.__setattr__(self, 'workspace_id', workspace)
        # This digest is private database metadata, not a source identity or a Webview value.
        object.__setattr__(self, 'approval_binding', fingerprint([self.values, self.stamp, FC_VERSION]))
        object.__setattr__(self, 'source_revision', fingerprint({'api': self.values[KEYS[0]], 'vault': workspace,
            'reader': self.digest}))

    @property
    def secret(self):
        return self.values[KEYS[2]]

    def check_file(self):
        if self.stamp != file_stamp(self.state):
            raise PluginValidationError()

    def reader(self, records):
        self.check_file()
        reader = load_fc(self.state / 'plugins', {
            **self.values, KEYS[3]: json.dumps({self.workspace_id: records}, separators=(',', ':')),
        })
        if reader is None:
            raise PluginValidationError()
        return replace(reader, configuration_check=self.check_file)

    def connection_options(self):
        if not private_acl(checked_file(self.state)):
            raise PluginValidationError()
        return self.reader([]).connection_options()

    def read_selected(self, workspace, records):
        if workspace != self.workspace_id:
            raise PolicyRejectedError()
        return self.reader(records).read_selected(workspace, records)


def configured_reader(state):
    path = checked_file(state, must_exist=False)
    if _checked_package(Path(state) / 'plugins', 'finance-core') is None or not path.exists():
        return None
    values, stamp = read_configuration(state)
    return FcConnection(Path(state), values, stamp)


def import_configuration(state, text):
    """Validate the exact FC export and authenticate its one-Vault catalog before touching fc.env."""
    path = checked_file(state, must_exist=False)
    if path.exists() and not private_acl(path):
        raise PluginValidationError()
    before = file_stamp(state) if path.exists() else None
    values = parse_configuration(text)
    reader = load_fc(Path(state) / 'plugins', values)
    if reader is None:
        raise PluginValidationError()
    options = reader.connection_options()
    if before is not None:
        try:
            old, _ = read_configuration(state)
        except PluginValidationError:
            old = None  # A private, unconfigured legacy template can be replaced.
        if old == values and before == file_stamp(state):
            return FcConnection(Path(state), values, before), options

    pending = path.with_name(f'.fc-import-{uuid4().hex}.tmp')
    owned = False
    try:
        if os.name != 'nt':
            os.close(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            owned = True
        if not private_acl(pending, create=True):
            raise PluginValidationError()
        owned = True
        with pending.open('wb') as handle:
            handle.write(''.join(f'{key}={values[key]}\n' for key in KEYS).encode('utf-8'))
            handle.flush()
            os.fsync(handle.fileno())
        current = file_stamp(state) if checked_file(state, must_exist=False).exists() else None
        if current != before or (current is not None and not private_acl(path)):
            raise PluginValidationError()
        os.replace(pending, path)
        owned = False
        return FcConnection(Path(state), values, file_stamp(state)), options
    except OSError as error:
        raise PluginValidationError() from error
    finally:
        if owned:
            pending.unlink(missing_ok=True)


def catalog_id(record_id):
    if re.fullmatch(rf'finance-item:{FC_ITEM_PATTERN}', record_id):
        return record_id.removeprefix('finance-item:')
    kind, _, dates = record_id.partition(':')
    today = datetime.now(timezone(timedelta(hours=8))).date()
    try:
        if match := re.fullmatch(rf'{PUBLISHED_LIVING_BALANCE}(account:[a-f0-9]{{32}}):([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})', record_id):
            return match[1] if date.fromisoformat(match[2]) <= today else None
        if kind == 'monthly-review' and re.fullmatch(r'\d{4}-\d{2}', dates) and date(1, 3, 1) <= date.fromisoformat(dates + '-01') < today.replace(day=1):
            return 'report:' + kind
        if kind == 'month-to-date' and re.fullmatch(r'\d{4}-\d{2}-\d{2}', dates) and date.fromisoformat(dates) <= today:
            return 'report:' + kind
        if kind == 'economic-evidence' and re.fullmatch(r'\d{4}-\d{2}-\d{2}:\d{4}-\d{2}-\d{2}', dates):
            start, end = (date.fromisoformat(value) for value in dates.split(':'))
            if 0 < (end - start).days <= 366:
                return 'report:' + kind
    except ValueError:
        pass
    return None


def authorized_records(options, selected):
    if selected is None or options['workspace']['id'] != selected.workspace_id:
        raise PolicyRejectedError()
    items = {item['id']: item for item in options['items']}
    allowed = {}
    for record in selected.record_ids:
        item = items.get(catalog_id(record))
        if item is None:
            continue
        if record.startswith(PUBLISHED_LIVING_BALANCE):
            grant = options['readGrant']
            if item['kind'] != 'account' or item['segment'] != 'living' or grant['mode'] != 'selected' or item['id'] not in grant['itemIds']:
                continue
            label = item['label']
            item = {**item, 'accountLabel': label, 'label': f"{label} · Published Living balance · {record.rsplit(':', 1)[1]}"}
        allowed[record] = item
    return allowed


def ensure_bundled_reader(installation, state):
    from frag_api.fc_reader import install_fc, _checked_package
    archive = Path(installation) / f'resources/finance-core/finance-core-frag-plugin-v{FC_VERSION}.zip'
    if not archive.is_file():
        raise PluginValidationError()
    current = Path(state) / 'plugins/finance-core/current.json'
    if current.exists():
        if (any(node.is_symlink() or (node.exists() and getattr(node.lstat(), 'st_file_attributes', 0) & 0x400)
                for node in (current, *current.parents)) or not current.is_file()
                or current.stat().st_nlink != 1 or current.stat().st_size > 16 * 1024):
            raise PluginValidationError()
        value = json.loads(current.read_text('utf-8-sig'))
        if not isinstance(value, dict) or set(value) != {'enabled', 'version'} or type(value['enabled']) is not bool:
            raise PluginValidationError()
        if value.get('enabled') is False:
            return  # Preserve the explicit disable switch across upgrades.
        if value.get('version') == FC_VERSION:
            if _checked_package(Path(state) / 'plugins', 'finance-core') is None:
                raise PluginValidationError()
            return
    install_fc(archive, Path(state))
