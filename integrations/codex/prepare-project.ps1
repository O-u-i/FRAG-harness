# Run from the extracted FRAG Codex plugin bundle, never from Chat.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Project,
    [Parameter(Mandatory)][string]$HostInstallation,
    [Parameter(Mandatory)][string]$PrivateRoot,
    [switch]$ProjectMcpProbe,
    [switch]$EnableFinanceCore,
    [switch]$IncludeSkill
)
$ErrorActionPreference = 'Stop'
$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'plugin/plugin.json') -Raw | ConvertFrom-Json
function LocalPath([string]$Value) {
    if ($Value -notmatch '^[A-Za-z]:[\\/]' -or $Value.Contains('"') -or $Value.Contains("`n") -or $Value.Contains("`r")) { throw 'Use absolute local Windows paths.' }
    $path = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($Value))
    if ($path -eq [IO.Path]::GetPathRoot($path)) { throw 'A drive root is not a project, Host, or private root.' }
    for ($dir = $path; $dir; $dir = [IO.Path]::GetDirectoryName($dir)) {
        if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Linked paths are not supported.' }
    }
    return $path
}
function Disjoint($A,$B) {
    if ($A -eq $B -or $A.StartsWith($B + '\', [StringComparison]::OrdinalIgnoreCase) -or $B.StartsWith($A + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Project, private state and Host must be disjoint.' }
}
function TomlString([string]$Value) { ConvertTo-Json -InputObject $Value -Compress }
$Project = LocalPath $Project
$HostInstallation = LocalPath $HostInstallation
$PrivateRoot = LocalPath $PrivateRoot
Disjoint $Project $HostInstallation
Disjoint $Project $PrivateRoot
Disjoint $HostInstallation $PrivateRoot
$python = Join-Path $HostInstallation 'backend/.venv/Scripts/python.exe'
$review = Join-Path $HostInstallation 'resources/codex/FragReview.exe'
if (!(Test-Path -LiteralPath $python -PathType Leaf) -or !(Test-Path -LiteralPath $review -PathType Leaf)) { throw 'Install the matching Host with -EnableCodex first.' }
$version = & $python -I -B -c "from frag_api.schemas.governance import HOST_VERSION; import mcp; print(HOST_VERSION)"
if ($LASTEXITCODE -ne 0 -or $version -ne $manifest.version) { throw 'Host and plugin versions do not match.' }
if ((Test-Path -LiteralPath $Project) -and @(Get-ChildItem -LiteralPath $Project -Force).Count) { throw 'Choose a new empty dedicated project. No existing configuration is overwritten.' }
if (Test-Path -LiteralPath $PrivateRoot) { throw 'Choose a new private root that does not exist. No previous FRAG state is imported.' }
$owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = [Security.AccessControl.DirectorySecurity]::new()
$acl.SetOwner($owner)
$acl.SetAccessRuleProtection($true,$false)
foreach ($sid in @($owner.Value,'S-1-5-18','S-1-5-32-544')) {
    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
        [Security.Principal.SecurityIdentifier]::new($sid), 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
}
[IO.FileSystemAclExtensions]::Create([IO.DirectoryInfo]::new($PrivateRoot),$acl)
$savedAcl = Get-Acl -LiteralPath $PrivateRoot
if (!$savedAcl.AreAccessRulesProtected -or $savedAcl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $owner.Value -or
    @($savedAcl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]) | Where-Object {
        $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -notin @($owner.Value,'S-1-5-18','S-1-5-32-544')
    }).Count) { throw 'Could not verify the new private root ACL. Do not use this project.' }
New-Item -ItemType Directory -Path $Project -Force | Out-Null
& git init --quiet --template= $Project
if ($LASTEXITCODE -ne 0) { throw 'The dedicated project could not be initialized.' }
$info = Join-Path $Project '.git/info'
New-Item -ItemType Directory -Path (Join-Path $Project '.codex'),$info -Force | Out-Null
Set-Content -LiteralPath (Join-Path $info 'exclude') -Value @('/.codex/','/.agents/','/plugins/','/Open-FRAG-Review.ps1') -Encoding ascii
# Distinct repo markets keep the same-version bundles out of each other's Codex cache slots.
$projectHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($Project.ToLowerInvariant()))).ToLowerInvariant()
$market = 'frag-project-' + $projectHash.Substring(0,24)
$names = @('frag_search','frag_read')
$toolArgs = @('-I','-B','-X','utf8','-m','frag_api.codex_mcp','--workspace',$Project,'--private-root',$PrivateRoot,'--installation',$HostInstallation)
if ($EnableFinanceCore) { $toolArgs += '--enable-fc'; $names += 'frag_fc_read' }
$config = @"
approval_policy = "never"
default_permissions = "frag-evidence"
web_search = "disabled"

