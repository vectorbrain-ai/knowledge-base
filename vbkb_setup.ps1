<#
.SYNOPSIS
Setup path of the scan machine, in one place: task scheduler (service, AI process, nightly
reconcile, waking in energy saving mode), restart after a crash, waiting for the memory,
start log, docs into the memory, check of the locations and reset of the config folder.
Shows vbkb ai-agent and vbkb ai-quota first (set before with those commands).

.DESCRIPTION
The program itself does not know the task scheduler: it is started and ends. Everything that
starts it from outside is here.

Without a switch the script shows the tasks it would set up and checks the locations; it changes
nothing. Before anything else, without a switch and with -Setup, it calls vbkb ai-agent and then vbkb ai-quota
(they only show, they never ask; set them before, or any time, with vbkb ai-agent and
vbkb ai-quota); if one fails, nothing is set up.

  -Setup                checks the locations, creates the log folder if it is missing, sets up
                        the tasks (vbkb-service, vbkb-ai, vbkb-reconcile; vbkb-wake only in
                        energy saving mode, see below) and puts the docs into the memory
                        (vbkb docs). On a
                        package update run it again: the tasks are replaced, the docs renewed
                        completely; a running service or AI process is not restarted
                        (docs/setup-vbkb.md, Updating). Tasks with the names up to 0.8.0
                        are taken out.
                        In energy saving mode (all seven days in times.rest_days) and with
                        times.wake_every_h above 0 it also sets up vbkb-wake: it wakes the
                        computer from sleep at the wake times (times.wake_window_start, every
                        times.wake_every_h hours until times.wake_window_end) and starts the
                        service like vbkb-service. Otherwise vbkb-wake is taken out. Only the
                        setup reads these values: after changing them, run -Setup again. With
                        vbkb-wake the setup reads the power options (powercfg, read only) and
                        says whether Windows may wake the computer; it changes none of them.
  -Setup -DryRun        like -Setup, but the tasks only as text; none is created or taken out.
  -Remove [-DryRun]     takes the tasks out (also vbkb-wake), and those with the names up to
                        0.8.0.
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
    # -WindowStyle Hidden does not work when Windows Terminal is the default terminal: the
    # console stays open (and ending it ends the program). conhost.exe --headless starts
    # powershell.exe without any window.
    $program = 'conhost.exe'
    $start = '--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + (Format-Quoted $PSCommandPath)
    $extra = ''
    if ($Config) {
        $extra = ' -Config ' + (Format-Quoted $Config)
    }
    $list = @(
        @{ Name = 'vbkb-service'; AtLogon = $true; Kind = 'Service' },
        @{ Name = 'vbkb-ai'; AtLogon = $true; Kind = 'Ai' },
        @{ Name = 'vbkb-reconcile'; AtLogon = $false; Kind = 'Reconcile' },
        @{ Name = 'vbkb-wake'; AtLogon = $false; Kind = 'Service'; Wake = $true }
    )
    foreach ($task in $list) {
        $task['Program'] = $program
        $task['Arguments'] = "$start -Run $($task.Kind)$extra"
        $task['Command'] = $Commands[$task.Kind]
    }
    return $list
}

