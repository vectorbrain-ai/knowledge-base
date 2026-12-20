<#
.SYNOPSIS
Setup path of the scan machine, in one place: task scheduler (service, AI process, nightly
reconcile), restart after a crash, waiting for the memory, start log, docs into the memory,
check of the locations and reset of the config folder. Asks vbkb ai-agent and vbkb ai-quota first.

.DESCRIPTION
The program itself does not know the task scheduler: it is started and ends. Everything that
starts it from outside is here.

Without a switch the script shows the tasks it would set up and checks the locations; it changes
nothing. Before anything else, without a switch and with -Setup, it calls vbkb ai-agent and then vbkb ai-quota
(with -Setup they ask, otherwise they only show); if one fails, nothing is set up.

  -Setup                checks the locations, creates the log folder if it is missing, sets up
                        the three tasks and puts the docs into the memory (vbkb docs). On a
                        package update run it again: the tasks are replaced, the docs renewed
                        completely; a running service or AI process is not restarted
                        (docs/setup-vbkb.md, Updating). Tasks with the names up to 0.8.0
                        are taken out.
  -Setup -DryRun        like -Setup, but the tasks only as text; none is created or taken out.
  -Remove [-DryRun]     takes the three tasks out, and those with the names up to 0.8.0.
  -ReconcileAt HH:MM    time of the reconcile, default 04:30.
  -Config FILE          config at this location instead of in the config folder next to the
                        program; the tasks pass it on.
  -Reset Config -ConfigFolder PLACE [-MachineType scan]
                        brings back the delivered state of the config folder from
                        PLACE.delivered next to it; the previous one is renamed
                        (PLACE.YYYY-MM-DD, then -2, -3), never deleted.
  -Run Service|Ai|Reconcile
                        this is how the tasks start the program; not needed by hand.
  -WaitSeconds N        how long the start of Service and Ai waits for the memory,
                        default 600.

Call: powershell -NoProfile -ExecutionPolicy Bypass -File vbkb_setup.ps1 -Setup

Exit code: 0 fine; 1 message or abort (when starting: the exit code of the program);
2 wrong call.

The script contains only ASCII characters: Windows PowerShell reads a script without a byte
order mark as ANSI.
#>
[CmdletBinding()]
param(
    [switch]$Setup,
    [switch]$Remove,
    [switch]$DryRun,
    [ValidateSet('Config')][string]$Reset,
    [string]$ConfigFolder,
    [ValidateSet('scan', 'arbeitsplatz')][string]$MachineType,
    [ValidateSet('Service', 'Ai', 'Reconcile')][string]$Run,
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')][string]$ReconcileAt = '04:30',
    [string]$Config,
    [ValidateRange(0, 86400)][int]$WaitSeconds = 600
)

$ErrorActionPreference = 'Stop'

$CodeDir = $PSScriptRoot
$VbkbCmd = Join-Path $CodeDir 'vbkb.cmd'
$UserName = "$env:USERDOMAIN\$env:USERNAME"
$DefaultLogDir = Join-Path $env:USERPROFILE 'vbkb-logs'
$Commands = @{ Service = 'service'; Ai = 'ai-run'; Reconcile = 'reconcile' }
$StartLogs = @{
    Service   = '_service_start.log'
    Ai        = '_ai_start.log'
    Reconcile = '_reconcile.log'
}
$TickMinutes = 15

# Task names up to 0.8.0: -Setup and -Remove take tasks of these names out, so that after an
# update the old and the new tasks do not both run.
$OldTaskNames = @('Wissensdatenbank Dauerbetrieb', 'Wissensdatenbank KI', 'Wissensdatenbank Abgleich')

if ($Config -and -not (Split-Path -IsAbsolute $Config)) {
    $Config = Join-Path (Get-Location).Path $Config
}


# --- General -------------------------------------------------------------------------------------

function Exit-WithMessage([string]$Text, [int]$Code) {
    Write-Output $Text
    exit $Code
}

