<#
.SYNOPSIS
Setup path of the scan machine, in one place: task scheduler (service, AI process, nightly
reconcile, waking in energy saving mode), restart after a crash, waiting for the memory,
start log, docs into the memory, check of the locations, reset of the config folder and update.
Shows vbkb ai-agent and vbkb ai-quota first (set before with those commands).

.DESCRIPTION
The program itself does not know the task scheduler: it is started and ends. Everything that
starts it from outside is here.

Without a switch the script shows the tasks it would set up and checks the locations; it changes
nothing. Before anything else, without a switch and with -Setup, it calls vbkb ai-agent and then vbkb ai-quota
(they only show, they never ask; set them before, or any time, with vbkb ai-agent and
vbkb ai-quota); if one fails, nothing is set up.

  -Setup                checks the locations, creates the log folder if it is missing, sets up
                        the tasks (vbkb-service, vbkb-ai, vbkb-reconcile, vbkb-structure,
                        vbkb-permissions; vbkb-wake only in energy saving mode, see below) and
                        puts the docs into the memory (vbkb docs). On a
                        package update run it again: the tasks are replaced, the docs renewed
                        completely; a running service or AI process is not restarted
                        (docs/setup-vbkb.md, Updating). Tasks with the names up to 0.8.0
                        are taken out.
                        vbkb-permissions (05:30) and vbkb-structure (05:45) start every day; the
                        check itself ends at once when it is switched off or not due
                        (check_enabled and check_every_days in the sections permissions and
                        structure), so a change of these settings needs no new setup. The
                        setup, also that of -Update, always switches these two tasks on.
                        Present tasks with another config are not replaced: the setup stops and
                        names both configs.
                        In energy saving mode (all seven days in times.rest_days) it also sets
                        up vbkb-wake: it wakes the computer from sleep at the wake times and
                        starts the service like vbkb-service. The wake times come from vbkb
                        wake-times, which shows them for each day of the week; without any,
                        vbkb-wake is taken out. If they cannot be read, a present vbkb-wake
                        stays as it is. The task keeps the times of the last setup: after
                        changing the settings behind them, run -Setup again. With
                        vbkb-wake the setup reads the power options (powercfg, read only) and
                        says whether Windows may wake the computer; it changes none of them.
  -Setup -DryRun        like -Setup, but the tasks only as text; none is created or taken out.
  -Remove [-DryRun]     ends the programs of the tasks (Ctrl+C, no process is killed) and takes
                        the tasks out (also vbkb-wake), and those with the names up to 0.8.0.
                        Only of one area (see -Area) and only tasks of this code folder; the
                        other areas are named and stay.
  -Area NAME            a further area from this code folder, with its own config, memory and
                        work folder: tasks of its own (vbkb-service-NAME ...). Goes with -Setup,
                        -Remove and -Run; without it the area without a name is meant. Letters
                        A-Z, digits, _ and -; upper and lower case are the same. There is one
                        vbkb-permissions for all areas; it goes with the last one. -Update
                        always takes every area.
  -ReconcileAt HH:MM    time of the reconcile, default 04:30.
  -Config FILE          config at this location instead of in the config folder next to the
                        program; the tasks pass it on. With several areas not with -Update.
  -Reset Config -ConfigFolder PLACE [-MachineType scan]
                        brings back the delivered state of the config folder from
                        PLACE.delivered next to it; the previous one is renamed
                        (PLACE.YYYY-MM-DD, then -2, -3), never deleted.
  -Update [-Commit SHA] [-Extra NAME ...] [-DryRun]
                        brings the code folder (a git clone) to the newest release tag, or to
                        exactly this commit: stops the tasks of this installation, waits until
                        nothing of it runs any more, git checkout, uv sync --frozen, -Setup with
                        the new script, starts the tasks. Changes in the clone or an unknown
                        target: nothing is changed. Already on this commit: only -Setup between
                        stop and start (with -Extra also uv sync), for changed add-ons. If a step fails, the old state comes back.
                        With several areas -Setup runs once for each; if one fails, all go back.
                        Without -Extra the extras that are installed now stay; config and time
                        of the reconcile are taken from the present tasks. Tasks that were off
                        stay off. What the tasks started gets a Ctrl+C, no process is killed.
                        Ctrl+C on the update itself brings the old state back; if it is killed,
                        the tasks stay off until -Setup switches them on.
                        -DryRun only fetches from the remote and
                        shows target, extras and steps.
  -Run Service|Ai|Reconcile|Structure|Permissions
                        this is how the tasks start the program; not needed by hand.
                        Permissions looks up the configs of all areas in their tasks.
  -EndConsole ID [-ConsoleBegan TICKS]
                        internal, used by -Update: Ctrl+C to the console of this process, if it
                        began at this time.
  -WaitSeconds N        how long the start of Service and Ai waits for the memory, and -Update
                        and -Remove for the end of vbkb; default 600.

Call: powershell -NoProfile -ExecutionPolicy Bypass -File vbkb_setup.ps1 -Setup

Exit code: 0 fine; 1 message or abort (when starting: the exit code of the program);
2 wrong call.

The script contains only ASCII characters: Windows PowerShell reads a script without a byte
order mark as ANSI.
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [switch]$Setup,
    [switch]$Remove,
    [switch]$Update,
    [string]$Commit,
    [string[]]$Extra,
    [switch]$DryRun,
    [ValidateSet('Config')][string]$Reset,
    [string]$ConfigFolder,
    [ValidateSet('scan', 'arbeitsplatz')][string]$MachineType,
    [string]$Run,
    [ValidateRange(1, 2147483647)][int]$EndConsole,
    [long]$ConsoleBegan,
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')][string]$ReconcileAt = '04:30',
    [string]$Config,
    # Without Options the pattern would ignore the case and let a few letters beyond ASCII through.
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,60}$', Options = 'None')][string]$Area,
    [ValidateRange(0, 86400)][int]$WaitSeconds = 600,
    # The further names after -Extra: powershell -File hands them over one by one.
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)

$ErrorActionPreference = 'Stop'

$CodeDir = $PSScriptRoot
$VbkbCmd = Join-Path $CodeDir 'vbkb.cmd'
$UserName = "$env:USERDOMAIN\$env:USERNAME"
$DefaultLogDir = Join-Path $env:USERPROFILE 'vbkb-logs'
# Every kind of task, once; all other places read from here.
# Run:     what -Run is called with; Command: what it starts; Log: its start log.
# Steady:  starts at logon and again every few minutes, and waits for the memory.
# At:      starts daily at this time.
# PerArea: every area has its own; otherwise there is one for the code folder.
# Check:   only reports, and ends at once when it is switched off or not due. With --when-due it
#          prints one line without names from the sources, which goes into the start log. Every
#          setup switches its task on, also within an update and if it was off before: the setting
#          decides, never the state of the task.
$Kinds = @(
    @{ Name = 'service'; Run = 'Service'; Command = @('service'); Log = '_service_start.log'
        Steady = $true; PerArea = $true },
    @{ Name = 'ai'; Run = 'Ai'; Command = @('ai-run'); Log = '_ai_start.log'
        Steady = $true; PerArea = $true },
    @{ Name = 'reconcile'; Run = 'Reconcile'; Command = @('reconcile'); Log = '_reconcile.log'
        At = $ReconcileAt; PerArea = $true },
    @{ Name = 'structure'; Run = 'Structure'; Command = @('structure', '--when-due')
        Log = '_structure.log'; At = '05:45'; PerArea = $true; Check = $true },
    @{ Name = 'permissions'; Run = 'Permissions'; Command = @('permissions', '--when-due')
        Log = '_permissions.log'; At = '05:30'; PerArea = $false; Check = $true },
    # Starts the service too, at the times of the wake plan.
    @{ Name = 'wake'; Run = 'Service'; Command = @('service'); Log = '_service_start.log'
        Wake = $true; PerArea = $true }
)
$WakeKind = @($Kinds | Where-Object { $_.Wake })[0]
$TickMinutes = 15
# The days as vbkb wake-times names them, and as the task scheduler does.
$WeekDays = @{
    Mon = 'Monday'; Tue = 'Tuesday'; Wed = 'Wednesday'; Thu = 'Thursday'; Fri = 'Friday'
    Sat = 'Saturday'; Sun = 'Sunday'
}
$ReconcileGiven = $PSBoundParameters.ContainsKey('ReconcileAt')
$SetupHint = 'Name -Area, -Config and -ReconcileAt again if they were set; with several areas once ' +
    'for each.'
