# Run from an ordinary PowerShell window. This does not open or configure Codex.
[CmdletBinding(DefaultParameterSetName = 'Prepare')]
param(
    [Parameter(ParameterSetName = 'Prepare')][string]$PackageDir,
    [Parameter(ParameterSetName = 'Prepare')][string]$InstallRoot,
    [Parameter(ParameterSetName = 'Prepare')][switch]$IncludeDirectProbe,
    [Parameter(ParameterSetName = 'Prepare')][switch]$EnableFinanceCore,
    [Parameter(ParameterSetName = 'Prepare')][switch]$DesktopShortcut,
    [Parameter(Mandatory, ParameterSetName = 'ShortcutOnly')][string]$PreparedProject,
    [string]$DesktopDirectory = [Environment]::GetFolderPath('Desktop')
)

$ErrorActionPreference = 'Stop'
if (!$IsWindows -or $PSVersionTable.PSVersion -lt [version]'7.2' -or
    [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64') {
    throw 'Use x64 PowerShell 7.2 or later on Windows.'
}
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$maintenance = Join-Path $repo 'scripts/maintain-tmp.ps1'

if ($InstallRoot) {
    if ($IncludeDirectProbe) { throw 'Use the temporary setup for direct MCP probes.' }
    if ($InstallRoot -notmatch '^[A-Za-z]:[\\/]' -or $InstallRoot -match '["\r\n]') { throw 'Use an absolute local Windows installation path.' }
    $InstallRoot = [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetFullPath($InstallRoot))
    if ($InstallRoot -eq [IO.Path]::GetPathRoot($InstallRoot) -or $InstallRoot -eq $repo -or
        $InstallRoot.StartsWith($repo + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose a new installation directory outside this checkout.'
    }
    for ($path = $InstallRoot; $path; $path = [IO.Path]::GetDirectoryName($path)) {
        if ((Test-Path -LiteralPath $path) -and
            ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Linked installation paths are not supported.'
        }
    }
    if (Test-Path -LiteralPath $InstallRoot) { throw 'The installation directory already exists and was not changed.' }
}

function Write-ReviewCommand([string]$project) {
    $launcher = Join-Path $project 'Open-FRAG-Review.ps1'
    Write-Output ("  Review: pwsh -NoProfile -File '{0}'" -f $launcher.Replace("'", "''"))
}
function New-ReviewShortcut([string]$project, [string]$staging, [string]$destination, [string]$reviewIcon) {
    $launcher = Join-Path $project 'Open-FRAG-Review.ps1'
    $staged = Join-Path $staging 'FRAG Review.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($staged)
    # Prefer the standalone PowerShell over a Codex-bundled executable that may move on update.
    $standalone = Join-Path $env:ProgramFiles 'PowerShell/7/pwsh.exe'
    $shortcut.TargetPath = if (Test-Path -LiteralPath $standalone -PathType Leaf) { $standalone } else { Join-Path $PSHOME 'pwsh.exe' }
    $shortcut.Arguments = '-NoProfile -WindowStyle Hidden -File "' + $launcher + '"'
    $shortcut.WorkingDirectory = $project
    $shortcut.Description = 'Open FRAG Review for the prepared Codex project'
    if ($reviewIcon -and (Test-Path -LiteralPath $reviewIcon -PathType Leaf)) { $shortcut.IconLocation = "$reviewIcon,0" }
    $shortcut.Save()
    # Using a create-only copy also protects an existing shortcut if installs race.
    [IO.File]::Copy($staged, $destination, $false)
    Write-Output "Desktop shortcut: $destination"
}

if ($PreparedProject -or $DesktopShortcut) {
    if (!(Test-Path -LiteralPath $DesktopDirectory -PathType Container)) { throw 'The desktop directory is unavailable.' }
    $shortcutName = if ($EnableFinanceCore) { 'FRAG Review (Finance Core).lnk' } else { 'FRAG Review.lnk' }
    $destination = Join-Path (Resolve-Path -LiteralPath $DesktopDirectory).ProviderPath $shortcutName
    if (Test-Path -LiteralPath $destination) { throw "The $shortcutName shortcut already exists and was not changed." }
}
if ($PSCmdlet.ParameterSetName -eq 'ShortcutOnly') {
    if (!(Test-Path -LiteralPath $PreparedProject -PathType Container) -or
        !(Test-Path -LiteralPath (Join-Path $PreparedProject '.codex/config.toml') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $PreparedProject 'Open-FRAG-Review.ps1') -PathType Leaf)) {
        throw 'Not a prepared FRAG Codex project. Choose the trusted folder printed by FRAG setup.'
    }
    $project = (Resolve-Path -LiteralPath $PreparedProject).ProviderPath
    $run = & $maintenance -NewRun codex-review-shortcut -Disposable -OwnerProcessId $PID -ReserveMiB 1
    try { New-ReviewShortcut $project $run $destination }
    finally { & $maintenance -CloseRun $run }
    Write-Output "Codex project: $project"
    Write-ReviewCommand $project
    return
}

$version = (Get-Content -LiteralPath (Join-Path $repo 'package.json') -Raw | ConvertFrom-Json).version
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid FRAG checkout version.' }
if (!$PackageDir) { $PackageDir = Join-Path $repo "packages/v$version" }
$PackageDir = [IO.Path]::GetFullPath($PackageDir, $PWD.ProviderPath)
$manifest = Join-Path $PackageDir 'SHA256SUMS'
if (!(Test-Path -LiteralPath $manifest -PathType Leaf)) { throw "Missing checksum manifest: $manifest" }
$names = @("frag-host-$version.zip", "frag-codex-$version.zip", "frag-bridge-$version.vsix")
$hashes = @{}
foreach ($line in Get-Content -LiteralPath $manifest) {
    if ($line -notmatch '^([a-fA-F0-9]{64})  ([^ ]+)$' -or $Matches[2] -notin $names -or $hashes.ContainsKey($Matches[2])) {
        throw "Invalid SHA256SUMS. Use the matching FRAG $version package directory."
    }
    $hashes[$Matches[2]] = $Matches[1]
}
foreach ($name in $names) {
    if (!$hashes.ContainsKey($name) -or !(Test-Path -LiteralPath (Join-Path $PackageDir $name) -PathType Leaf)) {
        throw "Missing package or checksum: $name"
    }
}

$streams = @{}
$archives = @{}
$run = $null
$install = $null
try {
    foreach ($name in $names) {
        # Keep the same bytes open through extraction so a replacement cannot pass the check.
        $stream = [IO.File]::Open((Join-Path $PackageDir $name), 'Open', 'Read', 'Read')
        $streams[$name] = $stream
        if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $hashes[$name]) {
            throw "SHA-256 mismatch: $name"
        }
        $stream.Position = 0
    }

    foreach ($command in @('git.exe', 'uv.exe')) {
        if (!(Get-Command $command -CommandType Application -ErrorAction SilentlyContinue)) {
            throw "Required executable is missing from PATH: $command"
        }
    }
    $desktop = Get-AppxPackage -Name 'OpenAI.Codex' | Where-Object Status -eq 'Ok'
    if (!$desktop) { throw 'Install and register the Windows Codex desktop app for this user first.' }
    $framework = Get-ItemPropertyValue -LiteralPath 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -Name Release -ErrorAction SilentlyContinue
    if ($framework -lt 528040) { throw '.NET Framework 4.8 or later is required.' }
    $webView2 = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $runtime = foreach ($registry in @('HKLM:\SOFTWARE\WOW6432Node', 'HKCU:\SOFTWARE')) {
        $installed = Get-ItemPropertyValue -LiteralPath "$registry\Microsoft\EdgeUpdate\Clients\$webView2" -Name pv -ErrorAction SilentlyContinue
        if ($installed -as [version] -gt [version]'0.0.0.0') { $installed }
    }
    if (!$runtime) { throw 'The Evergreen WebView2 Runtime is required.' }
    $python = & uv.exe python find --no-project --no-config --no-python-downloads 3.12
    if ($LASTEXITCODE -ne 0 -or !$python) { throw 'Install Python 3.12 and ensure uv can find it.' }

    $unpacked = 0L
    foreach ($name in $names[0..1]) {
        $archive = [IO.Compression.ZipArchive]::new($streams[$name], 'Read', $true)
        $archives[$name] = $archive
        foreach ($entry in $archive.Entries) { $unpacked += $entry.Length }
    }
    if ($EnableFinanceCore) {
        # Different builds can have the same FRAG version and self-consistent
        # checksums. Verify the embedded reader before creating any project.
        $pins = Get-Content -LiteralPath (Join-Path $repo 'backend/frag_api/fc_reader.py') -Raw
        $readerVersion = [regex]::Match($pins, '(?m)^FC_VERSION = "(\d+\.\d+\.\d+)"\r?$').Groups[1].Value
        $readerHash = [regex]::Match($pins, '(?m)^FC_ARCHIVE_SHA256 = "([a-f0-9]{64})"\r?$').Groups[1].Value
        $readers = @($archives[$names[0]].Entries | Where-Object FullName -like 'resources/finance-core/*.zip')
        if (!$readerVersion -or !$readerHash -or $readers.Count -ne 1 -or
            $readers[0].FullName -cne "resources/finance-core/finance-core-frag-plugin-v$readerVersion.zip") {
            throw 'Host does not include the Finance Core reader pinned by this checkout.'
        }
        $readerStream = $readers[0].Open()
        try {
            if ((Get-FileHash -InputStream $readerStream -Algorithm SHA256).Hash -ne $readerHash) {
                throw 'Finance Core reader SHA-256 mismatch.'
            }
        } finally { $readerStream.Dispose() }
    }
    # The locked environment, dependency cache and synthetic review data need space too.
    $reserveMiB = [long][math]::Ceiling((160MB + 2 * $unpacked) / 1MB)
    $cache = if (!$InstallRoot) { Join-Path $repo '.tmp/uv-cache' }
    if ($cache -and (Test-Path -LiteralPath $cache) -and ((Get-Item -LiteralPath $cache -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'A linked dependency cache is not supported.'
    }
    $location = if ($InstallRoot) { $InstallRoot } else { $repo }
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($location))
    if ($drive.DriveType -eq [IO.DriveType]::Network) { throw 'FRAG requires a local installation drive.' }
    if ($drive.AvailableFreeSpace -lt $reserveMiB * 1MB) { throw 'Insufficient free disk space for FRAG setup.' }
    if ($InstallRoot) {
        $null = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($InstallRoot))
        $install = (New-Item -ItemType Directory -Path $InstallRoot).FullName
    } else {
        $run = & $maintenance -NewRun codex-quickstart -OwnerProcessId $PID -ReserveMiB $reserveMiB
        $install = $run
    }

    $hostBundle = Join-Path $install 'host-bundle'
    $pluginBundle = Join-Path $install 'plugin-bundle'
    [IO.Compression.ZipFileExtensions]::ExtractToDirectory($archives[$names[0]], $hostBundle)
    [IO.Compression.ZipFileExtensions]::ExtractToDirectory($archives[$names[1]], $pluginBundle)
    $installation = Join-Path $install 'host'
    $previousEnvironment = $env:UV_PROJECT_ENVIRONMENT
    $previousDownloads = $env:UV_PYTHON_DOWNLOADS
    $previousCache = $env:UV_CACHE_DIR
    try {
        $env:UV_PROJECT_ENVIRONMENT = Join-Path $installation 'backend/.venv'
        $env:UV_PYTHON_DOWNLOADS = 'never'
        if ($cache) { $env:UV_CACHE_DIR = $cache }
        & (Join-Path $hostBundle 'install-host.ps1') -EnableCodex -InstallPath $installation | Out-Host
    } finally {
        $env:UV_PROJECT_ENVIRONMENT = $previousEnvironment
        $env:UV_PYTHON_DOWNLOADS = $previousDownloads
        $env:UV_CACHE_DIR = $previousCache
    }

    $prepare = Join-Path $pluginBundle 'prepare-project.ps1'
    $pluginProject = Join-Path $install 'plugin-project'
    & $prepare -Project $pluginProject -HostInstallation $installation -PrivateRoot (Join-Path $install 'plugin-private') -EnableFinanceCore:$EnableFinanceCore | Out-Host
    if ($IncludeDirectProbe) {
        $directProject = Join-Path $install 'direct-project'
        & $prepare -Project $directProject -HostInstallation $installation -PrivateRoot (Join-Path $install 'direct-private') -ProjectMcpProbe -EnableFinanceCore:$EnableFinanceCore | Out-Host
    }
    if ($DesktopShortcut) {
        New-ReviewShortcut $pluginProject $install $destination (Join-Path $installation 'resources/codex/FragReview.exe')
    }
} catch {
    if ($InstallRoot -and $install) { Write-Warning "Incomplete installation retained at $install. Choose a new -InstallRoot to retry." }
    elseif ($run) { Write-Warning "Incomplete trial retained at $run. Run the same command again to start in a fresh directory." }
    throw
} finally {
    foreach ($archive in $archives.Values) { $archive.Dispose() }
    foreach ($stream in $streams.Values) { $stream.Dispose() }
    if ($run) { & $maintenance -CloseRun $run }
}

Write-Output "FRAG $version is prepared. Open and trust the selected project in your existing Windows Codex app."
if ($IncludeDirectProbe) {
    Write-Output "Direct MCP probe (test first): $directProject"
    Write-ReviewCommand $directProject
}
Write-Output "Plugin project: $pluginProject"
Write-ReviewCommand $pluginProject
if ($EnableFinanceCore) {
    Write-Output 'Finance Core tools are enabled but not connected. Import only a synthetic connection until the desktop gate passes.'
}
Write-Output 'Run Review in an ordinary PowerShell window and wait for "Ready for FRAG calls." Use only synthetic sources until the desktop gate passes.'