function Format-Quoted([string]$Text) {
    return '"' + $Text + '"'
}

function Invoke-Vbkb([string[]]$CommandArgs, [string]$OutFile, [string]$ErrFile) {
    # Starts vbkb.cmd; the output goes as bytes into files (UTF-8 from the program), not through
    # the encoding of the console. Without its own error file both go into the same one.
    $parts = @(Format-Quoted $VbkbCmd) + @($CommandArgs | ForEach-Object { Format-Quoted $_ })
    if ($Config) {
        $parts += @('--config', (Format-Quoted $Config))
    }
    $line = ($parts -join ' ') + ' >' + (Format-Quoted $OutFile)
    if ($ErrFile) {
        $line += ' 2>' + (Format-Quoted $ErrFile)
    } else {
        $line += ' 2>&1'
    }
    $process = Start-Process -FilePath $env:ComSpec -ArgumentList ('/d /s /c "' + $line + '"') `
        -NoNewWindow -Wait -PassThru
    return $process.ExitCode
}

function Read-TextFile([string]$Path) {
    return @(Get-Content -LiteralPath $Path -Encoding UTF8)
}

function Get-Value([string]$Key) {
    # One value of the config via vbkb value: code, value (text) and the last line of the message.
    $outFile = New-TemporaryFile
    $errFile = New-TemporaryFile
    $code = Invoke-Vbkb @('value', $Key) $outFile.FullName $errFile.FullName
    $text = Read-TextFile $outFile.FullName
    $messageLines = @(Read-TextFile $errFile.FullName | Where-Object { $_.Trim() })
    Remove-Item -LiteralPath $outFile.FullName, $errFile.FullName
    $last = ''
    if ($messageLines.Count -gt 0) {
        $last = $messageLines[$messageLines.Count - 1].Trim()
    }
    return @{ Code = $code; Value = ($text -join "`n").Trim(); Error = $last }
}

function Write-LogLine([string]$File, [string]$Text) {
    $time = Get-Date -Format 'yyyy-MM-dd HH:mm:ss,fff'
    Add-Content -LiteralPath $File -Value "$time INFO setup: $Text" -Encoding UTF8
}


# --- Check of the locations ----------------------------------------------------------------------