# For messages: nothing for the area without a name.
$AreaText = ''
if ($Area) {
    $AreaText = " (area $Area)"
}
$ExtraNames = @((@($Extra) + @($Rest)) -split ',' | Where-Object { $_ })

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

function Write-Line([string]$Text) {
    # Past the pipeline: after a Ctrl+C, Write-Output would end the way back of the update.
    [Console]::Out.WriteLine($Text)
}

function Format-Quoted([string]$Text) {
    return '"' + $Text + '"'
}

function Invoke-Vbkb([string[]]$CommandArgs, [string]$OutFile, [string]$ErrFile,
    [string[]]$ConfigFiles = @($Config)) {
    # Starts vbkb.cmd; the output goes as bytes into files (UTF-8 from the program), not through
    # the encoding of the console. Without its own error file both go into the same one.
    $parts = @(Format-Quoted $VbkbCmd) + @($CommandArgs | ForEach-Object { Format-Quoted $_ })
    foreach ($file in @($ConfigFiles | Where-Object { $_ })) {
        $parts += @('--config', (Format-Quoted $file))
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

function Get-Answer([string[]]$CommandArgs, [string]$ConfigFile = $Config) {
    # What a vbkb command says: code, value (text) and the last line of the message.
    $outFile = New-TemporaryFile
    $errFile = New-TemporaryFile
    $code = Invoke-Vbkb $CommandArgs $outFile.FullName $errFile.FullName @($ConfigFile)
    $text = Read-TextFile $outFile.FullName
    $messageLines = @(Read-TextFile $errFile.FullName | Where-Object { $_.Trim() })
    Remove-Item -LiteralPath $outFile.FullName, $errFile.FullName
    $last = ''
    if ($messageLines.Count -gt 0) {
        $last = $messageLines[$messageLines.Count - 1].Trim()
    }
    return @{ Code = $code; Value = ($text -join "`n").Trim(); Error = $last }
}

function Get-Value([string]$Key, [string]$ConfigFile = $Config) {
    # One value of the config via vbkb value, as Get-Answer gives it.
    return Get-Answer @('value', $Key) $ConfigFile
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

function Test-Locations([string]$ConfigFile = $Config) {
    # The memory may lie in the file store, the program leaves it out when reading in; but no root
    # of the file store may be the memory or lie in it (otherwise the scan machine reads itself in).
    # The log folder never under a root; work and log folder on this machine, not on the network
    # (locks, ledger). A value that is not set reports nothing.
    $values = @{}
    foreach ($key in @('memory', 'log_folder', 'work_dir', 'volumes')) {
        $r = Get-Value "machine.$key" $ConfigFile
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
    $memory = $values['memory']
    $logs = $values['log_folder']
    foreach ($volume in $volumes) {
        if ($memory -and (Test-IsUnder $volume.Path $memory)) {
            $messages += "The volume $($volume.Type) ($($volume.Path)) is machine.memory or lies " +
                "in it: $memory - the memory may lie in the file store, but not the other way " +
                'round, otherwise the scan machine reads itself in.'
        }
        if ($logs -and (Test-IsUnder $logs $volume.Path)) {
            $messages += "machine.log_folder lies under the volume $($volume.Type) " +
                "($($volume.Path)): $logs - the log folder belongs on this machine, never in " +
                'the file store.'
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

function Get-TaskName($Kind, [string]$AreaName = $Area) {
    if ($AreaName -and $Kind.PerArea) {
        return "vbkb-$($Kind.Name)-$AreaName"
    }
    return "vbkb-$($Kind.Name)"
}

function Get-TaskList {
    # -WindowStyle Hidden does not work when Windows Terminal is the default terminal: the
    # console stays open (and ending it ends the program). conhost.exe --headless starts
    # powershell.exe without any window.
    $program = 'conhost.exe'
    $start = '--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' + (Format-Quoted $PSCommandPath)
    foreach ($kind in $Kinds) {
        $extra = ''
        if ($Config -and $kind.PerArea) {
            $extra += ' -Config ' + (Format-Quoted $Config)
        }
        if ($Area -and $kind.PerArea) {
            $extra += ' -Area ' + (Format-Quoted $Area)
        }
        $task = $kind.Clone()
        $task['Name'] = Get-TaskName $kind
        $task['Program'] = $program
        $task['Arguments'] = "$start -Run $($kind.Run)$extra"
        $task
    }
}

function Get-DefaultConfig {
    # Where the program looks without --config.
    return Join-Path (Split-Path -Parent $CodeDir) '_Config\pipeline\config.json'
}

function Get-ConfigPath([string]$File) {
    # Which config is meant, to compare two of them: the full path, without one the usual place.
    if (-not $File) {
        $File = Get-DefaultConfig
    }
    return [IO.Path]::GetFullPath($File)
}

function Get-PresentTask {
    # The tasks with the names of this script (every area, also the names up to 0.8.0) as they are
    # now, in the order of $Kinds. Own: they start something in this code folder. Config: the one
    # they pass on, empty without. Xml brings the definition back after a failed update.
    $all = @(Get-ScheduledTask -TaskName 'vbkb-*' -ErrorAction SilentlyContinue)
    $found = @()
    foreach ($kind in $Kinds) {
        foreach ($task in $all) {
            if ($task.TaskName -match "^vbkb-$($kind.Name)(?:-([a-z0-9][a-z0-9_-]*))?$" -and
                ($kind.PerArea -or -not $Matches[1])) {
                $found += @{ Task = $task; Kind = $kind; Area = "$($Matches[1])" }
            }
        }
    }
    foreach ($name in $OldTaskNames) {
        foreach ($task in @(Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)) {
            $found += @{ Task = $task; Kind = $null; Area = '' }
        }
    }
    foreach ($entry in $found) {
        $task = $entry.Task
        $place = ''
        foreach ($action in @($task.Actions)) {
            $place += " $($action.Arguments) $($action.WorkingDirectory)\"
        }
        $configFile = ''
        if ($place -match '\s-Config\s+"([^"]+)"') {
            $configFile = $Matches[1]
        }
        $start = ''
        if ($task.Triggers -and @($task.Triggers)[0].StartBoundary -match 'T(\d\d:\d\d)') {
            $start = $Matches[1]
        }
        $running = "$($task.State)" -eq 'Running'
        @{
            Name    = $task.TaskName
            Kind    = $entry.Kind
            Area    = $entry.Area
            Path    = $task.TaskPath
            Own     = $place.ToLowerInvariant().Contains((Get-NormalPath $CodeDir) + '\')
            # Not from the state: switched off while its program runs, it is 'Running' to the end.
            On      = [bool]$task.Settings.Enabled
            Running = $running
            Start   = $running -or $entry.Kind.Steady
            Config  = $configFile
            Time    = $start
            Xml     = (Export-ScheduledTask -TaskName $task.TaskName -TaskPath $task.TaskPath)
        }
    }
}

function Get-OwnArea($Present) {
    # The areas set up from this code folder, first the one without a name (''), then by name. The
    # one task for the whole code folder says nothing about an area.
    return @($Present | Where-Object { $_.Own -and (-not $_.Kind -or $_.Kind.PerArea) } |
            ForEach-Object { $_.Area } | Sort-Object -Unique)
}

function Get-AreaConfig($Present, [string]$AreaName) {
    # The config the tasks of this area pass on; empty: the usual place.
    $files = @($Present | Where-Object { $_.Own -and $_.Area -eq $AreaName -and $_.Config } |
            ForEach-Object { $_.Config })
    return "$($files[0])"
}

function Test-OtherConfig {
    # Before a setup: with -Area forgotten it would silently take the tasks of one area over for
    # the config of another. And two areas on one config: the service of the second would end at
    # the lock of the first, the reconcile run twice.
    $new = Get-ConfigPath $Config
    $present = @(Get-PresentTask)
    foreach ($task in @($present | Where-Object { $_.Own -and $_.Kind.PerArea -and
                $_.Area -eq $Area })) {
        $old = Get-ConfigPath $task.Config
        if ($old -eq $new) {
            continue
        }
        $removal = '-Remove'
        if ($Area) {
            $removal += " -Area $Area"
        }
        Exit-WithMessage ("Nothing set up${AreaText}: the task $($task.Name) is there with another " +
            "config.`n  Present:   $old`n  This call: $new`n" +
            "For a further area next to it: -Setup -Area NAME, with a name of its own.`n" +
            "To give the present tasks the other config: first $removal, then this call again.") 1
    }
    # Only the service task counts, every area has one: a task added by hand is no area.
    foreach ($task in @($present | Where-Object { $_.Own -and $_.Kind.Name -eq 'service' -and
                $_.Area -ne $Area })) {
        $old = Get-ConfigPath $task.Config
        if ($old -ne $new) {
            continue
        }
        $other = 'the area without a name'
        $removal = '-Remove'
        if ($task.Area) {
            $other = "the area $($task.Area)"
            $removal += " -Area $($task.Area)"
        }
        $call = '-Setup'
        if ($Area) {
            $call += " -Area $Area"
        }
        Exit-WithMessage ("Nothing set up${AreaText}: $other already uses the config $old.`n" +
            "Every area needs a config of its own: $call -Config FILE.`n" +
            "To give the area another name, first take the present one out: $removal.") 1
    }
}

function Get-WakePlan {
    # The wake plan as vbkb wake-times gives it: one line per weekday ("Mon 04:00 08:00"), a day
    # without wake time is missing. The program calculates it, here it is only turned round: per
    # time of day one weekly trigger with its days, at most 24 (Windows arms the wake timer only
    # for a trigger itself, not for its repetitions).
    # Wanted: there are wake times. Known: the answer is certain. Exit code 0 without a line means
    # no wake plan; every other exit code means unknown, and then a present task stays.
    $wakeName = Get-TaskName $WakeKind
    $plan = @{ Wanted = $false; Known = $false; Lines = @(); Times = @(); Days = @{} }
    $unknown = 'Wake plan unknown, a present task "' + $wakeName + '" stays as it is'
    $repeat = 'First vbkb check, then run the setup again.'
    $r = Get-Answer @('wake-times')
    if ($r.Code -ne 0) {
        $plan.Lines = @("$unknown (vbkb wake-times, exit code $($r.Code)): $($r.Error)", $repeat)
        return $plan
    }
    $again = 'After changing times.rest_days, times.wake_*, times.legacy_* or ' +
        'times.quiet_window_* run the setup again; the task keeps the old wake times until then.'
    if (-not $r.Value) {
        $plan.Known = $true
        $plan.Lines = @("No wake task `"$wakeName`". $($r.Error)", $again)
        return $plan
    }
    $days = @{}
    foreach ($line in ($r.Value -split "`n")) {
        if ($line -notmatch '^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)( ([01][0-9]|2[0-3]):00)+$') {
            $plan.Lines = @("$unknown (vbkb wake-times, line not understood): $line", $repeat)
            return $plan
        }
        $day, $times = -split $line
        foreach ($time in @($times)) {
            $days[$time] = @($days[$time] | Where-Object { $_ }) + $day
        }
    }
    $plan.Known = $true
    $plan.Wanted = $true
    $plan.Times = @($days.Keys | Sort-Object)
    $plan.Days = $days
    $plan.Lines = @("Wake task `"$wakeName`": energy saving mode.", $again)
    return $plan
}

function Get-SetupTask($Plan) {
    # The tasks the setup creates: vbkb-wake only with the wake plan.
    return @(Get-TaskList | Where-Object { -not $_.Wake -or $Plan.Wanted })
}

function Show-Task($Task, $Plan) {
    if ($Task.Steady) {
        $when = "at logon of $UserName, then every $TickMinutes minutes"
    } elseif ($Task.Wake) {
        $when = 'weekly, one trigger per time of day'
    } else {
        $when = "daily at $($Task.At)"
    }
    Write-Output ('Task "' + $Task.Name + '"')
    Write-Output "  Trigger:  $when"
    if ($Task.Wake) {
        foreach ($time in $Plan.Times) {
            Write-Output "            $time $($Plan.Days[$time] -join ' ')"
        }
    }
    Write-Output "  Starts:   $($Task.Program) $($Task.Arguments)"
    $with = ''
    if (-not $Task.PerArea) {
        $with = ' with the config of every area'
    }
    Write-Output "  Calls:    vbkb.cmd $($Task.Command)$with (in the folder $CodeDir)"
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
    if ($Task.Steady) {
        $triggers = @(
            (New-ScheduledTaskTrigger -AtLogOn -User $UserName),
            (New-ScheduledTaskTrigger -Once -At (Get-Date) `
                -RepetitionInterval (New-TimeSpan -Minutes $TickMinutes))
        )
    } elseif ($Task.Wake) {
        $triggers = @()
        foreach ($time in $Plan.Times) {
            $names = @($Plan.Days[$time] | ForEach-Object { $WeekDays[$_] })
            $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $names -At $time
            # Windows PowerShell 5.1 converts -At to UTC (...Z): local time, without zone.
            $trigger.StartBoundary = (Get-Date $time).ToString('yyyy-MM-ddTHH:mm:ss',
                [Globalization.CultureInfo]::InvariantCulture)
            $triggers += $trigger
        }
    } else {
        $triggers = New-ScheduledTaskTrigger -Daily -At $Task.At
        $triggers.StartBoundary = (Get-Date $Task.At).ToString('yyyy-MM-ddTHH:mm:ss',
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
    if ($env:VBKB_SETUP_HOLD) {
        # Called by -Update: it switches the tasks on when everything is through. Not the checks:
        # an update from a state without them does not know their tasks and would leave them off.
        $settingArgs['Disable'] = -not $Task.Check
    }
    $settings = New-ScheduledTaskSettingsSet @settingArgs
    $principal = New-ScheduledTaskPrincipal -UserId $UserName -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Task.Name -Action $action -Trigger $triggers `
        -Settings $settings -Principal $principal -Force | Out-Null
    Write-Output "Task created: $($Task.Name)"
}

function Remove-OldTask {
    # Takes out the tasks with the names up to 0.8.0, if present; a trial only names them. They
    # belong to the area without a name. -Remove leaves those of another code folder alone.
    if ($Area) {
        return
    }
    $found = $false
    foreach ($task in @(Get-PresentTask | Where-Object { -not $_.Kind -and
                ($_.Own -or -not $Remove) })) {
        $found = $true
        if ($DryRun) {
            Write-Output "would take out (name up to 0.8.0): $($task.Name)"
            continue
        }
        Unregister-ScheduledTask -TaskName $task.Name -TaskPath $task.Path -Confirm:$false
        Write-Output "Old task taken out: $($task.Name)"
    }
    # -Remove has ended it before.
    if ($found -and -not $DryRun -and -not $Remove) {
        Write-Output ('A running service or AI process of an old task does not end through ' +
            'this; stop it in the Task Manager.')
    }
}

function Remove-WakeTask {
    # Without wake times a present vbkb-wake goes; a trial only names it.
    $name = Get-TaskName $WakeKind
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
    # Says whether Windows may wake the computer for the wake task; changes nothing.
    $wakeName = Get-TaskName $WakeKind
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
                Write-Output ($head + "off - Windows will not wake the computer for $wakeName. " +
                    "Switch it on yourself: $where (Enable).")
            } elseif ($value -eq 1) {
                Write-Output ($head + "on - Windows may wake the computer for $wakeName.")
            } elseif ($value -eq 2) {
                Write-Output ($head + 'important wake timers only - whether Windows counts ' +
                    "$wakeName as important is not certain; Enable is certain: $where.")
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
    } elseif (@($r.Lines | Where-Object { "$_" -match "$wakeName(?![a-z0-9_-])" }).Count -gt 0) {
        Write-Output "  Wake timers of Windows: $wakeName is listed."
    } else {
        Write-Output ("  Wake timers of Windows: $wakeName is not listed yet; Windows arms the " +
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
        Exit-WithMessage ("Nothing set up${AreaText}: config not readable (vbkb value ai.connector, exit " +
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
        Exit-WithMessage ("Nothing set up${AreaText}: vbkb ai-quota ended with exit code $($process.ExitCode). " +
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
        Exit-WithMessage ("Nothing set up${AreaText}: vbkb ai-agent ended with exit code $($process.ExitCode). " +
            'First vbkb check, then finish vbkb ai-agent and run the setup again.') 1
    }
}

function Invoke-Setup {
    # An update gives every area its own config, or changes it on purpose.
    if ($Setup -and -not $env:VBKB_SETUP_HOLD) {
        Test-OtherConfig
    }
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
            Exit-WithMessage "Nothing set up$AreaText. Correct the config first, then vbkb check." 1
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
    if ($wake.Known -and -not $wake.Wanted) {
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
        Exit-WithMessage "Docs not stored$AreaText (vbkb docs, exit code $code)." 1
    }
    if (-not $wake.Known) {
        Exit-WithMessage ("Done$AreaText, but the wake plan is unknown (reason above). First vbkb check, " +
            'then run the setup again.') 0
    }
    Exit-WithMessage "Done$AreaText. Then vbkb check." 0
}

function Invoke-Remove {
    $present = @(Get-PresentTask)
    $areas = @(Get-OwnArea $present)
    $others = @($areas | Where-Object { $_ -ne $Area })
    $areaConfig = Get-AreaConfig $present $Area
    if ($Config -and $others.Count -gt 0) {
        # With -Area forgotten the wrong area would stand still.
        $named = Get-ConfigPath $Config
        $reason = ''
        if ($areas -notcontains $Area) {
            $reason = 'is not set up'
        } elseif ((Get-ConfigPath $areaConfig) -ne $named) {
            $reason = "does not run with the config $named"
        }
        if ($reason) {
            $which = 'the area without a name'
            if ($Area) {
                $which = "the area $Area"
            }
            $lines = @($areas | ForEach-Object {
                    $name = if ($_) { $_ } else { '(without a name)' }
                    "  ${name}: $(Get-ConfigPath (Get-AreaConfig $present $_))`n" })
            Exit-WithMessage ("Nothing taken out: $which $reason. Set up are:`n$(-join $lines)" +
                'Name the area instead of the config: -Remove -Area NAME, for the one without a ' +
                'name only -Remove.') 1
        }
    }
    # The whole call, read before the tasks are gone.
    $again = '-Setup.'
    if ($Area -or $others.Count -gt 0) {
        $again = '-Setup'
        if ($Area) {
            $again += " -Area $Area"
        }
        if ($areaConfig) {
            $again += ' -Config ' + (Format-Quoted $areaConfig)
        }
    }
    $left = @()
    if (-not $DryRun) {
        $workDir = ''
        if ($areas -contains $Area) {
            $r = Get-Value 'machine.work_dir' $areaConfig
            if ($r.Code -eq 0) {
                $workDir = $r.Value
            } else {
                Write-Output "Work folder not readable, its locks are not checked: $($r.Error)"
            }
        }
        $only = @{ Area = $Area; Last = $others.Count -eq 0 }
        $seen = @{}
        # Before the stop: a program whose starter is gone would no longer be recognized.
        [void]@(Get-VbkbProcess $workDir $seen $only)
        Stop-VbkbTask $only
        $left = @(Wait-VbkbEnd $workDir $seen $only)
    }
    foreach ($task in (Get-TaskList)) {
        if (-not $task.PerArea -and $others.Count -gt 0) {
            continue
        }
        $there = @($present | Where-Object { $_.Name -eq $task.Name })
        $own = @($there | Where-Object { $_.Own })
        if ($there.Count -gt 0 -and $own.Count -eq 0) {
            Write-Output "belongs to another code folder, stays: $($task.Name)"
        } elseif ($DryRun) {
            Write-Output "would take out: $($task.Name)"
        } elseif ($own.Count -eq 0) {
            Write-Output "not set up: $($task.Name)"
        } else {
            foreach ($entry in $own) {
                Unregister-ScheduledTask -TaskName $entry.Name -TaskPath $entry.Path -Confirm:$false
            }
            Write-Output "Task taken out: $($task.Name)"
        }
    }
    Remove-OldTask
    if ($others.Count -gt 0) {
        $names = @($others | ForEach-Object { if ($_) { $_ } else { '(without a name)' } })
        Write-Output ("Areas that stay set up: $($names -join ', '). vbkb-permissions goes with the " +
            'last one.')
    }
    if ($DryRun) {
        Exit-WithMessage 'Trial: nothing taken out.' 0
    }
    if ($left.Count -gt 0) {
        Exit-WithMessage ("Still running after $WaitSeconds s${AreaText}: $($left -join ', '). " +
            "End it in the Task Manager. Set up again with $again") 1
    }
    Exit-WithMessage "Nothing of it runs any more$AreaText. Set up again with $again" 0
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

function Get-RunConfig {
    # For the task of the whole code folder: the configs of all areas, from their tasks as they are
    # now. There is no list of areas that could be out of date.
    $present = @(Get-PresentTask)
    foreach ($areaName in @(Get-OwnArea $present)) {
        $file = Get-AreaConfig $present $areaName
        if (-not $file) {
            $file = Get-DefaultConfig
        }
        $file
    }
}

function Start-Program {
    # What happens before the program, and what it says before it has its own log, goes into
    # the start log in the log folder (without a readable config: in the default folder).
    $kind = @($Kinds | Where-Object { $_.Run -eq $Run })[0]
    $command = $kind.Command -join ' '
    $configFiles = @($Config)
    if (-not $kind.PerArea) {
        $found = @(Get-RunConfig)
        if ($found.Count -gt 0) {
            $configFiles = $found
        }
    }
    # A missing log folder is never created here (no self-healing): the start log goes to
    # the default folder and the start check of the program reports the missing folder.
    $r = Get-Value 'machine.log_folder' $configFiles[0]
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
    $file = Join-Path $logDir $kind.Log
    Write-LogLine $file "Start by the task${AreaText}: vbkb.cmd $command"
    foreach ($note in $notes) {
        Write-LogLine $file $note
    }
    if ($kind.Steady) {
        Wait-ForMemory $file
    }
    $env:VBKB_LOG_FILE = $file
    $outFile = New-TemporaryFile
    $code = Invoke-Vbkb $kind.Command $outFile.FullName '' $configFiles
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
    $names = @(Get-TaskList | Where-Object { $_.Steady } | ForEach-Object { Format-Quoted $_.Name })
    $text += ' Then vbkb check; then run the setup again, it can take over the values from ' +
        "the previous version. End the tasks $($names -join ' and '); the Task Scheduler " +
        "starts them again within $TickMinutes minutes."
    Exit-WithMessage $text 0
}


# --- Update --------------------------------------------------------------------------------------

function Invoke-Tool([string]$Program, [string[]]$Arguments) {
    # git or uv in the code folder: exit code and lines (messages included).
    $ErrorActionPreference = 'Continue'
    Push-Location -LiteralPath $CodeDir
    try {
        $lines = @(& $Program @Arguments 2>&1 | ForEach-Object { "$_" })
        return @{ Code = $LASTEXITCODE; Lines = $lines }
    } finally {
        Pop-Location
    }
}

function Get-ToolError([string]$Call, $Result) {
    $text = "$Call failed (exit code $($Result.Code))"
    $last = @($Result.Lines | Where-Object { $_.Trim() } | Select-Object -Last 5)
    if ($last.Count -gt 0) {
        $text += ': ' + ($last -join ' / ')
    }
    return $text
}

function Get-PlainName([string]$Name) {
    # The normal form of a package or extra name.
    return ($Name.ToLowerInvariant() -replace '[-_.]+', '-')
}

function Get-ExtraTable([string[]]$Lines) {
    # The extras of a pyproject.toml with the names of their direct packages.
    $table = @{}
    $inside = $false
    $text = ''
    foreach ($line in $Lines) {
        if ($line -match '^\s*\[([^\[\]"'']+)\]\s*(#.*)?$') {
            $inside = $Matches[1].Trim() -eq 'project.optional-dependencies'
        } elseif ($inside -and $line -notmatch '^\s*#') {
            $text += ' ' + ($line -replace '\s#[^"'']*$', '')
        }
    }
    $entry = '([A-Za-z0-9._-]+)["'']?\s*=\s*\[((?:[^\]"'']|"[^"]*"|''[^'']*'')*)\]'
    foreach ($hit in [regex]::Matches($text, $entry)) {
        $packages = @()
        foreach ($item in [regex]::Matches($hit.Groups[2].Value, '["'']\s*([A-Za-z0-9][A-Za-z0-9._-]*)[^"'']*["'']')) {
            $packages += Get-PlainName $item.Groups[1].Value
        }
        $table[(Get-PlainName $hit.Groups[1].Value)] = $packages
    }
    return $table
}

function Get-InstalledExtra($Table) {
    # An extra counts as set up when all its direct packages are installed.
    $installed = @{}
    $packages = Join-Path $CodeDir '.venv\Lib\site-packages'
    if (Test-Path -LiteralPath $packages -PathType Container) {
        foreach ($folder in (Get-ChildItem -LiteralPath $packages -Directory -Filter '*.dist-info')) {
            $installed[(Get-PlainName ($folder.Name -split '-')[0])] = $true
        }
    }
    foreach ($name in ($Table.Keys | Sort-Object)) {
        $missing = @($Table[$name] | Where-Object { -not $installed.ContainsKey($_) })
        if (@($Table[$name]).Count -gt 0 -and $missing.Count -eq 0) {
            $name
        }
    }
}

function Get-SyncArgument([string[]]$Names) {
    $arguments = @('sync', '--frozen')
    foreach ($name in $Names) {
        $arguments += @('--extra', $name)
    }
    return $arguments
}

function Get-UpdateTarget {
    # The commit to switch to: Commit and Name, or Error. Without -Commit the newest release tag
    # by version order; pre-releases do not count.
    if ($Commit) {
        $r = Invoke-Tool 'git' @('rev-parse', '--verify', '--quiet', ($Commit + '^{commit}'))
        $found = "$(@($r.Lines)[0])"
        if ($r.Code -ne 0 -or -not $found.StartsWith($Commit.ToLowerInvariant())) {
            return @{ Error = "the commit $Commit is not there after git fetch --tags" }
        }
        return @{ Commit = $found; Name = "commit $found" }
    }
    $r = Invoke-Tool 'git' @('tag', '--list')
    $tag = $r.Lines | Where-Object { $_ -match '^v\d+(\.\d+)*$' } | Sort-Object {
        ($_.Substring(1).Split('.') | ForEach-Object { $_.PadLeft(12, '0') }) -join '.'
    } | Select-Object -Last 1
    if ($r.Code -ne 0 -or -not $tag) {
        return @{ Error = 'no release tag found (vX.Y.Z); name a commit with -Commit' }
    }
    $r = Invoke-Tool 'git' @('rev-parse', '--verify', '--quiet', "refs/tags/$tag^{commit}")
    if ($r.Code -ne 0) {
        return @{ Error = "the release $tag names no commit" }
    }
    $found = "$(@($r.Lines)[0])"
    return @{ Commit = $found; Name = "release $tag, commit $found"; Tag = $tag }
}

function Test-InScope($Only, $Kind, [string]$AreaName) {
    # Whether something belongs to the area a removal is about (Only: Area, and Last for the last
    # one, with which the task of the whole code folder goes). Without Only everything does.
    if (-not $Only) {
        return $true
    }
    if ($Kind -and -not $Kind.PerArea) {
        return $Only.Last
    }
    return $AreaName -eq $Only.Area
}

function Test-LineInScope($Only, [string]$Line) {
    # The same for the command line of a start of this script. conhost.exe hands -Area "NAME" on
    # without the quotes. What needs its quotes is a path with spaces and may look like a switch.
    $plain = $Line -replace '"([^"\s]*)"', '$1' -replace '"[^"]*"', ''
    $kind = $null
    if ($plain -match '\s-run\s+(\w+)') {
        $word = $Matches[1]
        $kind = @($Kinds | Where-Object { $_.Run -eq $word })[0]
    }
    $areaName = ''
    if ($plain -match '\s-area\s+([a-z0-9_-]+)') {
        $areaName = $Matches[1]
    }
    return Test-InScope $Only $kind $areaName
}

function Import-ConsoleCall {
    Add-Type -Namespace VbkbSetup -Name Console -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern bool FreeConsole();
[DllImport("kernel32.dll")] public static extern bool AttachConsole(uint process);
[DllImport("kernel32.dll")] public static extern bool SetConsoleCtrlHandler(IntPtr handler, bool add);
[DllImport("kernel32.dll")] public static extern bool GenerateConsoleCtrlEvent(uint kind, uint group);
'@
}

function Send-ConsoleEnd {
    # Ctrl+C to one console, as if pressed in its window. Runs as a process of its own (Stop-Program):
    # a process has only one console, this one gives its own up for the foreign one.
    Import-ConsoleCall
    # The number may belong to another process by now: its start time tells (to the second).
    $process = Get-Process -Id $EndConsole -ErrorAction SilentlyContinue
    if (-not $process -or ($ConsoleBegan -and
            [math]::Abs($process.StartTime.Ticks - $ConsoleBegan) -gt 10000000)) {
        exit 1
    }
    [void][VbkbSetup.Console]::FreeConsole()
    if (-not [VbkbSetup.Console]::AttachConsole($EndConsole)) {
        exit 1
    }
    # Not for this process itself.
    [void][VbkbSetup.Console]::SetConsoleCtrlHandler([IntPtr]::Zero, $true)
    $sent = [VbkbSetup.Console]::GenerateConsoleCtrlEvent(0, 0)
    # The event needs a moment before this process leaves the console.
    Start-Sleep -Milliseconds 500
    exit [int](-not $sent)
}

function Stop-Program($Only) {
    # Ctrl+C to what the tasks of this installation have started. Needed because ending a task ends
    # only its first process, conhost.exe; the program below it would run on without a console.
    # Only consoles of a headless start of this very script, never a window of the user.
    $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, Name, CommandLine, CreationDate)
    $script = $PSCommandPath.ToLowerInvariant()
    foreach ($process in $all) {
        $line = "$($process.CommandLine)".ToLowerInvariant()
        if ($process.Name -ne 'conhost.exe' -or -not $line.Contains($script) -or
            $line -notmatch '\s--headless\s.*\s-run\s' -or -not (Test-LineInScope $Only $line)) {
            continue
        }
        $inside = @($all | Where-Object { $_.ParentProcessId -eq $process.ProcessId -and
                $_.CreationDate -ge $process.CreationDate }) | Select-Object -First 1
        if ($inside) {
            $call = '-NoProfile -ExecutionPolicy Bypass -File ' + (Format-Quoted $PSCommandPath) +
                " -EndConsole $($inside.ProcessId) -ConsoleBegan $($inside.CreationDate.Ticks)"
            # If it fails, the wait for the end tells what still runs.
            Start-Process -FilePath 'powershell.exe' -ArgumentList $call -WindowStyle Hidden -Wait
        }
    }
}

function Stop-VbkbTask($Only) {
    # Switched off as well: otherwise the repetition starts them again in between. First the
    # Ctrl+C, then the end of the tasks: with conhost.exe the console goes, and with it the
    # question of cmd whether to end the batch file.
    $tasks = @(Get-PresentTask | Where-Object { $_.Own -and
                (Test-InScope $Only $_.Kind $_.Area) })
    foreach ($task in ($tasks | Where-Object { $_.On })) {
        Disable-ScheduledTask -TaskName $task.Name -TaskPath $task.Path | Out-Null
    }
    Stop-Program $Only
    foreach ($task in ($tasks | Where-Object { $_.Running })) {
        Stop-ScheduledTask -TaskName $task.Name -TaskPath $task.Path
    }
}

function Start-VbkbTask($Before) {
    # Switches the present tasks on and starts them; those that were off before stay off.
    $off = @($Before | Where-Object { -not $_.On } | ForEach-Object { $_.Name })
    $start = @($Before | Where-Object { $_.Start } | ForEach-Object { $_.Name })
    $known = @($Before | ForEach-Object { $_.Name })
    foreach ($task in @(Get-PresentTask | Where-Object { $_.Own })) {
        if ($off -contains $task.Name) {
            if ($task.On) {
                Disable-ScheduledTask -TaskName $task.Name -TaskPath $task.Path | Out-Null
            }
            Write-Line "Task stays off as before: $($task.Name)"
            continue
        }
        if (-not $task.On) {
            Enable-ScheduledTask -TaskName $task.Name -TaskPath $task.Path | Out-Null
        }
        if ($start -contains $task.Name -or ($known -notcontains $task.Name -and $task.Start)) {
            Start-ScheduledTask -TaskName $task.Name -TaskPath $task.Path
            Write-Line "Task started: $($task.Name)"
        } else {
            Write-Line "Task switched on: $($task.Name)"
        }
    }
}

function Restore-VbkbTask($Before) {
    # The definitions from before a failed setup; what the setup created new goes again.
    $known = @($Before | ForEach-Object { $_.Name })
    foreach ($task in @(Get-PresentTask | Where-Object { $_.Own -and $known -notcontains $_.Name })) {
        Unregister-ScheduledTask -TaskName $task.Name -TaskPath $task.Path -Confirm:$false
    }
    foreach ($task in $Before) {
        Register-ScheduledTask -TaskName $task.Name -TaskPath $task.Path -Xml $task.Xml -Force | Out-Null
    }
}

function Get-HeldLock([string]$WorkDir) {
    # The held locks of the work folder. vbkb locks one byte far behind the content (2^30);
    # reading it fails while the lock is held. The content names the process.
    if (-not $WorkDir) {
        return
    }
    $folder = Join-Path $WorkDir 'running'
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) {
        return
    }
    foreach ($file in (Get-ChildItem -LiteralPath $folder -File -Filter '*.lock')) {
        try {
            $stream = [IO.File]::Open($file.FullName, 'Open', 'Read', 'ReadWrite, Delete')
        } catch {
            continue
        }
        try {
            $reader = New-Object IO.StreamReader($stream)
            $holder = $reader.ReadToEnd().Trim()
            [void]$stream.Seek(1073741824, 'Begin')
            try {
                [void]$stream.ReadByte()
            } catch {
                "lock $($file.Name) held by process $holder"
            }
        } finally {
            $stream.Dispose()
        }
    }
}

function Get-VbkbProcess([string[]]$WorkDirs, $Seen, $Only) {
    # What still runs of this installation, one line each. The program itself does not name the code
    # folder in its command line, so: starters with this folder and everything below them; what was
    # seen before and still runs; a vbkb that has loaded something from this .venv; held locks.
    # With Only (one area, see Test-InScope) a process counts only if its start names the area, or
    # if it runs below such a start; the locks tell the rest.
    $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, Name, CommandLine, CreationDate)
    $starter = (Join-Path $CodeDir 'vbkb.cmd').ToLowerInvariant()
    $script = $PSCommandPath.ToLowerInvariant()
    $venv = (Get-NormalPath (Join-Path $CodeDir '.venv')) + '\'
    $own = @{}
    foreach ($process in $all) {
        $line = "$($process.CommandLine)".ToLowerInvariant()
        $key = "$($process.ProcessId) $($process.CreationDate.Ticks)"
        $hit = $Seen.ContainsKey($key)
        if (-not $hit -and @('conhost.exe', 'powershell.exe', 'cmd.exe') -contains $process.Name) {
            $hit = (-not $Only -and $line.Contains($starter)) -or ($line.Contains($script) -and
                $line -match '\s-run\s' -and (Test-LineInScope $Only $line))
        }
        if (-not $hit -and -not $Only -and $line -match '-m vbkb\.cli\b') {
            $loaded = @()
            try {
                $loaded = @((Get-Process -Id $process.ProcessId -ErrorAction Stop).Modules |
                        Where-Object { "$($_.FileName)".ToLowerInvariant().StartsWith($venv) })
            } catch {
                # Gone meanwhile, or not readable: the locks still tell.
                $loaded = @()
            }
            $hit = $loaded.Count -gt 0
        }
        if ($hit -and $process.ProcessId -ne $PID) {
            $own[$process.ProcessId] = $process
        }
    }
    do {
        $before = $own.Count
        foreach ($process in $all) {
            $parent = $own[$process.ParentProcessId]
            if ($parent -and $process.ProcessId -ne $PID -and
                -not $own.ContainsKey($process.ProcessId) -and
                $process.CreationDate -ge $parent.CreationDate) {
                $own[$process.ProcessId] = $process
            }
        }
    } while ($own.Count -gt $before)
    foreach ($process in $own.Values) {
        $Seen["$($process.ProcessId) $($process.CreationDate.Ticks)"] = $true
        "$($process.Name) (process $($process.ProcessId))"
    }
    foreach ($dir in $WorkDirs) {
        Get-HeldLock $dir
    }
}

function Wait-VbkbEnd([string[]]$WorkDirs, $Seen, $Only) {
    # Waits until nothing of this installation (Only: of one area) runs any more; returns what is
    # left at the limit.
    # Nothing is killed.
    $began = Get-Date
    $told = $false
    while ($true) {
        $left = @(Get-VbkbProcess $WorkDirs $Seen $Only)
        if ($left.Count -eq 0 -or ((Get-Date) - $began).TotalSeconds -ge $WaitSeconds) {
            return $left
        }
        if (-not $told -and ((Get-Date) - $began).TotalSeconds -ge 5) {
            # Not Write-Output: that would become part of the result.
            [Console]::Out.WriteLine("Still running: $($left -join ', '). Waiting at most " +
                "$WaitSeconds s; what does not end by itself can be ended in the Task Manager.")
            $told = $true
        }
        Start-Sleep -Milliseconds 500
    }
}

function Get-OffHint {
    # For the end of an update, if an area has no task on and none that still runs: after a killed
    # update the next one takes them for switched off on purpose. Neither the checks nor another
    # area show that it runs.
    $own = @(Get-PresentTask | Where-Object { $_.Own })
    $areas = @(Get-OwnArea $own)
    $hint = ''
    foreach ($areaName in $areas) {
        if (@($own | Where-Object { ($_.On -or $_.Running) -and $_.Area -eq $areaName -and
                    -not $_.Kind.Check }).Count -gt 0) {
            continue
        }
        $label = ''
        $switch = ''
        if ($areaName) {
            $label = " (area $areaName)"
            $switch = " -Area $areaName"
        } elseif ($areas.Count -gt 1) {
            $label = ' (area without a name)'
        }
        $hint += "`nAll tasks of vbkb$label are off, so vbkb$label stands still. " +
            "-Setup$switch switches them on."
    }
    if ($hint) {
        $hint += " $SetupHint"
    }
    return $hint
}

function Restore-OldState($State, [string]$Reason) {
    # The way back after a failed step or a Ctrl+C, then the end with the reason.
    $env:VBKB_SETUP_HOLD = $null
    if ($State.Console) {
        # From here on a further Ctrl+C is ignored, also by what is started now.
        [void][VbkbSetup.Console]::SetConsoleCtrlHandler([IntPtr]::Zero, $true)
    }
    if (-not $State.Switched) {
        $hint = ''
        try {
            Start-VbkbTask $State.Tasks
            $hint = Get-OffHint
        } catch {
            Write-Line ("Not all tasks are on again ($($_.Exception.Message)): -Setup " +
                "switches them on. $SetupHint")
        }
        Write-Line "Update aborted, the code is unchanged: $Reason$hint"
        exit 1
    }
    Write-Line "Update failed: $Reason"
    Write-Line 'Going back to the old state ...'
    $old = $State.Branch
    if (-not $old) {
        $old = $State.Head
    }
    $syncArgs = @(Get-SyncArgument $State.OldExtras)
    try {
        if ($State.SetupBegun) {
            Stop-VbkbTask
            $left = @(Wait-VbkbEnd $State.WorkDirs $State.Seen)
            if ($left.Count -gt 0) {
                throw "still running after $WaitSeconds s: $($left -join ', ')"
            }
        }
        if (-not $State.Renew) {
            # The clone was clean before the update, so --force overwrites nothing of anyone.
            $goBack = @('checkout', '--quiet', '--force')
            if (-not $State.Branch) {
                $goBack += '--detach'
            }
            $r = Invoke-Tool 'git' ($goBack + @($old, '--'))
            if ($r.Code -ne 0) {
                throw (Get-ToolError "git checkout $old" $r)
            }
        }
        if ($State.Sync) {
            $r = Invoke-Tool 'uv' $syncArgs
            if ($r.Code -ne 0) {
                throw (Get-ToolError "uv $($syncArgs -join ' ')" $r)
            }
        }
        if ($State.SetupBegun) {
            Restore-VbkbTask $State.Tasks
        }
        Start-VbkbTask $State.Tasks
    } catch {
        $byHand = 'powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 '
        $setupCalls = @()
        $starts = @()
        $off = @()
        $offText = ''
        foreach ($entry in $State.Setups) {
            if ($State.SetupBegun -and $entry.Changed) {
                $setupCalls += $byHand + ($entry.RemoveArgs -join ' ')
            }
            $setupCalls += $byHand + ($entry.OldArgs -join ' ')
            # What was off before. Not the checks, they are always switched on; nor the names up to
            # 0.8.0, a setup takes those out.
            $tasks = @($State.Tasks | Where-Object { $_.Area -eq $entry.Area -and -not $_.Kind.Check })
            $areaOff = @($tasks | Where-Object { -not $_.On -and $_.Kind } | ForEach-Object { $_.Name })
            $disable = @($areaOff | ForEach-Object { "Disable-ScheduledTask $_" }) -join '; '
            if ($areaOff.Count -gt 0 -and @($tasks | Where-Object { $_.On }).Count -eq 0) {
                # Like Get-OffHint: hardly on purpose, an update whose way back failed leaves them so.
                $label = ''
                if ($entry.Area) {
                    $label = " (area $($entry.Area))"
                } elseif ($State.Setups.Count -gt 1) {
                    $label = ' (area without a name)'
                }
                $offText += "`nAll tasks of vbkb$label were off before this update, probably since " +
                    'an earlier one that failed or was broken off: steps 4 and 5 switch them on. If ' +
                    'its message names tasks that were off even then, switch those off again after ' +
                    'step 4 and leave them out of step 5. If all were off on purpose, leave them out ' +
                    "of step 5 and after step 4: $disable"
                $areaOff = @()
            } elseif ($areaOff.Count -gt 0) {
                $setupCalls += $disable
                $off += $areaOff
            }
            foreach ($kind in @($Kinds | Where-Object { $_.Steady })) {
                $name = Get-TaskName $kind $entry.Area
                if ($areaOff -notcontains $name) {
                    $starts += $name
                }
            }
        }
        if ($off.Count -gt 0) {
            $offText += "`nOff before the update: $($off -join ', '); step 4 switches that off again " +
                'after the setup. A program of it that has started by then runs on: end it in the ' +
                'Task Manager.'
        }
        if ($offText) {
            $offText += "`n"
        } else {
            $offText = ' '
        }
        $startText = ''
        if ($starts.Count -gt 0) {
            $startText = "Start-ScheduledTask $($starts -join ', then '); then "
        }
        Write-Line (("The way back failed too: $($_.Exception.Message)`n" +
                'vbkb stands still, its tasks may be switched off; -Setup (step 4) switches them ' +
                "on.${offText}By hand, once the reason is gone, in ${CodeDir}:`n" +
                "  1. End what still runs of vbkb in the Task Manager.`n" +
                "  2. git checkout --force $old`n" +
                "  3. uv $($syncArgs -join ' ')`n" +
                "  4. $($setupCalls -join "`n     ")`n" +
                "  5. ${startText}vbkb check.") +
            "`nReason of the failed update: $Reason")
        exit 1
    }
    if ($State.SetupBegun) {
        Write-Line ('Docs the new setup has already put into the memory stay; vbkb docs brings ' +
            'back those of the old state (with several areas once for each, with its --config).')
    }
    Write-Line "Update aborted, the old state is back ($old). Reason: $Reason$(Get-OffHint)"
    exit 1
}

function Invoke-Update {
    $stop = 'Update aborted, nothing changed: '
    foreach ($program in @('git', 'uv')) {
        if (-not (Get-Command $program -CommandType Application -ErrorAction SilentlyContinue)) {
            Exit-WithMessage "$stop$program not found on PATH." 1
        }
    }
    # A question for a password would hang.
    $env:GIT_TERMINAL_PROMPT = '0'
    $r = Invoke-Tool 'git' @('rev-parse', '--show-prefix')
    if ($r.Code -ne 0 -or "$($r.Lines -join '')".Trim()) {
        Exit-WithMessage "$stop$CodeDir is not a git clone of its own." 1
    }
    $r = Invoke-Tool 'git' @('status', '--porcelain')
    if ($r.Code -ne 0) {
        Exit-WithMessage ($stop + (Get-ToolError 'git status' $r)) 1
    }
    if ($r.Lines.Count -gt 0) {
        Write-Output ($stop + 'the code folder has changes of its own:')
        Exit-WithMessage ($r.Lines -join "`n") 1
    }
    $r = Invoke-Tool 'git' @('fetch', '--quiet', '--tags')
    if ($r.Code -ne 0) {
        Exit-WithMessage ($stop + (Get-ToolError 'git fetch --tags' $r)) 1
    }
    $target = Get-UpdateTarget
    if ($target.Error) {
        Exit-WithMessage "$stop$($target.Error)." 1
    }
    $r = Invoke-Tool 'git' @('rev-parse', 'HEAD')
    if ($r.Code -ne 0) {
        Exit-WithMessage ($stop + (Get-ToolError 'git rev-parse HEAD' $r)) 1
    }
    $state = @{ Head = "$($r.Lines[0])"; Switched = $false; SetupBegun = $false; Seen = @{} }
    # On the named commit already: the setup is renewed all the same, add-ons outside the code
    # folder may have changed and running processes still use their old state.
    $state.Renew = $Commit -and $state.Head -eq $target.Commit
    $state.Sync = -not $state.Renew -or $ExtraNames.Count -gt 0
    if ($state.Head -eq $target.Commit -and -not $state.Renew) {
        Exit-WithMessage "Already on the target ($($target.Name)); nothing changed.$(Get-OffHint)" 0
    }
    if ($target.Tag) {
        $r = Invoke-Tool 'git' @('merge-base', '--is-ancestor', $target.Commit, $state.Head)
        if ($r.Code -eq 0) {
            Exit-WithMessage ("Already newer than the newest release ($($target.Name)); nothing " +
                "changed. An older state only with -Commit.$(Get-OffHint)") 0
        }
    }
    $r = Invoke-Tool 'git' @('symbolic-ref', '--quiet', '--short', 'HEAD')
    if ($r.Code -eq 0) {
        $state.Branch = "$($r.Lines[0])"
    }
    $r = Invoke-Tool 'git' @('cat-file', '-e', "$($target.Commit):vbkb_setup.ps1")
    if ($r.Code -ne 0) {
        Exit-WithMessage "${stop}the target ($($target.Name)) has no vbkb_setup.ps1." 1
    }
    $r = Invoke-Tool 'git' @('show', "$($target.Commit):pyproject.toml")
    if ($r.Code -ne 0) {
        Exit-WithMessage ($stop + (Get-ToolError 'git show pyproject.toml' $r)) 1
    }
    $newTable = Get-ExtraTable $r.Lines
    $oldTable = Get-ExtraTable (Read-TextFile (Join-Path $CodeDir 'pyproject.toml'))
    $found = @(Get-InstalledExtra $oldTable)
    $wanted = $found
    if ($ExtraNames.Count -gt 0) {
        $wanted = @($ExtraNames | ForEach-Object { Get-PlainName $_ } | Select-Object -Unique)
        $unknown = @($wanted | Where-Object {
                -not $oldTable.ContainsKey($_) -and -not $newTable.ContainsKey($_) })
        if ($unknown.Count -gt 0) {
            Exit-WithMessage "${stop}unknown extra: $($unknown -join ', ')." 1
        }
    }
    $extras = @($wanted | Where-Object { $newTable.ContainsKey($_) })
    $gone = @($wanted | Where-Object { -not $newTable.ContainsKey($_) })
    # Not the given ones: one of them may be what fails.
    $state.OldExtras = $found

    $present = @(Get-PresentTask)
    $state.Tasks = @($present | Where-Object { $_.Own })
    $areas = @(Get-OwnArea $present)
    if ($areas.Count -eq 0) {
        $areas = @('')
    }
    $foreign = @($present | Where-Object { -not $_.Own -and
                ($areas -contains $_.Area -or ($_.Kind -and -not $_.Kind.PerArea)) } |
            ForEach-Object { $_.Name })
    if ($foreign.Count -gt 0) {
        Exit-WithMessage ("${stop}these tasks belong to another code folder and the setup would " +
            "replace them: $($foreign -join ', '). If this folder is to take over, first run -Setup.") 1
    }
    if ($areas.Count -gt 1 -and ($Config -or $ReconcileGiven)) {
        Exit-WithMessage ("${stop}several areas are set up; -Config and -ReconcileAt would apply to " +
            'all of them. The time of one area: -Setup -Area NAME; its config: first -Remove.') 1
    }
    # The setup sets the tasks up anew, area by area: config and time as in the present ones,
    # unless given.
    $state.Setups = @()
    foreach ($areaName in $areas) {
        $oldConfig = Get-AreaConfig $present $areaName
        $configFile = $Config
        if (-not $configFile) {
            $configFile = $oldConfig
        }
        $time = $ReconcileAt
        foreach ($task in $state.Tasks) {
            if (-not $ReconcileGiven -and $task.Kind.Name -eq 'reconcile' -and
                $task.Area -eq $areaName -and $task.Time) {
                $time = $task.Time
            }
        }
        $setupArgs = @('-Setup', '-ReconcileAt', $time)
        $removeArgs = @('-Remove')
        $label = ''
        if ($areaName) {
            $setupArgs += @('-Area', $areaName)
            $removeArgs += @('-Area', $areaName)
            $label = " (area $areaName)"
        }
        # By hand it goes back to the old state, so with the config of the present tasks: a setup
        # refuses another one. If the new setup may have given them its config, they go first.
        $oldArgs = $setupArgs
        if ($oldConfig) {
            $oldArgs += @('-Config', (Format-Quoted $oldConfig))
        }
        if ($configFile) {
            $setupArgs += @('-Config', (Format-Quoted $configFile))
        }
        $state.Setups += @{ Area = $areaName; Label = $label; Config = $configFile
            Args = $setupArgs; OldArgs = $oldArgs; RemoveArgs = $removeArgs
            Changed = $configFile -ne $oldConfig }
    }
    # The setup would end with an error and the update go back again. A config that is not readable
    # stops nothing here: the update may be the repair.
    foreach ($entry in $state.Setups) {
        $check = Test-Locations $entry.Config
        if ($check.Readable -and $check.Messages.Count -gt 0) {
            Exit-WithMessage ($stop + ($check.Messages -join "`n") + $entry.Label) 1
        }
    }
    $syncArgs = @(Get-SyncArgument $extras)
    $extraText = 'none'
    if ($extras.Count -gt 0) {
        $extraText = $extras -join ', '
    }
    $from = $state.Head
    if ($state.Branch) {
        $from += " (branch $($state.Branch))"
    }
    if ($state.Renew -and $DryRun) {
        Write-Output "Already on the target ($($target.Name)): the code stays, setup would be renewed."
    } elseif ($state.Renew) {
        Write-Output "Already on the target ($($target.Name)): the code stays, setup renewed."
    }
    Write-Output "From:   $from"
    Write-Output "Target: $($target.Name)"
    Write-Output "Extras: $extraText"
    if ($gone.Count -gt 0) {
        Write-Output "Extra no longer there in the target, left out: $($gone -join ', ')"
    }
    if ($DryRun) {
        $names = @($state.Tasks | Where-Object { $_.On -or $_.Running } | ForEach-Object { $_.Name })
        $steps = @("stop the tasks ($($names -join ', ')) and wait until vbkb has ended")
        $which = ''
        if (-not $state.Renew) {
            $steps += "git checkout --detach $($target.Commit)"
            $which = ' (the new script)'
        }
        if ($state.Sync) {
            $steps += "uv $($syncArgs -join ' ')"
        }
        foreach ($entry in $state.Setups) {
            $steps += "vbkb_setup.ps1 $($entry.Args -join ' ')$which"
        }
        $steps += 'start the tasks'
        Write-Output 'Steps:'
        for ($i = 0; $i -lt $steps.Count; $i++) {
            Write-Output "  $($i + 1). $($steps[$i])"
        }
        Exit-WithMessage 'Trial: nothing changed.' 0
    }

    $state.WorkDirs = @()
    foreach ($entry in $state.Setups) {
        $workDir = Get-Value 'machine.work_dir' $entry.Config
        if ($workDir.Code -eq 0) {
            $state.WorkDirs += $workDir.Value
        } else {
            Write-Output ("Work folder not readable$($entry.Label), its locks are not checked: " +
                $workDir.Error)
        }
    }
    try {
        # For Restore-OldState; loaded before, the way back needs it at once.
        Import-ConsoleCall
        $state.Console = $true
    } catch {
        $state.Console = $false
    }
    Write-Output 'Stopping the tasks; please do not interrupt from here on ...'
    # A Ctrl+C runs only the finally, never the catch: then the reason is still the first one.
    $reason = 'interrupted'
    try {
        try {
            # Before the stop: a program whose starter is gone would no longer be recognized.
            [void]@(Get-VbkbProcess $state.WorkDirs $state.Seen)
            try {
                Stop-VbkbTask
            } catch {
                throw "stopping the tasks failed: $($_.Exception.Message)"
            }
            $left = @(Wait-VbkbEnd $state.WorkDirs $state.Seen)
            if ($left.Count -gt 0) {
                throw ("vbkb still runs after $WaitSeconds s: $($left -join ', '). End it (Task " +
                    'Manager), then repeat.')
            }
            $state.Switched = $true
            if (-not $state.Renew) {
                $r = Invoke-Tool 'git' @('checkout', '--quiet', '--detach', $target.Commit, '--')
                if ($r.Code -ne 0) {
                    throw (Get-ToolError 'git checkout' $r)
                }
            }
            if ($state.Sync) {
                Write-Output "uv $($syncArgs -join ' ') ..."
                $r = Invoke-Tool 'uv' $syncArgs
                if ($r.Code -ne 0) {
                    throw (Get-ToolError "uv $($syncArgs -join ' ')" $r)
                }
            }
            # A process of its own: this one still runs the old script. The new one leaves the
            # tasks switched off (Register-VbkbTask), they start at the end.
            $state.SetupBegun = $true
            $env:VBKB_SETUP_HOLD = '1'
            foreach ($entry in $state.Setups) {
                $setupLine = '-NoProfile -ExecutionPolicy Bypass -File ' +
                    (Format-Quoted $PSCommandPath) + ' ' + ($entry.Args -join ' ')
                $process = Start-Process -FilePath 'powershell.exe' -ArgumentList $setupLine `
                    -WorkingDirectory $CodeDir -NoNewWindow -PassThru
                # Without a hold on the handle there is no exit code. Not -Wait: a Ctrl+C would end
                # that at once, and the way back would run beside a setup that is still ending.
                [void]$process.Handle
                $process.WaitForExit()
                if ($process.ExitCode -ne 0) {
                    throw ("the setup of the new state$($entry.Label) ended with exit code " +
                        "$($process.ExitCode) (see above)")
                }
            }
            $env:VBKB_SETUP_HOLD = $null
            # A check that was off counts as new here and is switched on (see $Kinds).
            Start-VbkbTask @($state.Tasks | Where-Object { $_.On -or -not $_.Kind.Check })
            $reason = ''
        } catch {
            $reason = $_.Exception.Message
        }
    } finally {
        if ($reason) {
            Restore-OldState $state $reason
        }
    }
    if ($state.Renew) {
        Exit-WithMessage ("Setup renewed, the code was already at $($target.Name). Then vbkb " +
            "check.$(Get-OffHint)") 0
    }
    Exit-WithMessage "Updated to $($target.Name). Then vbkb check.$(Get-OffHint)" 0
}


# --- Choice of the action ------------------------------------------------------------------------

$count = 0
foreach ($chosen in @([bool]$Setup, [bool]$Remove, [bool]$Reset, [bool]$Run, [bool]$Update,
        [bool]$EndConsole)) {
    if ($chosen) {
        $count += 1
    }
}
if ($count -gt 1) {
    Exit-WithMessage ('Wrong call: only one action at a time ' +
        '(-Setup, -Remove, -Reset, -Run, -Update).') 2
}
if ($DryRun -and -not ($Setup -or $Remove -or $Update)) {
    Exit-WithMessage 'Wrong call: -DryRun goes only with -Setup, -Remove or -Update.' 2
}
if ($Rest -and -not $Extra) {
    Exit-WithMessage "Wrong call: unknown argument $($Rest[0])." 2
}
if ($Area -and $Update) {
    Exit-WithMessage 'Wrong call: -Update takes every area; -Area does not go with it.' 2
}
if ($Run -and @($Kinds | ForEach-Object { $_.Run }) -notcontains $Run) {
    $names = @($Kinds | ForEach-Object { $_.Run } | Select-Object -Unique)
    Exit-WithMessage "Wrong call: -Run needs one of $($names -join ', '), not $Run." 2
}
if (($Commit -or $ExtraNames.Count -gt 0) -and -not $Update) {
    Exit-WithMessage 'Wrong call: -Commit and -Extra go only with -Update.' 2
}
if ($Commit -and $Commit -notmatch '^[0-9a-fA-F]{7,64}$') {
    Exit-WithMessage "Wrong call: -Commit needs the number of a commit (at least 7 digits), not $Commit." 2
}
foreach ($name in $ExtraNames) {
    if ($name -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*$') {
        Exit-WithMessage "Wrong call: -Extra needs the name of an extra, not $name." 2
    }
}

if ($EndConsole) {
    Send-ConsoleEnd
} elseif ($Run) {
    Start-Program
} elseif ($Reset) {
    Invoke-Reset
} elseif ($Remove) {
    Invoke-Remove
} elseif ($Update) {
    Invoke-Update
} else {
    Invoke-Setup
}