function Get-WakePlan {
    # The wake plan of the energy saving mode, read from the config; only the setup reads it.
    # Wake times: wake_window_start + k * wake_every_h, as long as before the end of the window;
    # the window lasts (end - start) mod 24 hours, 24 hours if both are equal - the same rule
    # as the wake times of the program (next_wake). Every wake time gets its own daily trigger
    # (Windows arms the wake timer only for a trigger itself, not for its repetitions).
    $plan = @{ Wanted = $false; Lines = @() }
    $values = @{}
    foreach ($key in @('rest_days', 'wake_every_h', 'wake_window_start', 'wake_window_end')) {
        $r = Get-Value "times.$key"
        if ($r.Code -ne 0) {
            $plan.Lines = @("No wake task `"vbkb-wake`": config not readable (vbkb value " +
                "times.$key, exit code $($r.Code)): $($r.Error)")
            return $plan
        }
        $values[$key] = $r.Value
    }
    $again = 'After changing times.rest_days or times.wake_* run the setup again; only the ' +
        'setup reads them.'
    $days = $values['rest_days'] | ConvertFrom-Json
    $missing = @(0..6 | Where-Object { $days -notcontains $_ })
    if ($missing.Count -gt 0) {
        $plan.Lines = @(('No wake task "vbkb-wake": continuous operation (not all seven days ' +
            'in times.rest_days); a computer put to sleep by hand is not woken.'), $again)
        return $plan
    }
    $every = [int]$values['wake_every_h']
    if ($every -le 0) {
        $plan.Lines = @('No wake task "vbkb-wake": times.wake_every_h is 0 (never wake).', $again)
        return $plan
    }
    $start = [int]$values['wake_window_start']
    $length = ((([int]$values['wake_window_end'] - $start) % 24) + 24) % 24
    if ($length -eq 0) {
        $length = 24
    }
    $times = @()
    for ($hours = 0; $hours -lt $length; $hours += $every) {
        $times += '{0:D2}:00' -f (($start + $hours) % 24)
    }
    $plan.Wanted = $true
    $plan.Times = $times
    $plan.Lines = @(('Wake task "vbkb-wake": energy saving mode (all seven days in ' +
        'times.rest_days).'), $again)
    return $plan
}

function Get-SetupTask($Plan) {
    # The tasks the setup creates: vbkb-wake only with the wake plan.
    return @(Get-TaskList | Where-Object { -not $_.Wake -or $Plan.Wanted })
}

function Show-Task($Task, $Plan) {
    if ($Task.AtLogon) {
        $when = "at logon of $UserName, then every $TickMinutes minutes"
    } elseif ($Task.Wake) {
        $when = "daily at $($Plan.Times -join ', ') (one trigger per wake time)"
    } else {
        $when = "daily at $ReconcileAt"
    }
    Write-Output ('Task "' + $Task.Name + '"')
    Write-Output "  Trigger:  $when"
    Write-Output "  Starts:   $($Task.Program) $($Task.Arguments)"
    Write-Output "  Calls:    vbkb.cmd $($Task.Command) (in the folder $CodeDir)"
    if ($Task.Wake) {
        $rules = '  Rules:    runs in parallel to its earlier starts (MultipleInstances Parallel), so ' +
            'no wake trigger is dropped; no time limit; also on battery; wakes the computer ' +
            'from sleep (WakeToRun). A running service is left alone (its lock keeps a second ' +
            'one out), one that has crashed runs again.'
    } else {
        $rules = '  Rules:    while it runs, no second one starts; no time limit; also on battery'
    }
    Write-Output $rules
}

function Register-VbkbTask($Task, $Plan) {
    $action = New-ScheduledTaskAction -Execute $Task.Program -Argument $Task.Arguments `
        -WorkingDirectory $CodeDir
    if ($Task.AtLogon) {
        $triggers = @(
            (New-ScheduledTaskTrigger -AtLogOn -User $UserName),
            (New-ScheduledTaskTrigger -Once -At (Get-Date) `
                -RepetitionInterval (New-TimeSpan -Minutes $TickMinutes))
        )
    } elseif ($Task.Wake) {
        $triggers = @()
        foreach ($time in $Plan.Times) {
            $trigger = New-ScheduledTaskTrigger -Daily -At $time
            # Windows PowerShell 5.1 converts -At to UTC (...Z): local time, without zone.
            $trigger.StartBoundary = (Get-Date $time).ToString('yyyy-MM-ddTHH:mm:ss',
                [Globalization.CultureInfo]::InvariantCulture)
            $triggers += $trigger
        }
    } else {
        $triggers = New-ScheduledTaskTrigger -Daily -At $ReconcileAt
        $triggers.StartBoundary = (Get-Date $ReconcileAt).ToString('yyyy-MM-ddTHH:mm:ss',
            [Globalization.CultureInfo]::InvariantCulture)
    }
    $settingArgs = @{
        MultipleInstances          = 'IgnoreNew'
        ExecutionTimeLimit         = (New-TimeSpan -Seconds 0)
        AllowStartIfOnBatteries    = $true
        DontStopIfGoingOnBatteries = $true
        StartWhenAvailable         = $true
    }
    if ($Task.Wake) {
        # A service restarted by this task runs as long as the service; with IgnoreNew the later
        # wake triggers would be dropped meanwhile. A second service is kept out by its lock.
        $settingArgs['MultipleInstances'] = 'Parallel'
        # Only here: vbkb-service repeats every few minutes and would wake the computer each time.
        $settingArgs['WakeToRun'] = $true
    }
    $settings = New-ScheduledTaskSettingsSet @settingArgs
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

function Remove-WakeTask {
    # Without the wake plan a present vbkb-wake goes; a trial only names it.
    $name = 'vbkb-wake'
    if (-not (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)) {
        return
    }
    if ($DryRun) {
        Write-Output "would take out: $name"
        return
    }
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Output "Task taken out: $name"
}


# --- Check of the wake timers (read only) --------------------------------------------------------

function Invoke-PowerQuery([string[]]$Arguments) {
    # One reading call of powercfg; never with a switch that changes something. A failure is
    # only a hint, never an abort of the setup.
    $ErrorActionPreference = 'Continue'
    try {
        $lines = @(& powercfg @Arguments 2>$null)
        return @{ Code = $LASTEXITCODE; Lines = $lines }
    } catch {
        return @{ Code = -1; Lines = @() }
    }
}

function Test-WakeTimer {
    # Says whether Windows may wake the computer for vbkb-wake; changes nothing.
    Write-Output 'Check of the wake timers (read only, the power options stay as they are):'
    $where = 'Control Panel, Power Options, Change plan settings, Change advanced power ' +
        'settings, Sleep, Allow wake timers'
    $r = Invoke-PowerQuery @('/query', 'SCHEME_CURRENT', 'SUB_SLEEP', 'RTCWAKE')
    # Language of Windows aside: the current values for mains power and battery are the lines
    # that end in a hexadecimal number, in this order.
    $indexes = @($r.Lines | ForEach-Object {
            if ("$_" -match ':\s*0x([0-9A-Fa-f]+)\s*$') {
                $Matches[1]
            }
        })
    if ($r.Code -ne 0 -or $indexes.Count -eq 0) {
        Write-Output ("  Wake timers: setting not readable (powercfg /query, exit code $($r.Code)) - " +
            "check it yourself: $where.")
    } else {
        $sources = @('on mains power', 'on battery')
        for ($i = 0; $i -lt [math]::Min($indexes.Count, 2); $i++) {
            $value = [Convert]::ToInt32($indexes[$i], 16)
            $head = "  Wake timers $($sources[$i]): "
            if ($value -eq 0) {
                Write-Output ($head + 'off - Windows will not wake the computer for vbkb-wake. ' +
                    "Switch it on yourself: $where (Enable).")
            } elseif ($value -eq 1) {
                Write-Output ($head + 'on - Windows may wake the computer for vbkb-wake.')
            } elseif ($value -eq 2) {
                Write-Output ($head + 'important wake timers only - whether Windows counts ' +
                    "vbkb-wake as important is not certain; Enable is certain: $where.")
            } else {
                Write-Output ($head + "unknown value $value - check it yourself: $where.")
            }
        }
    }
    $r = Invoke-PowerQuery @('/a')
    if ($r.Code -ne 0 -or $r.Lines.Count -eq 0) {
        Write-Output "  Sleep states: not readable (powercfg /a, exit code $($r.Code))."
    } else {
        # The first block lists the states this computer has; the next one those it lacks.
        $available = @()
        $begun = $false
        foreach ($line in $r.Lines) {
            if (-not "$line".Trim()) {
                if ($begun) {
                    break
                }
                continue
            }
            $begun = $true
            $available += "$line"
        }
        if (@($available | Where-Object { $_ -match '\bS0\b' }).Count -gt 0) {
            Write-Output ('  Sleep states: this computer uses Modern Standby (S0) - waking by ' +
                'the task is not certain; the start page shows whether it worked.')
        } else {
            Write-Output '  Sleep states: no Modern Standby (S0) reported.'
        }
    }
    if ($DryRun) {
        Write-Output '  Wake timers of Windows: shown after a real setup (powercfg /waketimers).'
        return
    }
    $r = Invoke-PowerQuery @('/waketimers')
    if ($r.Code -ne 0) {
        Write-Output ("  Wake timers of Windows: not readable (powercfg /waketimers, exit code $($r.Code)) - " +
            'probably admin rights are missing.')
    } elseif (@($r.Lines | Where-Object { "$_" -match 'vbkb-wake' }).Count -gt 0) {
        Write-Output '  Wake timers of Windows: vbkb-wake is listed.'
    } else {
        Write-Output ('  Wake timers of Windows: vbkb-wake is not listed yet; Windows arms the ' +
            'next wake time itself - the start page shows whether waking worked.')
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
    # vbkb ai-quota --show (only with an AI connector) with the console (no output files): it only
    # shows, it never asks.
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
    $quotaArgs = @('ai-quota', '--show')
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
    # vbkb ai-agent --show before ai-quota, with the console (no output files): it only shows which
    # AI agent fills the dossiers, it never asks. It comes first, before ai.connector is read.
    $agentArgs = @('ai-agent', '--show')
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
    $wake = Get-WakePlan
    foreach ($task in (Get-SetupTask $wake)) {
        Show-Task $task $wake
    }
    foreach ($line in $wake.Lines) {
        Write-Output $line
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
    if (-not $wake.Wanted) {
        Remove-WakeTask
    }
    if ($DryRun) {
        Write-Output 'Trial: no task created.'
    } else {
        foreach ($task in (Get-SetupTask $wake)) {
            Register-VbkbTask $task $wake
        }
    }
    if ($wake.Wanted) {
        Test-WakeTimer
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