[windows]
sandbox = "mxc"

[agents]
enabled = false

[plugins._default]
enabled = false

[features]
shell_tool = false
unified_exec = false
code_mode = false
browser_use = false
browser_use_external = false
browser_use_full_cdp_access = false
in_app_browser = false
computer_use = false
in_app_local_automation = false
hooks = false
memories = false
apps = false
remote_plugin = false
enable_mcp_apps = false
skill_mcp_dependency_install = false
view_image = false
remote_control = false
plugin_sharing = false
goals = false

[permissions.frag-evidence.filesystem]
":minimal" = "read"
$(TomlString $PrivateRoot) = "deny"
$(TomlString $HostInstallation) = "deny"

[permissions.frag-evidence.filesystem.":workspace_roots"]
"." = "read"

[permissions.frag-evidence.network]
enabled = false

[browser_use.default_origin_policy]
access = "deny"

[computer_use]
default_app_access = "deny"

# Disable desktop Artifact Session. This client still requires a transport field for a disabled MCP server.
[mcp_servers.artifact_session]
command = ""
enabled = false

"@
if ($ProjectMcpProbe) {
    $config += @"

[mcp_servers.frag]
command = $(TomlString $python)
args = $(ConvertTo-Json -InputObject $toolArgs -Compress)
cwd = $(TomlString $Project)
required = true
tool_timeout_sec = 320
enabled_tools = $(ConvertTo-Json -InputObject $names -Compress)
"@
    foreach ($tool in $names) { $config += "`n[mcp_servers.frag.tools.$tool]`noutput_token_limit = 32768`n" }
} else {
    $path = Join-Path $Project 'plugins/frag-evidence'
    $metadata = Join-Path $Project '.agents/plugins'
    New-Item -ItemType Directory -Path (Join-Path $path '.codex-plugin'),$metadata -Force | Out-Null
    $legacy = @{ name = $manifest.name; version = $manifest.version; description = $manifest.description; license = 'MIT'; mcpServers = './.mcp.json' }
    if ($IncludeSkill) {
        $legacy.skills = './skills/'
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'plugin/skills') -Destination $path -Recurse
    }
    $legacy | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $path '.codex-plugin/plugin.json')
    $toolOptions = @{}
    foreach ($tool in $names) { $toolOptions[$tool] = @{ output_token_limit = 32768 } }
    $server = @{command=$python;args=$toolArgs;cwd=$Project;required=$true;tool_timeout_sec=320;enabled_tools=$names;tools=$toolOptions}
    @{mcpServers=@{frag=$server}} | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $path '.mcp.json')
    @{
        name=$market
        interface=@{displayName='FRAG (this project)'}
        plugins=@(@{
            name='frag-evidence'; source=@{source='local';path='./plugins/frag-evidence'}
            policy=@{installation='AVAILABLE';authentication='ON_INSTALL'}; category='Productivity'
        })
    } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $metadata 'marketplace.json')
    $config += "`n[plugins.`"$($manifest.name)@$market`"]`nenabled = true`n"
}
Set-Content -LiteralPath (Join-Path $Project '.codex/config.toml') -Value $config -Encoding utf8NoBOM
$uiArgs = @($Project,$PrivateRoot,(Join-Path $PrivateRoot ('review-profile-' + $projectHash)))
if ($EnableFinanceCore) { $uiArgs += '--enable-fc' }
# Single-quoted PowerShell literals, including apostrophes in a local directory.
$launch = '& ' + ((@($review) + $uiArgs | ForEach-Object { "'" + $_.Replace("'","''") + "'" }) -join ' ')
Set-Content -LiteralPath (Join-Path $Project 'Open-FRAG-Review.ps1') -Value $launch -Encoding utf8NoBOM
Write-Output 'Dedicated project prepared. No user/global Codex settings were changed. Use synthetic data until the desktop gate passes.'