function Get-NormalPath([string]$Path) {
    return ($Path -replace '/', '\').TrimEnd('\').ToLowerInvariant()
}

function Test-IsUnder([string]$Path, [string]$Root) {
    $p = Get-NormalPath $Path
    $r = Get-NormalPath $Root
    if (-not $r) {
        return $false
    }
    return ($p -eq $r) -or $p.StartsWith($r + '\')
}

function Test-IsNetworkPath([string]$Path) {
    $p = $Path -replace '/', '\'
    if ($p.StartsWith('\\')) {
        return $true
    }
    if ($p -match '^([A-Za-z]):') {
        $drive = Get-PSDrive -Name $Matches[1] -PSProvider FileSystem -ErrorAction SilentlyContinue
        if ($drive -and $drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) {
            return $true
        }
    }
    return $false
}

function Test-Locations {
    # Memory and log folder never under a root of the file store (otherwise the scan machine
    # reads itself in); work and log folder on this machine, not on the network (locks,
    # ledger). A value that is not set reports nothing.
    $values = @{}
    foreach ($key in @('memory', 'log_folder', 'work_dir', 'volumes')) {
        $r = Get-Value "machine.$key"
        if ($r.Code -ne 0) {
            return @{
                Readable = $false
                Messages = @("Config not readable (vbkb value machine.$key, exit code $($r.Code)): $($r.Error)")
            }
        }
        $values[$key] = $r.Value
    }
    $messages = @()
    $volumes = @()
    if ($values['volumes']) {
        foreach ($entry in ($values['volumes'] | ConvertFrom-Json)) {
            $volumes += @{ Type = [string]$entry.type; Path = [string]$entry.path }
        }
    }
    foreach ($key in @('memory', 'log_folder')) {
        $location = $values[$key]
        if (-not $location) {
            continue
        }
        foreach ($volume in $volumes) {
            if (Test-IsUnder $location $volume.Path) {
                $messages += "machine.$key lies under the volume $($volume.Type) " +
                    "($($volume.Path)): $location - memory and log folder belong next to the " +
                    'file store, never below it, otherwise the scan machine reads itself in.'
            }
        }
    }
    foreach ($key in @('work_dir', 'log_folder')) {
        $location = $values[$key]
        if ($location -and (Test-IsNetworkPath $location)) {
            $messages += "machine.$key lies on the network: $location - work and log folder " +
                'belong on this machine (locks and ledger).'
        }
    }
    return @{ Readable = $true; Messages = $messages }
}


# --- Tasks ---------------------------------------------------------------------------------------

function Get-TaskList {
    $start = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + (Format-Quoted $PSCommandPath)
    $extra = ''
    if ($Config) {
        $extra = ' -Config ' + (Format-Quoted $Config)
    }
    $list = @(
        @{ Name = 'vbkb-service'; AtLogon = $true; Kind = 'Service' },
        @{ Name = 'vbkb-ai'; AtLogon = $true; Kind = 'Ai' },
        @{ Name = 'vbkb-reconcile'; AtLogon = $false; Kind = 'Reconcile' }
    )
    foreach ($task in $list) {
        $task['Arguments'] = "$start -Run $($task.Kind)$extra"
        $task['Command'] = $Commands[$task.Kind]
    }
    return $list
}

function Show-Task($Task) {
    if ($Task.AtLogon) {
        $when = "at logon of $UserName, then every $TickMinutes minutes"
    } else {
        $when = "daily at $ReconcileAt"
    }
    Write-Output ('Task "' + $Task.Name + '"')
    Write-Output "  Trigger:  $when"
    Write-Output "  Starts:   powershell.exe $($Task.Arguments)"
    Write-Output "  Calls:    vbkb.cmd $($Task.Command) (in the folder $CodeDir)"
    Write-Output '  Rules:    while it runs, no second one starts; no time limit; also on battery'
}

function Register-VbkbTask($Task) {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $Task.Arguments `
        -WorkingDirectory $CodeDir
    if ($Task.AtLogon) {
        $triggers = @(
            (New-ScheduledTaskTrigger -AtLogOn -User $UserName),
            (New-ScheduledTaskTrigger -Once -At (Get-Date) `
                -RepetitionInterval (New-TimeSpan -Minutes $TickMinutes))
        )
    } else {
        $triggers = New-ScheduledTaskTrigger -Daily -At $ReconcileAt
    }
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -StartWhenAvailable
    $principal = New-ScheduledTaskPrincipal -UserId $UserName -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Task.Name -Action $action -Trigger $triggers `
        -Settings $settings -Principal $principal -Force | Out-Null
    Write-Output "Task created: $($Task.Name)"
}

function Remove-OldTask {
    # Takes out the tasks with the names up to 0.8.0, if present; a trial only names them. A
    # running service or AI process of an old task does not end through this.
    $found = $false
    foreach ($name in $OldTaskNames) {
        if (-not (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)) {
            continue
        }
        $found = $true
        if ($DryRun) {
            Write-Output "would take out (name up to 0.8.0): $name"
            continue
        }
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
        Write-Output "Old task taken out: $name"
    }
    # -Remove says this at its end anyway.
    if ($found -and -not $DryRun -and -not $Remove) {
        Write-Output ('A running service or AI process of an old task does not end through ' +
            'this; stop it in the Task Manager.')
    }
}


# --- Actions -------------------------------------------------------------------------------------

function New-LogFolder {
    # The only place that creates the log folder: once in the setup path, never at a start
    # (no self-healing). A present folder stays untouched; an empty value creates nothing;
    # a trial only reports what would be created.
    $r = Get-Value 'machine.log_folder'
    if ($r.Code -ne 0 -or -not $r.Value) {
        return
    }
    if (Test-Path -LiteralPath $r.Value -PathType Container) {
        return
    }
    if ($DryRun) {
        Write-Output "Log folder would be created: $($r.Value)"
        return
    }
    try {
        New-Item -ItemType Directory -Path $r.Value -ErrorAction Stop | Out-Null
    } catch {
        Exit-WithMessage "Log folder $($r.Value) cannot be created: $($_.Exception.Message)" 1
    }
    Write-Output "Log folder created: $($r.Value)"
}

function Invoke-AiQuota {
    # vbkb ai-quota (only with an AI connector) with the console (no output files): it may ask.
    # Only -Setup without -DryRun lets it ask; otherwise it only shows (--show).
    # Without an AI connector (ai.connector empty) there is no ai-quota: the AI is off, nothing is
    # used up. A connector that cannot be read stops the setup. The command comes from the quota
    # calculator (ai.quota); without one it does not exist, the call fails and the setup stops.
    $connector = Get-Value 'ai.connector'
    if ($connector.Code -ne 0) {
        Exit-WithMessage ('Nothing set up: config not readable (vbkb value ai.connector, exit ' +
            "code $($connector.Code)): $($connector.Error) First vbkb check, then run the setup " +
            'again.') 1
    }
    if (-not $connector.Value) {
        return
    }
    $quotaArgs = @('ai-quota')
    if (-not ($Setup -and -not $DryRun)) {
        $quotaArgs += '--show'
    }
    if ($Config) {
        $quotaArgs += @('--config', (Format-Quoted $Config))
    }
    $process = Start-Process -FilePath $VbkbCmd -ArgumentList $quotaArgs -NoNewWindow -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        Exit-WithMessage ("Nothing set up: vbkb ai-quota ended with exit code $($process.ExitCode). " +
            'First vbkb check, then finish vbkb ai-quota and run the setup again.') 1
    }
}

function Invoke-AiAgent {
    # vbkb ai-agent before ai-quota, with the console (no output files): it may ask which AI agent
    # fills the dossiers. Only -Setup without -DryRun lets it ask; otherwise it only shows (--show).
    # It writes ai.connector (and ai.quota), so it runs before the connector is read.
    $agentArgs = @('ai-agent')
    if (-not ($Setup -and -not $DryRun)) {
        $agentArgs += '--show'
    }
    if ($Config) {
        $agentArgs += @('--config', (Format-Quoted $Config))
    }
    $process = Start-Process -FilePath $VbkbCmd -ArgumentList $agentArgs -NoNewWindow -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        Exit-WithMessage ("Nothing set up: vbkb ai-agent ended with exit code $($process.ExitCode). " +
            'First vbkb check, then finish vbkb ai-agent and run the setup again.') 1
    }
}

function Invoke-Setup {
    Invoke-AiAgent
    Invoke-AiQuota
    foreach ($task in (Get-TaskList)) {
        Show-Task $task
    }
    $check = Test-Locations
    foreach ($message in $check.Messages) {
        Write-Output $message
    }
    if ($check.Messages.Count -gt 0) {
        if ($Setup) {
            Exit-WithMessage 'Nothing set up. Correct the config first, then vbkb check.' 1
        }
        Exit-WithMessage 'Without -Setup: nothing changed.' 1
    }
    Write-Output 'Locations fine.'
    if (-not $Setup) {
        Exit-WithMessage ('Without -Setup: nothing changed. Set up with -Setup, ' +
            'as a trial with -Setup -DryRun.') 0
    }
    New-LogFolder
    Remove-OldTask
    if ($DryRun) {
        Write-Output 'Trial: no task created.'
    } else {
        foreach ($task in (Get-TaskList)) {
            Register-VbkbTask $task
        }
    }
    $outFile = New-TemporaryFile
    $code = Invoke-Vbkb @('docs') $outFile.FullName ''
    Read-TextFile $outFile.FullName | Write-Output
    Remove-Item -LiteralPath $outFile.FullName
    if ($code -ne 0) {
        Exit-WithMessage "Docs not stored (vbkb docs, exit code $code)." 1
    }
    Exit-WithMessage 'Done. Then vbkb check.' 0
}

function Invoke-Remove {
    foreach ($task in (Get-TaskList)) {
        if ($DryRun) {
            Write-Output "would take out: $($task.Name)"
            continue
        }
        if (Get-ScheduledTask -TaskName $task.Name -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $task.Name -Confirm:$false
            Write-Output "Task taken out: $($task.Name)"
        } else {
            Write-Output "not set up: $($task.Name)"
        }
    }
    Remove-OldTask
    if ($DryRun) {
        Exit-WithMessage 'Trial: nothing taken out.' 0
    }
    Exit-WithMessage ('A running service or AI process does not end through this; ' +
        'stop it in the Task Manager. Set up again with -Setup.') 0
}

function Wait-ForMemory([string]$File) {
    # Before the start, wait up to WaitSeconds for the memory (not for the volumes of the
    # store); if it does not come, the program starts anyway.
    $r = Get-Value 'machine.memory'
    if ($r.Code -ne 0 -or -not $r.Value) {
        Write-LogLine $File 'memory not set or config not readable - no waiting'
        return
    }
    $target = $r.Value
    if (Test-Path -LiteralPath $target -PathType Container) {
        return
    }
    Write-LogLine $File "waiting for the memory $target (at most $WaitSeconds s)"
    $began = Get-Date
    while (-not (Test-Path -LiteralPath $target -PathType Container)) {
        $elapsed = ((Get-Date) - $began).TotalSeconds
        if ($elapsed -ge $WaitSeconds) {
            Write-LogLine $File "memory $target not reachable after $WaitSeconds s, starting anyway"
            return
        }
        Start-Sleep -Seconds 1
    }
    Write-LogLine $File "memory $target reachable"
}

function Start-Program {
    # What happens before the program, and what it says before it has its own log, goes into
    # the start log in the log folder (without a readable config: in the default folder).
    $command = $Commands[$Run]
    # A missing log folder is never created here (no self-healing): the start log goes to
    # the default folder and the start check of the program reports the missing folder.
    $r = Get-Value 'machine.log_folder'
    $notes = @()
    $logDir = $DefaultLogDir
    if ($r.Code -ne 0 -or -not $r.Value) {
        $notes += "Log folder not readable (vbkb value machine.log_folder, exit code $($r.Code)): " +
            "$($r.Error) - $logDir applies"
    } elseif (-not (Test-Path -LiteralPath $r.Value -PathType Container)) {
        $notes += "Log folder missing: $($r.Value) - not created here, $logDir applies"
    } else {
        $logDir = $r.Value
    }
    if ($logDir -eq $DefaultLogDir) {
        New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    }
    $file = Join-Path $logDir $StartLogs[$Run]
    Write-LogLine $file "Start by the task: vbkb.cmd $command"
    foreach ($note in $notes) {
        Write-LogLine $file $note
    }
    if ($Run -ne 'Reconcile') {
        Wait-ForMemory $file
    }
    $env:VBKB_LOG_FILE = $file
    $outFile = New-TemporaryFile
    $code = Invoke-Vbkb @($command) $outFile.FullName ''
    foreach ($line in (Read-TextFile $outFile.FullName)) {
        Write-LogLine $file $line
    }
    Remove-Item -LiteralPath $outFile.FullName
    Write-LogLine $file "vbkb.cmd $command ended with $code"
    exit $code
}

function Invoke-Reset {
    if (-not $ConfigFolder) {
        Exit-WithMessage ('Wrong call: -Reset Config needs -ConfigFolder PLACE ' +
            '(the message "The config is missing" names it).') 2
    }
    $configDir = ($ConfigFolder -replace '/', '\').TrimEnd('\')
    $workDir = Split-Path -Parent $configDir
    if (-not $workDir -or -not (Test-Path -LiteralPath $workDir -PathType Container)) {
        Exit-WithMessage ("Reset aborted: the work directory $workDir is missing. Connect the drive " +
            'or correct the location; nothing changed.') 1
    }
    $setupFile = Join-Path $configDir 'workplace\setup.json'
    $old = $null
    if (Test-Path -LiteralPath $setupFile -PathType Leaf) {
        try {
            $old = Get-Content -LiteralPath $setupFile -Raw -Encoding UTF8 | ConvertFrom-Json
        } catch {
            $old = $null
        }
    }
    $kind = ''
    if ($old -and $old.computer_kind) {
        $kind = [string]$old.computer_kind
    } elseif ($MachineType) {
        $kind = $MachineType
    }
    if (-not $kind) {
        Exit-WithMessage ("Reset aborted: machine type unknown: neither in $setupFile nor as " +
            '-MachineType. Repeat with -MachineType scan; nothing changed.') 1
    }
    if ($kind -ne 'scan') {
        Exit-WithMessage ("Reset aborted: machine type $kind - this script resets only the scan " +
            'machine; nothing changed.') 1
    }
    # The delivered state lies locally next to the config folder, never in the memory.
    $delivered = "$configDir.delivered"
    if (-not (Test-Path -LiteralPath $delivered -PathType Container)) {
        Exit-WithMessage "Reset aborted: the delivered state is missing: $delivered. Nothing changed." 1
    }
    if (-not (Test-Path -LiteralPath (Join-Path $delivered 'pipeline') -PathType Container)) {
        Exit-WithMessage ("Reset aborted: in the delivered state $delivered, pipeline\ is missing; " +
            'without it the knowledge base would stand still. Nothing changed.') 1
    }
    $backup = ''
    if (Test-Path -LiteralPath $configDir) {
        $stem = (Split-Path -Leaf $configDir) + '.' + (Get-Date -Format 'yyyy-MM-dd')
        $name = $stem
        $counter = 1
        while (Test-Path -LiteralPath (Join-Path $workDir $name)) {
            $counter += 1
            $name = "$stem-$counter"
        }
        try {
            Rename-Item -LiteralPath $configDir -NewName $name
        } catch {
            Exit-WithMessage ("Reset aborted: $configDir cannot be renamed " +
                "($($_.Exception.Message)) - is a file in it open? Close it and repeat; " +
                'nothing changed.') 1
        }
        $backup = Join-Path $workDir $name
    }
    try {
        Copy-Item -LiteralPath $delivered -Destination $configDir -Recurse
    } catch {
        $text = 'Reset aborted: installing the delivered state failed ' +
            "($($_.Exception.Message)); $configDir may be incomplete."
        if ($backup) {
            $text += " The previous version is in $backup."
        }
        Exit-WithMessage $text 1
    }
    $text = "The config folder $configDir is reset to the delivered state (scan)."
    if ($backup) {
        $text += " The previous version is in $backup."
    }
    $names = @(Get-TaskList | Where-Object { $_.AtLogon } | ForEach-Object { Format-Quoted $_.Name })
    $text += ' Then vbkb check; then run the setup again, it can take over the values from ' +
        "the previous version. End the tasks $($names -join ' and '); the Task Scheduler " +
        "starts them again within $TickMinutes minutes."
    Exit-WithMessage $text 0
}


# --- Choice of the action ------------------------------------------------------------------------

$count = 0
foreach ($chosen in @([bool]$Setup, [bool]$Remove, [bool]$Reset, [bool]$Run)) {
    if ($chosen) {
        $count += 1
    }
}
if ($count -gt 1) {
    Exit-WithMessage 'Wrong call: only one action at a time (-Setup, -Remove, -Reset, -Run).' 2
}
if ($DryRun -and -not ($Setup -or $Remove)) {
    Exit-WithMessage 'Wrong call: -DryRun goes only with -Setup or -Remove.' 2
}

if ($Run) {
    Start-Program
} elseif ($Reset) {
    Invoke-Reset
} elseif ($Remove) {
    Invoke-Remove
} else {
    Invoke-Setup
}
