[CmdletBinding()]
param(
    [switch]$Apply, [switch]$Auto, [string]$NewRun, [string]$CloseRun, [switch]$Disposable,
    [ValidateRange(0, 2147483647)][int]$OwnerProcessId = 0,
    [ValidateRange(1, 3650)][int]$RetentionDays = 14,
    [ValidateRange(1, 10240)][int]$MaxEvidenceMiB = 300,
    [ValidateRange(1, 365)][int]$PressureMinAgeDays = 2,
    [ValidateRange(1, 10240)][int]$MaxTotalMiB = 2048,
    [ValidateRange(0, 10240)][int]$ReserveMiB = 0,
    [ValidateRange(0, 10240)][int]$TargetMiB = 500,
    [string[]]$VerifiedFixture = @()
)
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$temporaryRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot '.tmp'))
$runsRoot = Join-Path $temporaryRoot 'runs'
$comparison = [StringComparison]::OrdinalIgnoreCase
$namePattern = '^\d{8}-\d{4}\+0800-[a-z][a-z0-9-]*-\d{2,}$'
if (@(@($NewRun, $CloseRun, $(if ($Apply) { 'apply' }), $(if ($Auto) { 'auto' })) | Where-Object { $_ }).Count -gt 1) { throw 'Choose one operation.' }

if ($NewRun -and $NewRun -cnotmatch '^[a-z][a-z0-9-]{1,47}$') { throw 'Purpose must be a short lowercase kebab-case identifier.' }
if ($VerifiedFixture.Count -and ($NewRun -or $CloseRun -or $Auto)) { throw 'VerifiedFixture requires a preview or an explicit -Apply.' }
$limit = [long]$MaxTotalMiB * 1MB
$needed = [long]$ReserveMiB * 1MB
if ($NewRun) { $needed += 1KB } # Include the manifest before considering any cleanup.
if ($needed -gt $limit) { throw 'Insufficient temporary storage for the requested reservation.' }
$targetBytes = [long][Math]::Min($TargetMiB, $MaxTotalMiB - 1) * 1MB

