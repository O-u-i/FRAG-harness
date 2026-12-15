$ErrorActionPreference = 'Stop'
$allocator = Join-Path $PSScriptRoot 'maintain-tmp.ps1'
# Exercise -Apply only inside a synthetic repository. An unrelated developer
# run must never become a cleanup target between the preview and the test.
$sandbox = & $allocator -NewRun maintenance-tests -Disposable -OwnerProcessId $PID -ReserveMiB 4
$temporaryRoot = Join-Path $sandbox '.tmp'
$maintenance = Join-Path $sandbox 'scripts/maintain-tmp.ps1'
$owned = [Collections.Generic.List[string]]::new()
function Assert-True([bool]$condition, [string]$message) { if (!$condition) { throw $message } }
function Assert-Rejected([scriptblock]$operation, [string]$expected) {
    try { & $operation | Out-Null }
    catch { if ($_.Exception.Message -like "*$expected*") { return }; throw }
    throw "Expected refusal: $expected"
}
function Fixture([string]$status, [object]$disposable, [int]$age, [int]$owner) {
    $run = & $maintenance -NewRun maintenance-fixture -Disposable -OwnerProcessId $owner
    $owned.Add($run)
    $manifest = Get-Content -LiteralPath (Join-Path $run 'run.json') -Raw | ConvertFrom-Json
    $manifest.createdAt = [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(8)).AddDays(-$age).ToString('o')
    $manifest.status = $status; $manifest.disposable = $disposable
    if ($status -eq 'closed') { $manifest | Add-Member -NotePropertyName closedAt -NotePropertyValue $manifest.createdAt -Force }
    $manifest | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $run 'run.json') -Encoding utf8
    Set-Content -LiteralPath (Join-Path $run 'synthetic.txt') -Value 'Synthetic temporary fixture.'
    return $run
}
try {
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $maintenance)
    Copy-Item -LiteralPath $allocator -Destination $maintenance
    $expiredOne = Fixture closed $true 15 999999
    $expiredTwo = Fixture closed $true 15 999999
    Assert-True ($expiredOne -ne $expiredTwo) 'Same-minute allocations collided.'
    Assert-True ([IO.Path]::GetFileName($expiredOne) -match '^\d{8}-\d{4}\+0800-maintenance-fixture-\d{2,}$') 'Minute/timezone naming failed.'
    $live = Fixture closed $true 15 $PID
    $active = Fixture active $true 15 999999
    $unique = Fixture closed $false 15 999999
    $malformed = Fixture closed 'true' 15 999999
    $incomplete = Fixture active $true 15 999999
    $incompletePath = Join-Path $incomplete 'run.json'
    (Get-Content -LiteralPath $incompletePath -Raw).Replace('"active"','"closed"') | Set-Content -LiteralPath $incompletePath
    $recent = Fixture closed $true 0 999999
    $pressureOld = Fixture closed $true 3 999999
    $pressureYoung = Fixture closed $true 1 999999
    [IO.File]::WriteAllBytes((Join-Path $pressureOld 'synthetic.txt'), [byte[]]::new(600KB))
    [IO.File]::WriteAllBytes((Join-Path $pressureYoung 'synthetic.txt'), [byte[]]::new(600KB))
    $preview = & $maintenance | ConvertFrom-Json
    Assert-True ($preview.readableMiB -ge 1.17 -and !$preview.totalIsLowerBound) 'Inventory lost fixture bytes.'
    $expected = @($expiredOne,$expiredTwo) | ForEach-Object { [IO.Path]::GetFileName($_) }
    Assert-True ($preview.eligibleRuns.Count -eq 2 -and @($preview.eligibleRuns | Where-Object { $_ -notin $expected }).Count -eq 0) 'Cleanup did not isolate the two expired disposable runs; no unrelated run may be selected during this test.'
    $result = & $maintenance -Apply | ConvertFrom-Json
    Assert-True ($result.deletedFiles -eq 4 -and $result.failures.Count -eq 0) 'Batch cleanup failed.'
    Assert-True (!(Test-Path -LiteralPath $expiredOne) -and !(Test-Path -LiteralPath $expiredTwo)) 'Eligible runs remained.'
    foreach ($protected in @($live,$active,$unique,$malformed,$recent,$pressureOld,$pressureYoung)) {
        Assert-True (Test-Path -LiteralPath (Join-Path $protected 'synthetic.txt')) 'Protected run was removed.'
    }
    $pressure = & $maintenance -MaxEvidenceMiB 1 | ConvertFrom-Json
    Assert-True ($pressure.eligibleRuns.Count -eq 1 -and $pressure.eligibleRuns[0] -eq [IO.Path]::GetFileName($pressureOld)) 'Pressure cleanup did not enforce the two-day minimum.'
    $pressureResult = & $maintenance -Apply -MaxEvidenceMiB 1 | ConvertFrom-Json
    Assert-True ($pressureResult.deletedFiles -eq 2 -and $pressureResult.failures.Count -eq 0 -and (Test-Path -LiteralPath (Join-Path $pressureYoung 'synthetic.txt'))) 'Pressure batch removed protected recent files.'
    $outsideRejected = $false
    try { & $maintenance -CloseRun $PSScriptRoot } catch { $outsideRejected = $true }
    Assert-True $outsideRejected 'An outside path was accepted.'
    $invalidRejected = $false
    try { & $maintenance -NewRun '../outside' } catch { $invalidRejected = $true }
    Assert-True $invalidRejected 'A traversal purpose was accepted.'

    # Only the reviewed base may be removed; its parent's receipt and manifest stay.
    $base = Join-Path $unique 'pytest-base'
    $null = New-Item -ItemType Directory -Path (Join-Path $base 'test_synthetic0') -Force
    Set-Content -LiteralPath (Join-Path $base 'test_synthetic0/data.txt') -Value 'synthetic'
    $fixtureName = [IO.Path]::GetFileName($unique) + '/pytest-base'
    $receipt = Join-Path $base 'receipt.txt'
    Set-Content -LiteralPath $receipt -Value 'unique'
    Assert-Rejected { & $maintenance -Apply -VerifiedFixture $fixtureName } 'dedicated synthetic pytest base'
    Remove-Item -LiteralPath $receipt
    Assert-Rejected { & $maintenance -Apply -VerifiedFixture @($fixtureName,'../outside') } 'exact run-name'
    Assert-Rejected { & $maintenance -Auto -VerifiedFixture $fixtureName } 'explicit -Apply'
    $plan = & $maintenance -VerifiedFixture @($fixtureName,$fixtureName.Replace('/','\')) | ConvertFrom-Json
    Assert-True ($plan.eligibleRuns.Count -eq 1 -and (Test-Path -LiteralPath $base)) 'Preview or failed validation mutated a retained fixture.'
    $clean = & $maintenance -Apply -VerifiedFixture $fixtureName | ConvertFrom-Json
    Assert-True ($clean.deletedFiles -eq 1 -and !(Test-Path -LiteralPath $base) -and (Test-Path -LiteralPath (Join-Path $unique 'run.json')) -and (Test-Path -LiteralPath (Join-Path $unique 'synthetic.txt'))) 'Retained parent changed.'

    $older = Fixture closed $true 4 999999
    $linked = Fixture closed $true 5 999999
    $limits = @{ MaxTotalMiB = 2; TargetMiB = 1 }
    # Check the exact boundary, then exceed it by writing three recent fixtures.
    $existingBytes = (Get-ChildItem -LiteralPath $temporaryRoot -Force -File -Recurse | Measure-Object Length -Sum).Sum
    $filler = Join-Path $active 'padding.bin'
    [IO.File]::WriteAllBytes($filler,[byte[]]::new(2MB - $existingBytes))
    Assert-True (!(& $maintenance @limits | ConvertFrom-Json).pressure) 'Exactly the ceiling triggered cleanup.'
    Remove-Item -LiteralPath $filler
    foreach ($run in @($older,$pressureYoung,$recent)) {
        [IO.File]::WriteAllBytes((Join-Path $run 'synthetic.txt'), [byte[]]::new(720KB))
    }
    $junction = Join-Path $linked 'linked-fixture'
    $null = New-Item -ItemType Junction -Path $junction -Target $unique
    try {
        $plan = & $maintenance @limits | ConvertFrom-Json
        Assert-True ($plan.pressure -and $plan.totalIsLowerBound -and $plan.eligibleRuns.Count -eq 2 -and $plan.eligibleRuns[0] -eq [IO.Path]::GetFileName($older) -and (Test-Path -LiteralPath $older)) 'Pressure preview selected the wrong runs.'
        Assert-Rejected { & $maintenance -NewRun too-large -ReserveMiB 2 @limits } 'requested reservation'
        $auto = & $maintenance -Auto @limits | ConvertFrom-Json
        Assert-True ($auto.deletedFiles -eq 4 -and $auto.readableMiB -le 1 -and !$auto.remainingToTargetBytes) 'Automatic cleanup missed the target.'
        Assert-True (!(Test-Path -LiteralPath $older) -and !(Test-Path -LiteralPath $pressureYoung) -and (Test-Path -LiteralPath $recent) -and (Test-Path -LiteralPath $linked)) 'Cleanup failed newest-first retention or link protection.'
    } finally {
        # Unlink only this test's own junction, never its target.
        [IO.Directory]::Delete($junction, $false)
    }
    [IO.File]::WriteAllBytes((Join-Path $linked 'synthetic.txt'), [byte[]]::new(600KB))
    $allocation = @(& $maintenance -NewRun reservation-test -Disposable -ReserveMiB 1 @limits)
    Assert-True ($allocation.Count -eq 1 -and !(Test-Path -LiteralPath $linked) -and (Test-Path -LiteralPath $recent)) 'Reservation failed or polluted allocator stdout.'
    $run = $allocation[0]
    $owned.Add($run)
    [IO.File]::WriteAllBytes((Join-Path $run 'synthetic.txt'), [byte[]]::new(1400KB))
    & $maintenance -CloseRun $run @limits
    Assert-True (!(Test-Path -LiteralPath $recent) -and (Test-Path -LiteralPath $run)) 'Close did not reclaim older runs or removed its live owner.'
    [IO.File]::WriteAllBytes((Join-Path $unique 'synthetic.txt'), [byte[]]::new(720KB))
    $blocked = & $maintenance @limits | ConvertFrom-Json
    Assert-True ($blocked.aboveCeiling -and $blocked.remainingToTargetBytes -gt 1MB -and !$blocked.eligibleRuns.Count) 'Protected capacity not reported.'
    Assert-Rejected { & $maintenance -NewRun capacity-test @limits } 'Insufficient temporary storage'
    foreach ($protected in @($live,$active,$unique,$malformed,$incomplete,$run)) {
        Assert-True (Test-Path -LiteralPath (Join-Path $protected 'synthetic.txt')) 'Pressure overrode a protected run.'
    }
    Write-Output 'PASS: allocation, preview, expiry, verified batches, overflow, reservations, close, newest retention and protected capacity.'
} finally {
    try {
        foreach ($run in $owned) {
            if (!$run.StartsWith($temporaryRoot + '\runs\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Test cleanup escaped its root.' }
            if (!(Test-Path -LiteralPath $run)) { continue }
            foreach ($name in @('synthetic.txt','run.json')) {
                $file = Join-Path $run $name
                if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force }
            }
            [IO.Directory]::Delete($run, $false)
        }
    } finally { & $allocator -CloseRun $sandbox }
}
