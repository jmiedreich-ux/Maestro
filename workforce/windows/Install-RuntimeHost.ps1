#Requires -RunAsAdministrator
# First installation or recovery of a disabled, incomplete switch. The elevated process never executes staged programs.
param(
    [Parameter(Mandatory)][ValidatePattern('^MaestroRuntime-[a-f0-9]{12}$')][string]$Service,
    [Parameter(Mandatory)][string]$Stage
)
$ErrorActionPreference='Stop'
$name=$Service.Replace('MaestroRuntime-','MaestroExec-')
$root=Join-Path $env:ProgramFiles $name
$stagePath=(Resolve-Path -LiteralPath $Stage).ProviderPath
$folder=Get-Item -LiteralPath $stagePath
if ($folder.Parent.FullName -ne (Join-Path $env:LOCALAPPDATA 'Maestro') -or
    $folder.Name -notmatch '^RuntimeStage-[a-z0-9_-]+$' -or
    ($folder.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Use the private Runtime staging area.'}
if ((Get-Service -Name $Service).Status -ne 'Running') {throw 'Connect the Runtime first.'}
$recover=Test-Path -LiteralPath $root
if ($recover) {
    $old=Get-CimInstance Win32_Service -Filter "Name='$name'"
    $full=(Resolve-Path -LiteralPath $root).ProviderPath
    if ($full -ne $root -or (Split-Path -Parent $full) -ne $env:ProgramFiles -or
        ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $old.State -ne 'Stopped' -or $old.StartMode -ne 'Disabled' -or
        $old.StartName -ne "NT SERVICE\$name" -or (Test-Path -LiteralPath "$root\enabled") -or
        (Get-Content -LiteralPath "$root\result.txt" -First 1) -notlike 'Failed while switching*') {
        throw 'An existing session host is in use or cannot be verified.'
    }
}
$proof=Get-Content -LiteralPath "$stagePath\proof.json" -Raw | ConvertFrom-Json
$sc="$env:SystemRoot\System32\sc.exe"
$access="$env:SystemRoot\System32\icacls.exe"
$admin='*S-1-5-32-544:(OI)(CI)F'
$system='*S-1-5-18:(OI)(CI)F'
$owner='*'+[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$identity="NT SERVICE\$name"
function Set-PrivateAccess([string]$Path,[string[]]$Rights) {
    & $access $Path '/inheritance:r' '/grant:r' $system $admin @Rights | Out-Null
    if ($LASTEXITCODE) {throw "Cannot secure $Path"}
}
function Write-InstallStatus([string]$Status) {
    [IO.File]::WriteAllText("$root\result.txt",$Status)
}
function Stop-PairedRuntime {
    # Windows can report a stop error while the service is still shutting down.
    # Wait for the actual state before changing the link or starting it again.
    $runtime = Get-Service -Name $Service
    for ($attempt=0; $attempt -lt 12; $attempt++) {
        $runtime.Refresh()
        if ($runtime.Status -in 'StopPending','Stopped') { break }
        if ($runtime.Status -eq 'Running' -and $runtime.CanStop) {
            & $sc stop $Service | Out-Null
            if ($LASTEXITCODE -eq 0) {break}
            if ($LASTEXITCODE -notin 1061,1062) {throw "Runtime stop failed ($LASTEXITCODE)."}
        }
        Start-Sleep -Milliseconds 750
    }
    $runtime.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(60))
}
function Wait-ForServiceFile([string]$Leaf,[int]$Seconds) {
    for ($i=0;$i -lt $Seconds;$i++) {
        if (Test-Path -LiteralPath "$root\state\failed.txt") {
            $why=Get-Content -LiteralPath "$root\state\failed.txt" -TotalCount 1
            if ($why -match '^\w+ in [\w.]+ line \d+$') {throw $why}
            throw 'Worker startup failed.'
        }
        if (Test-Path -LiteralPath "$root\state\$Leaf") {return}
        Start-Sleep -Seconds 1
    }
    throw "Timed out waiting for $Leaf"
}
$created=$false
$switched=$false
$phase='starting'
try {
    if ($recover) {
        $saved=$name+'-pre-recovery-'+[guid]::NewGuid().ToString('N')
        Rename-Item -LiteralPath $root -NewName $saved
    }
    New-Item -ItemType Directory -Path $root | Out-Null
    Set-PrivateAccess $root @($owner+':(RX)')
    New-Item -ItemType File -Path "$root\result.txt" | Out-Null
    & $access "$root\result.txt" '/grant:r' ($owner+':R') | Out-Null
    Write-InstallStatus 'Installing session service'
    $phase='creating non-admin virtual service'
    $image='"'+$root+'\python\python.exe" -I -B "'+$root+'\runtime_service.py"'
    if ($PSVersionTable.PSVersion.Major -lt 7) {$image=$image.Replace('"','\"')}
    if ($recover) {
        if ($old.PathName -ne $image.Replace('\"','"')) {throw 'Unexpected service binary.'}
        & $sc config $name 'start=' 'demand' | Out-Null
    } else {
        & $sc create $name 'binPath=' $image 'start=' 'demand' 'obj=' $identity 'DisplayName=' "Maestro Runtime Sessions $($Service.Substring(15))" | Out-Null
    }
    if ($LASTEXITCODE) {throw 'Could not create the session service.'}
    $created=$true
    $installed=Get-CimInstance Win32_Service -Filter "Name='$name'"
    if ($installed.StartName -ne $identity -or $installed.PathName -ne $image.Replace('\"','"')) {throw 'Unexpected service account or binary.'}
    $phase='securing session folders'
    Set-PrivateAccess $root @(($owner+':(RX)'),($identity+':(OI)(CI)RX'),("NT SERVICE\$Service"+':(RX)'))
    foreach ($dir in 'state','link','interactive') {New-Item -ItemType Directory -Path "$root\$dir" | Out-Null}
    Set-PrivateAccess "$root\state" @($identity+':(OI)(CI)M')
    Set-PrivateAccess "$root\link" @(($identity+':(OI)(CI)M'),("NT SERVICE\$Service"+':(OI)(CI)M'))
    Set-PrivateAccess "$root\interactive" @(($owner+':(OI)(CI)M'),($identity+':(OI)(CI)RX'))
    $phase='copying the session snapshot'
    foreach ($dir in 'app','python','bin','state') {
        & "$env:SystemRoot\System32\robocopy.exe" "$stagePath\$dir" "$root\$dir" /E /COPY:DAT /DCOPY:DAT /R:1 /W:1 /XJ /NFL /NDL /NJH /NJS | Out-Null
        if ($LASTEXITCODE -ge 8) {throw "Failed to copy $dir"}
    }
    Copy-Item -LiteralPath "$stagePath\runtime_service.py" -Destination $root
    $phase='verifying sessions and worktrees'
    Write-InstallStatus $phase
    Start-Service -Name $name
    Wait-ForServiceFile 'checked.json' 100
    $checked=Get-Content -LiteralPath "$root\state\checked.json" -Raw | ConvertFrom-Json
    if ($checked.sessions -ne $proof.sessions -or $checked.messages -ne $proof.messages -or $checked.version -ne $proof.version) {throw 'Session count or version mismatch.'}
    $phase='switching the paired service'
    Write-InstallStatus $phase
    $switched=$true
    Stop-PairedRuntime
    New-Item -ItemType File -Path "$root\enabled" | Out-Null
    & $access "$root\enabled" '/grant:r' ($owner+':R') ("NT SERVICE\$Service"+':R') | Out-Null
    if ($LASTEXITCODE) {throw 'Failed to register background mode.'}
    Start-Service -Name $Service
    Wait-ForServiceFile 'connected.json' 115
    & $sc config $name 'start=' 'auto' | Out-Null
    if ($LASTEXITCODE) {throw 'Failed to enable automatic startup.'}
    & $sc failure $name 'reset=' '86400' 'actions=' 'restart/10000/restart/30000/restart/60000' | Out-Null
    Write-InstallStatus "Verified $($checked.version), $($checked.sessions) sessions, $($checked.messages) messages. Background mode enabled."
} catch {
    $reason=$_.Exception.Message
    if ($created) {
        Stop-Service -Name $name -ErrorAction SilentlyContinue
        & $sc config $name 'start=' 'disabled' | Out-Null
    }
    if ($switched) {
        if (Test-Path -LiteralPath "$root\enabled") {
            Stop-PairedRuntime
            Rename-Item -LiteralPath "$root\enabled" -NewName 'inactive'
        }
        $paired = Get-Service -Name $Service
        if ($paired.Status -eq 'StopPending') {
            $paired.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(60))
        }
        if ($paired.Status -eq 'Stopped') { Start-Service -Name $Service }
    }
    Write-InstallStatus "Failed while $phase. $reason"
    throw
}