function Assert-Path([string]$target, [switch]$AllowMissing) {
    $target = [IO.Path]::GetFullPath($target)
    if (!$target.Equals($temporaryRoot, $comparison) -and !$target.StartsWith($temporaryRoot + '\', $comparison)) { throw 'Path escaped the temporary root.' }
    # Inspect from the root down, before touching anything behind a junction.
    $ancestor = $temporaryRoot
    while ($true) {
        try { $attributes = [IO.File]::GetAttributes($ancestor) }
        catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
            if ($AllowMissing) { break }
            throw
        }
        if ($attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked temporary paths are not allowed.' }
        if ($ancestor.Length -eq $target.Length) { break }
        $next = $target.IndexOf('\', $ancestor.Length + 1)
        $ancestor = if ($next -lt 0) { $target } else { $target.Substring(0, $next) }
    }
    return $target
}
function Read-Tree([string]$root, [switch]$KeepEntries) {
    $files = [Collections.Generic.List[IO.FileInfo]]::new()
    $dirs = [Collections.Generic.List[IO.DirectoryInfo]]::new()
    $blocked = [Collections.Generic.List[string]]::new()
    $links = [Collections.Generic.List[string]]::new()
    $bytes = [long]0
    $stack = [Collections.Generic.Stack[IO.DirectoryInfo]]::new()
    if (Test-Path -LiteralPath $root) { $stack.Push([IO.DirectoryInfo]::new((Assert-Path $root))) }
    while ($stack.Count) {
        $directory = $stack.Pop()
        # Include hidden/system entries. Never descend through a link or silently
        # ignore an inaccessible directory. Only cleanup needs a full file list.
        try {
            $directory.Refresh()
            if (!$directory.Exists) { $blocked.Add($directory.FullName); continue }
            if ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) { $links.Add($directory.FullName); continue }
            $entries = $directory.GetFileSystemInfos()
        }
        catch { $blocked.Add($directory.FullName); continue }
        foreach ($entry in $entries) {
            if ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) { $links.Add($entry.FullName); continue }
            if ($entry -is [IO.DirectoryInfo]) {
                if ($KeepEntries) { $dirs.Add($entry) }
                $stack.Push($entry)
            } else {
                $bytes += $entry.Length
                if ($KeepEntries) { $files.Add($entry) }
            }
        }
    }
    return [pscustomobject]@{files=$files; dirs=$dirs; blocked=$blocked; links=$links; bytes=$bytes}
}

function Get-ManifestPath([string]$runPath) {
    $path = Assert-Path (Join-Path $runPath 'run.json')
    $file = Get-Item -LiteralPath $path -Force
    if ($file.PSIsContainer -or $file.LinkType -or $file.Length -gt 16KB) { throw 'Unsafe run manifest.' }
    return $path
}

function Get-ClosedRuns {
    if (!(Test-Path -LiteralPath $runsRoot)) { return }
    $null = Assert-Path $runsRoot
    foreach ($directory in Get-ChildItem -LiteralPath $runsRoot -Directory -Force) {
        if ($directory.Name -cnotmatch $namePattern) { $namingWarnings.Add('runs/' + $directory.Name); continue }
        try {
            $manifestPath = Get-ManifestPath $directory.FullName
            $hash = (Get-FileHash -LiteralPath $manifestPath).Hash
            $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
            if ($manifest.status -isnot [string] -or $manifest.status -cne 'closed') { continue }
            if ($manifest.disposable -isnot [bool] -or
                $manifest.purpose -isnot [string] -or
                ($manifest.ownerProcessId -isnot [long] -and $manifest.ownerProcessId -isnot [int]) -or
                $manifest.ownerProcessId -le 0 -or !$manifest.closedAt -or
                $directory.Name -cnotmatch ('^\d{8}-\d{4}\+0800-' + [regex]::Escape($manifest.purpose) + '-\d{2,}$')) {
                throw 'Invalid closed manifest.'
            }
            $created = Read-Timestamp $manifest.createdAt
            $closed = Read-Timestamp $manifest.closedAt
            if ($created -gt $closed -or $closed -gt $now) { throw 'Invalid lifecycle.' }
            if (Get-Process -Id $manifest.ownerProcessId -ErrorAction SilentlyContinue) { continue }
            $run = [pscustomobject]@{path=$directory.FullName; name=$directory.Name; closed=$closed
                ageDays=($now-$created).TotalDays; disposable=$manifest.disposable
                manifestPath=$manifestPath; manifestHash=$hash; ownerProcessId=$manifest.ownerProcessId}
            $run
        } catch { $namingWarnings.Add('unclassified:' + $directory.Name) }
    }
}

function Read-Timestamp($stamp) {
    # PowerShell 7.5 deserializes ISO JSON dates; older releases retain strings.
    if ($stamp -is [DateTime]) { return [DateTimeOffset]$stamp }
    if ($stamp -is [string]) { return [DateTimeOffset]::ParseExact($stamp, 'o', [Globalization.CultureInfo]::InvariantCulture) }
    throw 'Invalid timestamp.'
}

function Get-ReviewedFixture([string]$name, $runs) {
    # A retained run never becomes disposable. Only accept individually
    # reviewed, old pytest bases, never profiles, installations or loose files.
    $parts = $name.Replace('\','/').Split('/')
    if ($parts.Count -ne 2 -or $parts[0] -cnotmatch $namePattern -or $parts[1] -cnotmatch '^[a-z][a-z0-9-]+$') {
        throw 'Expected an exact run-name/fixture-name pair.'
    }
    $run = $runs[$parts[0]]
    if (!$run -or $run.disposable -or ($now-$run.closed).TotalDays -lt $PressureMinAgeDays) { throw 'Not a stopped, retained, old run.' }
    $path = Assert-Path (Join-Path $run.path $parts[1])
    $cases = @(Get-ChildItem -LiteralPath $path -Force)
    if (!$cases.Count -or @($cases | Where-Object { !$_.PSIsContainer -or $_.Name -cnotmatch '^test_[a-zA-Z0-9_]+[0-9]$' }).Count) {
        throw 'Not a dedicated synthetic pytest base.'
    }
    $tree = Read-Tree $path -KeepEntries:$Apply
    if ($tree.links.Count -or $tree.blocked.Count) { throw 'Linked or unreadable fixture.' }
    return [pscustomobject]@{run=$run; path=$path; name=$name; tree=$tree}
}

function Invoke-Cleanup($inventory, [bool]$pressure, [bool]$write) {
    $runs = @{}
    foreach ($run in Get-ClosedRuns) { $runs[$run.name] = $run }
    $disposable = @(foreach ($run in $runs.Values) {
        if (!$run.disposable) { continue }
        $tree = Read-Tree $run.path -KeepEntries:$write
        if ($tree.blocked.Count -or $tree.links.Count) { continue }
        [pscustomobject]@{run=$run; path=$run.path; name=$run.name; tree=$tree}
    })
    $disposableBytes = [long]0
    foreach ($task in $disposable) { $disposableBytes += $task.tree.bytes }
    $tasks = @($disposable | Where-Object {
        $pressure -or $_.run.ageDays -ge $RetentionDays -or
        ($disposableBytes -gt ([long]$MaxEvidenceMiB*1MB) -and $_.run.ageDays -ge $PressureMinAgeDays)
    })
    foreach ($name in ($VerifiedFixture -replace '\\','/' | Sort-Object -Unique)) {
        $tasks += Get-ReviewedFixture $name $runs
    }
    $candidates = [Collections.Generic.List[string]]::new()
    $failures = [Collections.Generic.List[object]]::new()
    $deletedFiles = 0; $deletedBytes = 0L; $planned = 0L
    foreach ($task in ($tasks | Sort-Object { $_.run.closed }, name)) {
        if ($pressure -and $inventory.bytes - $planned -le $targetBytes) { break }
        $candidates.Add($task.name)
        if (!$write) { $planned += $task.tree.bytes; continue }
        $run = $task.run
        try {
            $null = Assert-Path $task.path
            $null = Get-ManifestPath $run.path
            if ((Get-FileHash -LiteralPath $run.manifestPath).Hash -ne $run.manifestHash -or
                (Get-Process -Id $run.ownerProcessId -ErrorAction SilentlyContinue)) { throw 'Run changed or its owner is active.' }
            foreach ($file in $task.tree.files) {
                if ($file.FullName -eq $run.manifestPath) { continue }
                $path = Assert-Path $file.FullName
                $current = [IO.FileInfo]::new($path)
                if (!$current.Exists -or $current.Length -ne $file.Length -or $current.LastWriteTimeUtc -ne $file.LastWriteTimeUtc) {
                    throw 'File changed after inventory.'
                }
                Remove-Item -LiteralPath $path -Force -ErrorAction Stop
                $deletedFiles++; $deletedBytes += $file.Length
            }
            foreach ($directory in ($task.tree.dirs | Sort-Object { $_.FullName.Length } -Descending)) {
                $null = Assert-Path $directory.FullName
                [IO.Directory]::Delete($directory.FullName, $false)
            }
            $null = Assert-Path $task.path
            if ($run.disposable) {
                # Leave the manifest in place on a partial or interrupted batch.
                $manifest = Get-ManifestPath $run.path
                if (@(Get-ChildItem -LiteralPath $task.path -Force).Count -ne 1 -or
                    (Get-FileHash -LiteralPath $manifest).Hash -ne $run.manifestHash) { throw 'New or changed run files.' }
                $length = [IO.FileInfo]::new($manifest).Length
                Remove-Item -LiteralPath $manifest -Force -ErrorAction Stop
                $deletedFiles++; $deletedBytes += $length
            }
            [IO.Directory]::Delete($task.path, $false)
        } catch {
            $failures.Add(@{run=$task.name; reason=$_.Exception.GetType().Name})
        }
        $planned = $deletedBytes
    }
    $after = if ($write -and $candidates.Count) { Read-Tree $temporaryRoot } else { $inventory }
    $projected = if ($write) { $after.bytes } else { $inventory.bytes - $planned }
    $summary = [ordered]@{
        mode=$(if ($Apply) {'apply'} elseif ($write) {'auto'} else {'inventory'})
        beforeMiB=[math]::Round($inventory.bytes/1MB,2); readableMiB=[math]::Round($after.bytes/1MB,2)
        maxTotalMiB=$MaxTotalMiB; targetMiB=$targetBytes/1MB; pressure=$pressure
        projectedMiB=[math]::Round($projected/1MB,2)
        remainingToTargetBytes=$(if ($pressure) { [math]::Max(0L, $projected - $targetBytes) } else { 0L })
        totalIsLowerBound=[bool]($after.blocked.Count -or $after.links.Count)
        aboveCeiling=($after.bytes -gt $limit); unreadablePaths=$after.blocked; linkedPaths=$after.links
        namingWarnings=$namingWarnings; eligibleRuns=$candidates
        deletedFiles=$deletedFiles; deletedBytes=$deletedBytes; failures=$failures
    }
    if (!$NewRun -and !$CloseRun) { $summary | ConvertTo-Json -Depth 4 }
    elseif ($pressure) {
        [Console]::Error.WriteLine("Temporary cleanup: $deletedFiles files, $deletedBytes bytes reclaimed; $($summary.readableMiB) readable MiB remain. Failures: $($failures.Count).")
        if ($summary.totalIsLowerBound) { [Console]::Error.WriteLine('Unreadable or linked paths were protected; totals are lower bounds.') }
    }
    if ($write -and $summary.remainingToTargetBytes) {
        [Console]::Error.WriteLine("Protected or unavailable state prevents the $($summary.targetMiB) MiB target; short by $($summary.remainingToTargetBytes) readable bytes.")
    }
    if ($failures.Count) { throw 'One or more temporary cleanup targets changed or could not be removed. Inspect the cleanup report.' }
    if ($write -and ($summary.aboveCeiling -or $after.bytes + $needed -gt $limit)) {
        throw 'Insufficient temporary storage under the workspace ceiling after safe cleanup.'
    }
}

# Serialize manifest changes, cleanup selection and removal for this checkout.
$rootHash = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($temporaryRoot.ToUpperInvariant()))
$mutex = [Threading.Mutex]::new($false, 'FRAG-tmp-' + [Convert]::ToHexString($rootHash))
$locked = $false
try {
    try { $locked = $mutex.WaitOne([TimeSpan]::FromMinutes(5)) }
    catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw 'Another temporary workspace operation is still running.' }
    $now = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8))
    if ($CloseRun) {
        $target = Assert-Path $CloseRun
        if (![IO.Path]::GetDirectoryName($target).Equals($runsRoot, $comparison) -or [IO.Path]::GetFileName($target) -notmatch $namePattern) { throw 'CloseRun requires a named task directly under .tmp/runs.' }
        $manifestPath = Get-ManifestPath $target
        $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
        $manifest.status = 'closed'
        $manifest | Add-Member -NotePropertyName closedAt -NotePropertyValue $now.ToString('o') -Force
        $manifest | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding utf8
    }

    $inventory = Read-Tree $temporaryRoot
    $pressure = $inventory.bytes + $needed -gt $limit
    if ($pressure -or $Apply -or !($NewRun -or $CloseRun -or $Auto)) {
        $targetBytes = [math]::Min($targetBytes, [math]::Max(0L, $limit - $needed))
        $allowedRoots = @('runs','evidence','packages','agents-dist','uv-cache','npm-cache','plugin-uploads','artifacts')
        $namingWarnings = @()
        if (Test-Path -LiteralPath $temporaryRoot) {
            $namingWarnings = @(Get-ChildItem -LiteralPath $temporaryRoot -Force | Where-Object { $_.Name -notin $allowedRoots } | Select-Object -ExpandProperty Name)
        }
        $evidenceRoot = Join-Path $temporaryRoot 'evidence'
        if (Test-Path -LiteralPath $evidenceRoot) {
            $null = Assert-Path $evidenceRoot
            $namingWarnings += @(Get-ChildItem -LiteralPath $evidenceRoot -Force | Where-Object { !$_.PSIsContainer -or $_.Name -notmatch $namePattern } | ForEach-Object { 'evidence/' + $_.Name })
        }
        $namingWarnings = [Collections.Generic.List[string]]::new([string[]]$namingWarnings)
        Invoke-Cleanup $inventory $pressure ([bool]($Apply -or $Auto -or $NewRun -or $CloseRun))
    }
    if ($NewRun) {
        if (!$pressure -and ($inventory.blocked.Count -or $inventory.links.Count)) { [Console]::Error.WriteLine('Temporary size is a lower bound: unreadable or linked legacy paths are protected.') }
        $null = Assert-Path $runsRoot -AllowMissing
        $null = New-Item -ItemType Directory -Path $runsRoot -Force
        $stem = $now.ToString('yyyyMMdd-HHmm') + '+0800-' + $NewRun
        for ($sequence = 1; $sequence -le 9999; $sequence++) {
            $target = Assert-Path -AllowMissing (Join-Path $runsRoot ('{0}-{1:D2}' -f $stem, $sequence))
            try { $null = New-Item -ItemType Directory -Path $target -ErrorAction Stop; break }
            catch { if (!(Test-Path -LiteralPath $target -PathType Container)) { throw } }
        }
        if ($sequence -gt 9999) { throw 'Minute collision limit reached.' }
        @{purpose=$NewRun; createdAt=$now.ToString('o'); status='active'; disposable=[bool]$Disposable;
          ownerProcessId=$(if ($OwnerProcessId) { $OwnerProcessId } else { $PID })} |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $target 'run.json') -Encoding utf8
        Write-Output $target
        return
    }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
