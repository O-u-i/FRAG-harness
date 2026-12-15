$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$version = (Get-Content -LiteralPath (Join-Path $repo 'package.json') -Raw | ConvertFrom-Json).version
$maintenance = Join-Path $repo 'scripts/maintain-tmp.ps1'
$run = & $maintenance -NewRun codex-installer-tests -Disposable -OwnerProcessId $PID
$originalInterruption = $env:FRAG_TEST_INTERRUPT_INSTALL

function Expect-Failure([scriptblock]$action, [string]$message) {
    try { & $action | Out-Null }
    catch {
        if ($_.Exception.Message -like "*$message*") { return }
        throw
    }
    throw "Expected failure: $message"
}

try {
    $fixture = Join-Path $run "checkout with spaces"
    $entryFolder = Join-Path $fixture 'integrations/codex'
    $scripts = Join-Path $fixture 'scripts'
    $packages = Join-Path $fixture "packages/v$version"
    $members = Join-Path $run 'bundle members'
    $desktop = Join-Path $run 'test desktop'
    $runs = Join-Path $fixture '.tmp/runs'
    New-Item -ItemType Directory -Path $entryFolder,$scripts,$packages,$members,$desktop | Out-Null
    @{version=$version} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $fixture 'package.json')
    $entry = Join-Path $entryFolder 'Install-FRAG-Codex.ps1'
    $allocator = Join-Path $scripts 'maintain-tmp.ps1'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Install-FRAG-Codex.ps1') -Destination $entry
    Copy-Item -LiteralPath $maintenance -Destination $allocator
    $pinDir = New-Item -ItemType Directory -Path (Join-Path $fixture 'backend/frag_api')
    $pinFile = Join-Path $pinDir.FullName 'fc_reader.py'
    $reader = Join-Path $members 'synthetic-reader.zip'
    Set-Content -LiteralPath $reader -Value 'Synthetic reader bytes only'
    $readerDigest = (Get-FileHash -LiteralPath $reader).Hash.ToLowerInvariant()

    $stubs = [ordered]@{
        "frag-host-$version.zip" = @'
param([string]$InstallPath, [switch]$EnableCodex)
if (!$EnableCodex) { throw 'Missing Codex install mode.' }
New-Item -ItemType Directory -Path $InstallPath | Out-Null
Set-Content -LiteralPath (Join-Path $InstallPath 'started.txt') -Value 'synthetic'
if ($env:FRAG_TEST_INTERRUPT_INSTALL) { throw 'Simulated interruption after Host write.' }
'@
        "frag-codex-$version.zip" = @'
param([string]$Project, [string]$HostInstallation, [string]$PrivateRoot,
      [switch]$ProjectMcpProbe, [switch]$EnableFinanceCore, [switch]$IncludeSkill)
if ($IncludeSkill) { throw 'The optional Skill must start disabled.' }
New-Item -ItemType Directory -Path $Project,$PrivateRoot | Out-Null
New-Item -ItemType Directory -Path (Join-Path $Project '.codex') | Out-Null
Set-Content -LiteralPath (Join-Path $Project '.codex/config.toml') -Value '# synthetic'
Set-Content -LiteralPath (Join-Path $Project 'Open-FRAG-Review.ps1') -Value 'throw "The installer must not run Review."'
@{host=$HostInstallation; private=$PrivateRoot; direct=[bool]$ProjectMcpProbe; financeCore=[bool]$EnableFinanceCore} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Project 'config.json')
'@
        "frag-bridge-$version.vsix" = 'synthetic rollback archive'
    }
    $files = @('install-host.ps1', 'prepare-project.ps1', 'unused.txt')
    $i = 0
    $checksums = foreach ($name in $stubs.Keys) {
        $member = Join-Path $members $files[$i++]
        Set-Content -LiteralPath $member -Value $stubs[$name]
        $archive = Join-Path $packages $name
        Compress-Archive -LiteralPath $member -DestinationPath ($archive + '.zip')
        Move-Item -LiteralPath ($archive + '.zip') -Destination $archive
        if ($name -eq "frag-host-$version.zip") {
            $hostZip = [IO.Compression.ZipFile]::Open($archive, 'Update')
            try {
                $null = [IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                    $hostZip, $reader, 'resources/finance-core/finance-core-frag-plugin-v1.2.3.zip')
            } finally { $hostZip.Dispose() }
        }
        "$((Get-FileHash -LiteralPath $archive).Hash)  $name"
    }
    $manifest = Join-Path $packages 'SHA256SUMS'
    $checksums | Set-Content -LiteralPath $manifest -Encoding ascii

    $vsix = Join-Path $packages "frag-bridge-$version.vsix"
    $held = Join-Path $members 'held.vsix'
    Move-Item -LiteralPath $vsix -Destination $held
    Expect-Failure { & $entry -PackageDir $packages } 'Missing package or checksum'
    Move-Item -LiteralPath $held -Destination $vsix
    $broken = $checksums.Clone()
    $broken[-1] = ('0' * 64) + "  frag-bridge-$version.vsix"
    $broken | Set-Content -LiteralPath $manifest -Encoding ascii
    Expect-Failure { & $entry -PackageDir $packages } 'SHA-256 mismatch: frag-bridge'
    $checksums | Set-Content -LiteralPath $manifest -Encoding ascii

    & {
        function Get-AppxPackage { param($Name) }
        Expect-Failure { & $entry -PackageDir $packages } 'Install and register the Windows Codex desktop app'
    }
    if (Test-Path -LiteralPath $runs) { throw 'Missing desktop prerequisite created an installation run.' }

    @('FC_VERSION = "1.2.2"', ('FC_ARCHIVE_SHA256 = "' + $readerDigest + '"')) | Set-Content -LiteralPath $pinFile
    Expect-Failure { & $entry -PackageDir $packages -EnableFinanceCore } 'reader pinned by this checkout'
    @('FC_VERSION = "1.2.3"', ('FC_ARCHIVE_SHA256 = "' + ('0' * 64) + '"')) | Set-Content -LiteralPath $pinFile
    Expect-Failure { & $entry -PackageDir $packages -EnableFinanceCore } 'reader SHA-256 mismatch'
    if (Test-Path -LiteralPath $runs) { throw 'Reader mismatch allocated an installation run.' }
    @('FC_VERSION = "1.2.3"', ('FC_ARCHIVE_SHA256 = "' + $readerDigest + '"')) | Set-Content -LiteralPath $pinFile

    # Exercise the real allocation branch at a smaller ceiling without writing a large fixture.
    $scriptText = Get-Content -LiteralPath $allocator -Raw
    $scriptText.Replace('$MaxTotalMiB = 2048', '$MaxTotalMiB = 1') | Set-Content -LiteralPath $allocator
    Expect-Failure { & $entry -PackageDir $packages } 'Insufficient temporary storage'
    if (Test-Path -LiteralPath $runs) { throw 'Preflight refusal created an installation run.' }
    Copy-Item -LiteralPath $maintenance -Destination $allocator -Force

    $env:FRAG_TEST_INTERRUPT_INSTALL = '1'
    Expect-Failure { & $entry -PackageDir $packages } 'Simulated interruption'
    $failed = (Get-ChildItem -LiteralPath $runs -Directory).FullName
    if (!(Test-Path -LiteralPath (Join-Path $failed 'host/started.txt')) -or
        (Test-Path -LiteralPath (Join-Path $failed 'plugin-project'))) { throw 'Unexpected interrupted trial state.' }
    $env:FRAG_TEST_INTERRUPT_INSTALL = $null

    Push-Location $fixture
    try { $launcher = & $entry -PackageDir ".\packages\v$version" -IncludeDirectProbe }
    finally { Pop-Location }
    $fresh = (Get-ChildItem -LiteralPath $runs -Directory | Where-Object FullName -ne $failed).FullName
    $plugin = Get-Content -LiteralPath (Join-Path $fresh 'plugin-project/config.json') -Raw | ConvertFrom-Json
    $direct = Get-Content -LiteralPath (Join-Path $fresh 'direct-project/config.json') -Raw | ConvertFrom-Json
    if ($plugin.direct -or !$direct.direct -or $plugin.financeCore -or $direct.financeCore -or $plugin.host -ne $direct.host -or
        $plugin.host -ne (Join-Path $fresh 'host') -or $plugin.private -eq $direct.private -or
        @($launcher -match "Review: pwsh -NoProfile -File '.*checkout with spaces.*Open-FRAG-Review.ps1'").Count -ne 2) {
        throw 'Retry did not prepare the expected independent projects and quoted launch commands.'
    }
    & $entry | Out-Null
    $all = @(Get-ChildItem -LiteralPath $runs -Directory)
    if ($all.Count -ne 3) { throw 'The plugin-only setup did not allocate a fresh run.' }
    $default = ($all | Where-Object FullName -notin @($failed,$fresh)).FullName
    if (!(Test-Path -LiteralPath (Join-Path $default 'plugin-project/config.json')) -or
        (Test-Path -LiteralPath (Join-Path $default 'direct-project'))) { throw 'Expected only the plugin project by default.' }

    $pluginProject = Join-Path $fresh 'plugin-project'
    $link = Join-Path $desktop 'FRAG Review.lnk'
    Expect-Failure { & $entry -PreparedProject $fresh -DesktopDirectory $desktop } 'Not a prepared FRAG Codex project'
    & $entry -PreparedProject $pluginProject -DesktopDirectory $desktop | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($link)
    $standalone = Join-Path $env:ProgramFiles 'PowerShell/7/pwsh.exe'
    $expectedTarget = if (Test-Path -LiteralPath $standalone -PathType Leaf) { $standalone } else { Join-Path $PSHOME 'pwsh.exe' }
    if ($shortcut.TargetPath -ne $expectedTarget -or $shortcut.WorkingDirectory -ne $pluginProject -or
        $shortcut.Arguments -ne ('-NoProfile -WindowStyle Hidden -File "' + (Join-Path $pluginProject 'Open-FRAG-Review.ps1') + '"')) {
        throw 'The desktop shortcut does not launch only the Review script for the prepared project.'
    }
    $before = (Get-FileHash -LiteralPath $link).Hash
    Expect-Failure { & $entry -PreparedProject (Join-Path $fresh 'direct-project') -DesktopDirectory $desktop } 'already exists'
    if ($before -ne (Get-FileHash -LiteralPath $link).Hash -or
        @(Get-ChildItem -LiteralPath $runs -Directory -Filter '*-codex-quickstart-*').Count -ne 3) {
        throw 'The existing-project mode overwrote the shortcut or installed another Host.'
    }
    $otherDesktop = Join-Path $run 'another test desktop'
    New-Item -ItemType Directory -Path $otherDesktop | Out-Null
    & $entry -EnableFinanceCore -IncludeDirectProbe -DesktopShortcut -DesktopDirectory $otherDesktop | Out-Null
    $fc = (Get-ChildItem -LiteralPath $runs -Directory -Filter '*-codex-quickstart-*' |
        Where-Object FullName -notin @($failed,$fresh,$default)).FullName
    foreach ($project in @('plugin-project', 'direct-project')) {
        if (!(Get-Content -LiteralPath (Join-Path $fc "$project/config.json") -Raw | ConvertFrom-Json).financeCore) {
            throw 'Finance Core opt-in was not passed to both requested projects.'
        }
    }
    $newLink = Join-Path $otherDesktop 'FRAG Review (Finance Core).lnk'
    if (!(Test-Path -LiteralPath $newLink) -or $shell.CreateShortcut($newLink).WorkingDirectory -ne (Join-Path $fc 'plugin-project')) {
        throw 'A new install must pin the plugin project, not the optional direct probe.'
    }
    $app = Join-Path $run 'local app folder/FRAG Codex'
    $appDesktop = Join-Path $run 'local app test desktop'
    New-Item -ItemType Directory -Path $appDesktop | Out-Null
    $scriptText.Replace('$MaxTotalMiB = 2048', '$MaxTotalMiB = 1') | Set-Content -LiteralPath $allocator
    Expect-Failure { & $entry -InstallRoot (Join-Path $fixture 'in checkout') } 'outside this checkout'
    Expect-Failure { & $entry -InstallRoot $app -IncludeDirectProbe } 'temporary setup for direct MCP'
    & $entry -InstallRoot $app -EnableFinanceCore -DesktopShortcut -DesktopDirectory $appDesktop | Out-Null
    $appLink = Join-Path $appDesktop 'FRAG Review (Finance Core).lnk'
    $appProject = Join-Path $app 'plugin-project'
    $appState = Get-Content -LiteralPath (Join-Path $appProject 'config.json') -Raw | ConvertFrom-Json
    if ($appState.host -ne (Join-Path $app 'host') -or $appState.private -ne (Join-Path $app 'plugin-private') -or
        !$appState.financeCore -or $appState.direct -or $shell.CreateShortcut($appLink).WorkingDirectory -ne $appProject -or
        @(Get-ChildItem -LiteralPath $runs -Directory -Filter '*-codex-quickstart-*').Count -ne 4) {
        throw 'The local app installation allocated a temporary trial or used the wrong Host, project, or private root.'
    }
    Expect-Failure { & $entry -InstallRoot $app -EnableFinanceCore } 'directory already exists'
    Write-Output 'PASS: verified packages, capacity refusals, retry, disjoint install modes, Finance Core opt-in and create-only desktop shortcuts.'
} finally {
    $env:FRAG_TEST_INTERRUPT_INSTALL = $originalInterruption
    & $maintenance -CloseRun $run
}
