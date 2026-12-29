"""Setup path `vbkb_setup.ps1`: dry run of the tasks, check of the locations, start, reset.

The script lies next to `vbkb.cmd` and is not Python. It is tested as a real PowerShell process,
always behind the test bench `_Bench`: stand-ins take the place of the Task Scheduler and of the
power options, no test reaches the real ones, not even to read. Plus the guard: no Python module
sets up the Task Scheduler, queries it or presupposes it.
"""

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import cli
from vbkb.base import locks, log
from vbkb.flows import run, service
from vbkb.rules import time_rule
from vbkb.tasks import docs as docs_task

CODE_FOLDER = Path(__file__).resolve().parent.parent
SCRIPT = CODE_FOLDER / "vbkb_setup.ps1"
NAMES = ("vbkb-service", "vbkb-ai", "vbkb-reconcile")
# Names up to 0.8.0; -Setup and -Remove take tasks of these names out.
OLD_NAMES = ("Wissensdatenbank Dauerbetrieb", "Wissensdatenbank KI", "Wissensdatenbank Abgleich")

only_windows = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell and Task Scheduler")


def _environment(**extra: str) -> dict[str, str]:
    # Without PSModulePath: started from PowerShell 7 (as on the GitHub runner), Windows
    # PowerShell would inherit its module paths and miss its own commands.
    environment = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("PYTHONPATH", "VIRTUAL_ENV", "PSMODULEPATH", log.LOG_FILE_VARIABLE)
    }
    environment.update(extra)
    return environment


@pytest.fixture
def location(tmp_path):
    return test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai": {"connector": "claude", "quota": "brake"}},
        example=False,
    )


# --- Test bench: no run reaches the real Task Scheduler or the power options ---------------------

# Every run of the script goes through this file, in the same PowerShell process. It takes three
# precautions:
# 1. PowerShell loads no module by itself any more. A command without a stand-in is then unknown,
#    never the real one; and no module loaded later puts its commands over the stand-ins.
# 2. Before the start, every command the script text names is looked up. Each must be harmless,
#    a function of the script itself or a stand-in; otherwise the bench ends with 97 and the
#    script does not start.
# 3. What the script starts as a further PowerShell process runs through this file again.
# The tasks live in a JSON file, every change of them is noted in STAND_IN_LOG.
BENCH = r"""
$ErrorActionPreference = 'Stop'
Import-Module Microsoft.PowerShell.Management, Microsoft.PowerShell.Utility, CimCmdlets
$global:PSModuleAutoLoadingPreference = 'None'
$global:BenchFile = $PSCommandPath

function global:Read-Bench {
    $global:Tasks = [ordered]@{}
    $read = Get-Content -LiteralPath $env:STAND_IN_TASKS -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($t in $read) {
        if ($t) { $global:Tasks[$t.TaskName] = $t }
    }
}
function global:Save-Bench([string]$Line) {
    Add-Content -LiteralPath $env:STAND_IN_LOG -Value $Line -Encoding ascii
    ConvertTo-Json -Depth 6 -InputObject @($global:Tasks.Values) |
        Set-Content -LiteralPath $env:STAND_IN_TASKS -Encoding UTF8
}
function global:Get-ScheduledTask {
    [CmdletBinding()] param([string[]]$TaskName)
    Read-Bench
    foreach ($n in $TaskName) { if ($global:Tasks.Contains($n)) { $global:Tasks[$n] } }
}
function global:Export-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath)
    Read-Bench
    ConvertTo-Json -Depth 6 -Compress -InputObject $global:Tasks[$TaskName]
}
function global:Disable-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath)
    Read-Bench
    $global:Tasks[$TaskName].State = 'Disabled'
    Save-Bench "disable $TaskName"
}
function global:Enable-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath)
    Read-Bench
    $global:Tasks[$TaskName].State = 'Ready'
    Save-Bench "enable $TaskName"
}
function global:Stop-ScheduledTask {
    # Only the first process of the task ends: the worst case of the real command.
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath)
    Read-Bench
    Save-Bench "stop $TaskName"
    if ($TaskName -eq 'vbkb-service' -and $env:STAND_IN_CONHOST) {
        Stop-Process -Id $env:STAND_IN_CONHOST -Force
    }
}
function global:Start-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath)
    Read-Bench
    if ($global:Tasks[$TaskName].State -eq 'Disabled') { throw "$TaskName is disabled" }
    $global:Tasks[$TaskName].State = 'Running'
    Save-Bench "start $TaskName"
}
function global:Unregister-ScheduledTask {
    [CmdletBinding()] param([string]$TaskName, [string]$TaskPath, [switch]$Confirm)
    Read-Bench
    $global:Tasks.Remove($TaskName)
    Save-Bench "unregister $TaskName"
}
function global:New-ScheduledTaskAction {
    [CmdletBinding()] param([string]$Execute, [string]$Argument, [string]$WorkingDirectory)
    [pscustomobject]@{ Execute = $Execute; Arguments = $Argument
        WorkingDirectory = $WorkingDirectory }
}
function global:New-ScheduledTaskTrigger {
    [CmdletBinding()]
    param([switch]$AtLogOn, [string]$User, [switch]$Once, [switch]$Daily, [switch]$Weekly,
        [DayOfWeek[]]$DaysOfWeek, $At, $RepetitionInterval)
    [pscustomobject]@{ StartBoundary = ''; Weekly = [bool]$Weekly
        DaysOfWeek = @($DaysOfWeek | ForEach-Object { "$_" }) }
}
function global:New-ScheduledTaskSettingsSet {
    [CmdletBinding()]
    param([switch]$Disable, [switch]$WakeToRun, $MultipleInstances, $ExecutionTimeLimit,
        [switch]$AllowStartIfOnBatteries, [switch]$DontStopIfGoingOnBatteries,
        [switch]$StartWhenAvailable)
    [pscustomobject]@{ Enabled = -not $Disable }
}
function global:New-ScheduledTaskPrincipal {
    [CmdletBinding()] param([string]$UserId, [string]$LogonType, [string]$RunLevel)
    [pscustomobject]@{ UserId = $UserId }
}
function global:Register-ScheduledTask {
    [CmdletBinding()]
    param([string]$TaskName, [string]$TaskPath, [string]$Xml, $Action, $Trigger, $Settings,
        $Principal, [switch]$Force)
    Read-Bench
    if ($Xml) {
        $task = $Xml | ConvertFrom-Json
        if ($task.State -eq 'Running') { $task.State = 'Ready' }
        $global:Tasks[$TaskName] = $task
        Save-Bench "restore $TaskName"
        return
    }
    $global:Tasks[$TaskName] = [pscustomobject]@{ TaskName = $TaskName; TaskPath = '\'
        State = $(if ($Settings.Enabled) { 'Ready' } else { 'Disabled' })
        Actions = @($Action); Triggers = @($Trigger) }
    Save-Bench "register $TaskName enabled=$($Settings.Enabled)"
}
function global:Start-Process {
    [CmdletBinding()]
    param([string]$FilePath, [string[]]$ArgumentList, [string]$WorkingDirectory,
        [string]$WindowStyle, [switch]$NoNewWindow, [switch]$Wait, [switch]$PassThru)
    $text = $ArgumentList -join ' '
    if ($FilePath -eq 'powershell.exe') {
        $mark = ' -File "'
        if (-not $text.Contains($mark)) { throw "The bench does not start: $text" }
        $PSBoundParameters['ArgumentList'] =
            $text.Replace($mark, " -File `"$global:BenchFile`" `"")
    } elseif ((Split-Path -Leaf $FilePath) -ne 'vbkb.cmd' -and
        -not ($FilePath -eq $env:ComSpec -and
            $text -match '^/d /s /c ""[^"]*\\vbkb\.cmd" ')) {
        throw "The bench does not start: $FilePath $text"
    }
    Microsoft.PowerShell.Management\Start-Process @PSBoundParameters
}

# Neither the Task Scheduler nor the power options can be reached with these. A new command in the
# script that is not here and has no stand-in stops the bench: decide which of the two it needs.
$harmless = @(
    'Add-Content', 'Add-Type', 'ConvertFrom-Json', 'Copy-Item', 'ForEach-Object', 'Get-ChildItem',
    'Get-CimInstance', 'Get-Command', 'Get-Content', 'Get-Date', 'Get-Location', 'Get-Process',
    'Get-PSDrive', 'Join-Path', 'New-Item', 'New-Object', 'New-TemporaryFile', 'New-TimeSpan',
    'Out-Null', 'Pop-Location', 'Push-Location', 'Remove-Item', 'Rename-Item', 'Select-Object',
    'Sort-Object', 'Split-Path', 'Start-Sleep', 'Test-Path', 'Where-Object', 'Write-Output', 'git')
$harmlessTypes = @('Console', 'Convert', 'Globalization.CultureInfo', 'int', 'IntPtr', 'IO.File',
    'math', 'regex', 'string', 'VbkbSetup.Console')
# As a cast or for a parameter: only plain values, never a way to a class of the system.
$harmlessCasts = @('bool', 'int', 'long', 'string', 'string[]', 'switch', 'void')
# Every method the script calls. Kill, Start, Create and the like are not here on purpose.
$harmlessMethods = @('Abs', 'AttachConsole', 'Contains', 'ContainsKey', 'Dispose', 'FreeConsole',
    'GenerateConsoleCtrlEvent', 'Matches', 'Min', 'Open', 'PadLeft', 'ReadByte', 'ReadToEnd',
    'Seek', 'SetConsoleCtrlHandler', 'Split', 'StartsWith', 'Substring', 'ToInt32',
    'ToLowerInvariant', 'ToString', 'Trim', 'TrimEnd', 'WaitForExit', 'WriteLine')
# The one Add-Type of the script, line by line: only the console calls of Windows.
$consoleCall = 'Add-Type -Namespace VbkbSetup -Name Console -MemberDefinition '
$consoleLines = @('FreeConsole()', 'AttachConsole(uint process)',
    'SetConsoleCtrlHandler(IntPtr handler, bool add)',
    'GenerateConsoleCtrlEvent(uint kind, uint group)') |
    ForEach-Object { '[DllImport("kernel32.dll")] public static extern bool ' + $_ + ';' }

function Get-BenchProblem([string]$File) {
    $tokens = $null
    $errors = $null
    $ast = [Management.Automation.Language.Parser]::ParseFile($File, [ref]$tokens, [ref]$errors)
    foreach ($e in $errors) { "not readable: $e" }
    # Not commands, but they could load a module or put something over a stand-in as well.
    if ($ast.ScriptRequirements) {
        foreach ($module in $ast.ScriptRequirements.RequiredModules) {
            "module required: $($module.Name)"
        }
    }
    $values = $ast.FindAll({
            $args[0] -is [Management.Automation.Language.VariableExpressionAst] -or
            $args[0] -is [Management.Automation.Language.StringConstantExpressionAst] -or
            $args[0] -is [Management.Automation.Language.ExpandableStringExpressionAst] }, $true)
    foreach ($value in $values) {
        $text = $value.Extent.Text
        if ($text -match 'PSModuleAutoLoadingPreference') { "module loading: $text" }
        if ($text -match '\b(function|alias|variable):') { "drive not allowed: $text" }
    }
    $own = @($ast.FindAll({ $args[0] -is [Management.Automation.Language.FunctionDefinitionAst] },
            $true) | ForEach-Object { $_.Name })
    $names = @()
    $calls = $ast.FindAll({ $args[0] -is [Management.Automation.Language.CommandAst] }, $true)
    foreach ($call in $calls) {
        $text = $call.Extent.Text
        $name = $call.GetCommandName()
        if (-not $name) {
            # Only the one call of a program by a variable; its names come from Invoke-Tool.
            if ($text -notlike '& $Program @Arguments*') { "command not fixed: $text" }
            continue
        }
        if ($name -eq 'Invoke-Tool') {
            $program = $call.CommandElements[1]
            if ($program -isnot [Management.Automation.Language.StringConstantExpressionAst]) {
                "program not fixed: $text"
                continue
            }
            $name = $program.Value
        }
        if ($name -eq 'New-Object' -and $text -notlike 'New-Object IO.StreamReader(*') {
            "object not known: $text"
        }
        if ($name -eq 'Get-CimInstance' -and $text -notlike 'Get-CimInstance Win32_Process *') {
            "class not known: $text"
        }
        if ($name -eq 'Add-Type') {
            $definition = $call.CommandElements[-1]
            if (-not $text.StartsWith($consoleCall) -or $call.CommandElements.Count -ne 7 -or
                $definition -isnot [Management.Automation.Language.StringConstantExpressionAst]) {
                "definition not known: $text"
            } else {
                foreach ($part in ($definition.Value -split '\r?\n')) {
                    if ($consoleLines -cnotcontains $part) { "definition not known: $part" }
                }
            }
        }
        # With a name instead of a block it calls the method of this name.
        if ($name -eq 'ForEach-Object' -and $call.CommandElements[1] -isnot
            [Management.Automation.Language.ScriptBlockExpressionAst]) {
            "not a script block: $text"
        }
        $names += $name
    }
    foreach ($name in ($names | Sort-Object -Unique)) {
        if ($own -contains $name -or $harmless -contains $name) { continue }
        $found = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        $is = $found -and $name -ne $env:STAND_IN_MISSING -and (
            ($found.CommandType -eq 'Function' -and
                $found.ScriptBlock.File -eq $global:BenchFile) -or
            ($found.CommandType -eq 'Application' -and
                (Split-Path -Parent $found.Source) -eq $env:STAND_IN_BIN))
        if (-not $is) {
            "no stand-in: $name"
        } elseif ($env:STAND_IN_CHECK_ONLY) {
            [Console]::Out.WriteLine("stand-in: $name")
        }
    }
    $types = $ast.FindAll(
        { $args[0] -is [Management.Automation.Language.TypeExpressionAst] }, $true)
    foreach ($type in $types) {
        if ($harmlessTypes -notcontains $type.TypeName.FullName) {
            "type not known: $($type.TypeName.FullName)"
        }
    }
    $casts = $ast.FindAll(
        { $args[0] -is [Management.Automation.Language.TypeConstraintAst] }, $true)
    foreach ($type in $casts) {
        if ($harmlessCasts -notcontains $type.TypeName.FullName) {
            "type not known: $($type.TypeName.FullName)"
        }
    }
    $operations = $ast.FindAll(
        { $args[0] -is [Management.Automation.Language.BinaryExpressionAst] }, $true)
    foreach ($operation in $operations) {
        if ($operation.Operator -eq 'As') { "type not fixed: $($operation.Extent.Text)" }
    }
    $methods = $ast.FindAll(
        { $args[0] -is [Management.Automation.Language.InvokeMemberExpressionAst] }, $true)
    foreach ($method in $methods) {
        if ($method.Member -isnot [Management.Automation.Language.StringConstantExpressionAst] -or
            $harmlessMethods -notcontains $method.Member.Value) {
            "method not known: $($method.Member.Extent.Text)"
        }
    }
}

$script = $args[0]
$problems = @(Get-BenchProblem $script)
if ($problems.Count -gt 0) {
    [Console]::Error.WriteLine("Bench: script not started`n" + ($problems -join "`n"))
    exit 97
}
if ($env:STAND_IN_CHECK_ONLY) { exit 0 }

$line = "& '" + $script.Replace("'", "''") + "'"
foreach ($a in @($args | Select-Object -Skip 1)) {
    if ($a -match '^-[A-Z]') { $line += " $a" } else { $line += " '" + $a.Replace("'", "''") + "'" }
}
$global:LASTEXITCODE = 0
try {
    Invoke-Expression $line
} catch {
    [Console]::Error.WriteLine("$_")
    exit 1
}
exit $LASTEXITCODE
"""

# Stands for powercfg, which the script only reads: it notes every call and answers with the
# reading of the wake timers (`STAND_IN_RTC_AC`, `STAND_IN_RTC_DC`, hexadecimal) and the sleep
# states (`STAND_IN_S0` set: Modern Standby); `STAND_IN_POWER_CODE` makes it fail.
POWER_STAND_IN = """\
@echo off
echo %*>>"%POWER_LOG%"
if defined STAND_IN_POWER_CODE exit /b %STAND_IN_POWER_CODE%
if /i "%~1"=="/query" goto query
if /i "%~1"=="/a" goto states
echo There are no active wake timers in the system.
exit /b 0
:query
echo     GUID Alias: RTCWAKE
echo       Possible Setting Index: 000
echo       Possible Setting Friendly Name: Disable
echo     Current AC Power Setting Index: 0x%STAND_IN_RTC_AC%
echo     Current DC Power Setting Index: 0x%STAND_IN_RTC_DC%
exit /b 0
:states
echo The following sleep states are available on this system:
if defined STAND_IN_S0 echo     Standby (S0 Low Power Idle) Network Connected
if not defined STAND_IN_S0 echo     Standby (S3)
echo     Hibernate
echo.
echo The following sleep states are not available on this system:
if defined STAND_IN_S0 echo     Standby (S3)
if not defined STAND_IN_S0 echo     Standby (S0 Low Power Idle)
exit /b 0
"""


def _task(name: str, state: str, code: Path = CODE_FOLDER) -> dict:
    """A task as the stand-in of the Task Scheduler knows it."""
    return {
        "TaskName": name,
        "TaskPath": "\\",
        "State": state,
        "Actions": [
            {
                "Arguments": f'-File "{code / SCRIPT.name}" -Run X '
                '-Config "C:\\my place\\config.json"',
                "WorkingDirectory": "",
            }
        ],
        "Triggers": [{"StartBoundary": "2026-01-01T03:15:00"}],
    }


class _Bench:
    """The stand-ins of one test and the only way in which the tests start the script."""

    def __init__(self, folder: Path) -> None:
        self.bin = folder / "bin"
        self.bin.mkdir()
        self.file = folder / "bench.ps1"
        self.file.write_text(BENCH, encoding="ascii")
        self.log = folder / "changes.log"
        self.tasks_file = folder / "tasks.json"
        self.power_log = folder / "power.log"
        self.write_tasks([])
        self.program("powercfg", POWER_STAND_IN)
        # `vbkb.cmd` looks for a Python with the real one when there is no .venv.
        real = shutil.which("uv")
        search = f'if /i "%~1"=="python" "{real}" %*\n' if real else ""
        self.program("uv", f'@echo off\n{search}if /i not "%~1"=="python" exit /b 1\n')

    def program(self, name: str, text: str) -> None:
        (self.bin / f"{name}.cmd").write_bytes(text.replace("\n", "\r\n").encode("utf-8"))

    def write_tasks(self, tasks: list[dict]) -> None:
        self.tasks_file.write_text(json.dumps(tasks), encoding="utf-8")

    def states(self) -> dict[str, str]:
        tasks = json.loads(self.tasks_file.read_text(encoding="utf-8-sig"))
        return {task["TaskName"]: task["State"] for task in tasks}

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="ascii").splitlines() if self.log.exists() else []

    def environment(self, **extra: str) -> dict[str, str]:
        own = {
            "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
            "STAND_IN_BIN": str(self.bin),
            "STAND_IN_LOG": str(self.log),
            "STAND_IN_TASKS": str(self.tasks_file),
            "POWER_LOG": str(self.power_log),
        }
        return _environment(**(own | extra))

    def call(self, script: Path, *arguments: str) -> list[str]:
        return [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self.file),
            str(script),
            *arguments,
        ]

    def run(self, script: Path, *arguments: str, cwd: Path = CODE_FOLDER, **extra: str):
        return subprocess.run(
            self.call(script, *arguments),
            cwd=cwd,
            env=self.environment(**extra),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )


@pytest.fixture
def bench(tmp_path) -> _Bench:
    folder = tmp_path / "bench"
    folder.mkdir()
    return _Bench(folder)


def _script(*arguments: str, script: Path = SCRIPT, tasks: tuple[dict, ...] = (), **extra: str):
    """A run that must not change any task; what it wants to change is noted by the stand-ins."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        bench = _Bench(Path(folder))
        bench.write_tasks(list(tasks))
        result = bench.run(script, *arguments, **extra)
        assert bench.calls() == [], _output(result)
    return result


def _output(result) -> str:
    return result.stdout + result.stderr


@only_windows
@pytest.mark.parametrize(
    ("line", "problem"),
    [
        ("New-PretendTask -Name x", "no stand-in: New-PretendTask"),
        ("pretend-program.exe /change", "no stand-in: pretend-program.exe"),
        ("& 'C:\\pretend\\program.exe' /change", "no stand-in: C:\\pretend\\program.exe"),
        ("& $anything", "command not fixed: & $anything"),
        ("Invoke-Tool $anything @('x')", "program not fixed"),
        ("Invoke-Tool 'pretend' @('x')", "no stand-in: pretend"),
        ("Invoke-Expression 'pretend'", "no stand-in: Invoke-Expression"),
        ("Import-Module Pretend", "no stand-in: Import-Module"),
        ("New-Object -ComObject Pretend.Service", "object not known"),
        ("Get-CimInstance -Namespace pretend -ClassName Pretend", "class not known"),
        ("[Pretend.Process]::Start('x')", "type not known: Pretend.Process"),
        ("[wmiclass]'pretend'", "type not known: wmiclass"),
        ("[type]'Pretend.Process'", "type not known: type"),
        ("'pretend' -as 'wmiclass'", "type not fixed"),
        ("(Get-Process -Id 0).Kill()", "method not known: Kill"),
        ("$x = 'Kill'; (Get-Process -Id 0).$x()", "method not known: $x"),
        ("Get-Process -Id 0 | ForEach-Object Kill", "not a script block"),
        (
            "Add-Type -Namespace VbkbSetup -Name Console -MemberDefinition @'\n"
            'public static void Go() { Pretend.Process.Start("x"); }\n'
            "'@",
            "definition not known: public static void Go()",
        ),
        ("Add-Type -Path pretend.dll", "definition not known: Add-Type -Path pretend.dll"),
        ("if ($false) { function Deep { New-PretendTask } }", "no stand-in: New-PretendTask"),
        ("#Requires -Modules Pretend", "module required: Pretend"),
        ("$PSModuleAutoLoadingPreference = 'All'", "module loading: $PSModule"),
        ("$global:PSModuleAutoLoadingPreference = 'All'", "module loading: $global:PSModule"),
        ("Set-Content function:Get-Pretend 'x'", "drive not allowed: function:Get-Pretend"),
        ("Copy-Item -Path:function:Get-Pretend x", "drive not allowed: function:Get-Pretend"),
        ("$path = 'function:Get-Pretend'", "drive not allowed: 'function:Get-Pretend'"),
        ('New-Item "Function:\\$x" -Value x', "drive not allowed: "),
        ("Copy-Item 'x' Alias:Get-Pretend", "drive not allowed: Alias:Get-Pretend"),
        ("$function:Pretend = 'x'", "drive not allowed: $function:Pretend"),
    ],
)
def test_the_bench_does_not_start_a_script_without_a_stand_in(bench, tmp_path, line, problem):
    """Shown with commands that do not exist: nothing real could be touched even if the bench
    failed. The first line of the script would leave a mark; it does not come that far."""
    mark = tmp_path / "mark"
    script = tmp_path / "pretend.ps1"
    script.write_text(f"Add-Content -LiteralPath '{mark}' -Value x\n{line}\n", encoding="ascii")

    result = bench.run(script)

    assert result.returncode == 97, _output(result)
    assert problem in result.stderr
    assert not mark.exists()


@only_windows
def test_the_bench_loads_no_module_by_itself(bench, tmp_path):
    """A module loaded by itself would put its commands over the stand-ins, and a test would reach
    the real task scheduler. Here with a module made for the test, on the module path."""
    module = tmp_path / "modules" / "Pretend"
    module.mkdir(parents=True)
    (module / "Pretend.psm1").write_text("function Get-Pretend { 'x' }\n", encoding="ascii")
    script = tmp_path / "pretend.ps1"
    script.write_text(
        "$found = @(Get-Command Get-Pretend -ErrorAction SilentlyContinue)\n"
        'Write-Output "found: $($found.Count)"\n',
        encoding="ascii",
    )

    system = Path(os.environ["SYSTEMROOT"], "System32", "WindowsPowerShell", "v1.0", "Modules")
    result = bench.run(script, PSModulePath=f"{tmp_path / 'modules'}{os.pathsep}{system}")

    assert result.returncode == 0, _output(result)
    assert "found: 0" in result.stdout


@only_windows
def test_the_bench_has_a_stand_in_for_everything_the_script_uses(bench):
    """Only looked up, the script does not start. The names come from its text."""
    text = SCRIPT.read_text(encoding="ascii").split("#>", 1)[1]
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    used = set(re.findall(r"\b[A-Z][a-z]+-ScheduledTask(?:[A-Z][A-Za-z]+)?\b", code))
    assert len(used) >= 10

    result = bench.run(SCRIPT, STAND_IN_CHECK_ONLY="1")

    assert result.returncode == 0, _output(result)
    found = set(re.findall(r"^stand-in: (.+?)\r?$", result.stdout, re.MULTILINE))
    assert found == used | {"powercfg", "uv", "Start-Process"}


@only_windows
@pytest.mark.parametrize(
    "name", ["Register-ScheduledTask", "New-ScheduledTaskAction", "Get-ScheduledTask", "powercfg"]
)
def test_the_bench_notices_a_missing_stand_in_of_the_script(bench, name):
    """Only looked up as well."""
    result = bench.run(SCRIPT, STAND_IN_CHECK_ONLY="1", STAND_IN_MISSING=name)

    assert result.returncode == 97, _output(result)
    assert f"no stand-in: {name}" in result.stderr


def test_no_test_starts_the_script_past_the_bench():
    """The script is started in one place, `_Bench.call`. Besides this file, only three tests
    name PowerShell: the one of the mail assistant, for `mail_setup.ps1`, always with a target of
    its own, the one of the skill for contradictions, for its script `hand_in.ps1`, which puts
    a file into the inbox of the test, and the one of the navigation skill, for `new_files.ps1`,
    which only reads.
    """
    program = re.compile(
        r"""["'](?:[^"'\n]*[\\/])?(?:powershell|pwsh)(?:\.exe)?["']""", re.IGNORECASE
    )
    files = sorted((CODE_FOLDER / "tests").rglob("*.py"))
    hits = {file.name: len(program.findall(file.read_text(encoding="utf-8"))) for file in files}
    # Here: the call itself, the comparison within the bench and one in a test of the script text.
    assert {name: number for name, number in hits.items() if number} == {
        Path(__file__).name: 3,
        "test_findings_skill.py": 1,
        "test_mail_setup.py": 1,
        "test_navigation_skill.py": 1,
    }


# --- The script itself --------------------------------------------------------------------------


def test_script_lies_next_to_vbkb_cmd_and_is_pure_ascii():
    """Windows PowerShell reads a script without a byte mark as ANSI: umlauts in it would be
    garbled. The script therefore writes ae, oe, ue like `vbkb.cmd`."""
    assert SCRIPT.parent == (CODE_FOLDER / "vbkb.cmd").parent
    raw = SCRIPT.read_bytes()
    assert raw.isascii()
    assert not raw.startswith(b"\xef\xbb\xbf")


def test_linux_script_lies_next_to_vbkb_sh_with_lf():
    """Under Linux `vbkb_setup.sh` takes the part of the script, next to `vbkb.sh`: bash, line ends
    LF (on both systems, `.gitattributes`), ASCII like its Windows sibling; it names neither
    Python nor the AI."""
    linux = CODE_FOLDER / "vbkb_setup.sh"
    assert linux.parent == (CODE_FOLDER / "vbkb.sh").parent
    raw = linux.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n")
    assert b"\r" not in raw
    assert raw.isascii()
    text = raw.decode("ascii").lower()
    assert "python" not in text
    assert "claude" not in text


def test_script_names_neither_python_nor_the_ai():
    """No Python in the setup path; it does not know the AI (only the connector)."""
    text = SCRIPT.read_text(encoding="ascii").lower()
    assert "python" not in text
    assert "claude" not in text


GERMAN_WORDS = re.compile(
    r"\b(?:Aufgaben?|nicht|nichts|Fertig|Startet|bisherige|Probe|Orte|Ordnung|geaendert|"
    r"angelegt|eingerichtet|herausgenommen|wuerde|taeglich|Gedaechtnis|Anpassung|Rueckgabe|"
    r"Zuruecksetzen|abgebrochen|Rechnertyp|liegt|Laufwerk|endete|warte|einrichtung|Aufruf|"
    r"falsch|Dauerbetrieb|Abgleich)\b",
    re.IGNORECASE,
)


def _string_literals(script: str) -> list[str]:
    """The string literals of the script, without the help block at the top."""
    code = script.split("#>", 1)[1]
    code = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("#"))
    return re.findall(r"'[^'\n]*'|\"(?:[^\"`\n]|`.)*\"", code)


def test_the_script_speaks_english():
    """The package is English: what the script shows, reports and logs carries no German word;
    only the task names up to 0.8.0 stay, so that the setup can take them out."""
    script = SCRIPT.read_text(encoding="ascii")
    hits = [
        literal
        for literal in _string_literals(script)
        if GERMAN_WORDS.search(literal) and literal.strip("'\"") not in OLD_NAMES
    ]
    assert hits == []
    assert not GERMAN_WORDS.search(script.split("#>", 1)[0])


def test_the_old_task_names_stand_in_one_place_and_are_taken_out():
    """An update from 0.8.0 would otherwise leave the old tasks next to the new ones: -Setup and
    -Remove take them out; the old names stand in exactly one place."""
    script = SCRIPT.read_text(encoding="ascii")
    for name in OLD_NAMES:
        assert script.count(f"'{name}'") == 1, name
    place = script.index(f"'{OLD_NAMES[0]}'")
    assert "names up to 0.8.0" in script[script.rfind("\n\n", 0, place) : place]
    for action in ("Invoke-Setup", "Invoke-Remove"):
        body = script.split(f"function {action} {{", 1)[1].split("\nfunction ", 1)[0]
        assert "Remove-OldTask" in body, action


@only_windows
def test_removal_as_dry_run_takes_no_old_task_out(location):
    """A trial only names old tasks that are present; it removes nothing."""
    result = _script("-Remove", "-DryRun", tasks=(_task(OLD_NAMES[1], "Ready"),))

    output = _output(result)
    assert result.returncode == 0, output
    assert "Old task taken out" not in output
    assert f"would take out (name up to 0.8.0): {OLD_NAMES[1]}" in output
    assert OLD_NAMES[0] not in output


def test_the_way_back_names_the_switches_of_the_script():
    """What `vbkb` names as the way back, the script understands."""
    text = cli.rel_path_back(Path("C:/a/Konfig/pipeline/anpassung.json"))
    switch = set(re.findall(r"(?<!\S)-([A-Z][A-Za-z]+)\b", text))
    assert switch == {"Reset", "MachineType"}
    script = SCRIPT.read_text("ascii")
    for name in switch:
        assert re.search(rf"\[\w+\]\${name}\b", script), name


# --- Display and dry run ---------------------------------------------------------------------


@only_windows
def test_without_switch_it_shows_the_three_tasks_and_changes_nothing(location):
    result = _script("-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert f'Task "{name}"' in output
    assert "at logon of" in output
    assert "then every 15 minutes" in output
    assert "daily at 04:30" in output
    assert "-Run Service" in output
    assert "-Run Ai" in output
    assert "-Run Reconcile" in output
    assert "vbkb.cmd service" in output
    assert "vbkb.cmd ai-run" in output
    assert "vbkb.cmd reconcile" in output
    assert "Locations fine" in output
    assert "nothing changed" in output
    assert list(location.memory.iterdir()) == []


@only_windows
def test_time_of_the_reconcile_is_selectable(location):
    result = _script("-Config", str(location.config), "-ReconcileAt", "03:15")

    assert result.returncode == 0, _output(result)
    assert "daily at 03:15" in _output(result)
    assert "04:30" not in _output(result)


@only_windows
def test_a_nonsensical_time_sets_nothing_up(location):
    result = _script("-Config", str(location.config), "-ReconcileAt", "25:00", "-Setup")

    assert result.returncode != 0
    assert list(location.memory.iterdir()) == []


@only_windows
def test_setup_as_dry_run_creates_no_task_but_the_docs(location):
    """Dry-run mode: the tasks only as text; everything else as with setup — afterwards the docs
    are in the memory."""
    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert f'Task "{name}"' in output
    assert "Trial: no task created" in output
    assert "Task created" not in output
    docs = location.memory / docs_task.FOLDER
    assert (docs / "LIESMICH.md").is_file()


@only_windows
def test_setup_as_dry_run_a_second_time_renews_the_docs(location):
    """The same script serves the package update: setting up once more replaces the docs
    completely."""
    assert _script("-Setup", "-DryRun", "-Config", str(location.config)).returncode == 0
    docs = location.memory / docs_task.FOLDER
    (docs / "old.md").write_text("alt\n", encoding="utf-8")

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    assert result.returncode == 0, _output(result)
    assert not (docs / "old.md").exists()
    assert (docs / "LIESMICH.md").is_file()


@only_windows
def test_removal_as_dry_run_names_the_three_and_removes_nothing(location):
    result = _script("-Remove", "-DryRun")

    output = _output(result)
    assert result.returncode == 0, output
    for name in NAMES:
        assert name in output
    assert f"would take out: {WAKE}" in output
    assert "Trial: nothing taken out" in output


# --- Wake task of the energy saving mode ----------------------------------------------------------

WAKE = "vbkb-wake"
WEEK = list(range(7))
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
WAKE_TRIGGER = re.compile(
    r"^ {12}(\d\d):00((?: (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun))+)\r?$", re.MULTILINE
)


def _wake_location(tmp_path, **times):
    return test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai": {"connector": "claude", "quota": "brake"}, "times": times},
        example=False,
    )


def _wake_block(output: str) -> str:
    """The display of the wake task, up to the next task or the end of its lines."""
    assert f'Task "{WAKE}"' in output, output
    return output.split(f'Task "{WAKE}"', 1)[1].split('Task "', 1)[0]


def _shown_plan(block: str) -> tuple[tuple[int, ...], ...]:
    """The wake hours per weekday from the triggers as displayed, one line per trigger."""
    triggers = [(int(hour), days.split()) for hour, days in WAKE_TRIGGER.findall(block)]
    hours = [hour for hour, _ in triggers]
    assert hours == sorted(set(hours)), "one trigger per time of day"
    return tuple(tuple(hour for hour, days in triggers if day in days) for day in WEEKDAYS)


def _rule_plan(times: dict) -> tuple[tuple[int, ...], ...]:
    """The wake hours per weekday according to the rule of the program."""
    return time_rule.wake_times(time_rule.wake_from(lambda key: times[key.split(".", 1)[1]]))


def _wake_settings(**changed) -> dict:
    """All settings of the wake plan in energy saving mode, `changed` replaces single ones."""
    return {
        "rest_days": WEEK,
        "holiday": [],
        "quiet_window_start": 22,
        "quiet_window_end": 4,
        "legacy_window_start": 22,
        "legacy_window_end": 6,
        "legacy_rest_days": [5, 6],
        "wake_window_start": 8,
        "wake_window_end": 20,
        "wake_every_h": 2,
        "wake_free_day_every_h": 2,
        "wake_night_every_h": 6,
        **changed,
    }


@only_windows
def test_no_wake_task_in_continuous_operation(location):
    """Continuous operation: no wake task, the program says why."""
    result = _script("-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    assert f'Task "{WAKE}"' not in output
    assert re.search(f'No wake task "{WAKE}"\\. .*times\\.rest_days', output), output
    assert "run the setup again" in output


@only_windows
def test_no_wake_task_if_never_waking(tmp_path):
    """Only all three distances at 0 mean never. A wake task that is present goes."""
    times = _wake_settings(wake_every_h=0, wake_free_day_every_h=0, wake_night_every_h=0)
    place = _wake_location(tmp_path, **times)

    result = _script(
        "-Setup", "-DryRun", "-Config", str(place.config), tasks=(_task(WAKE, "Ready"),)
    )

    output = _output(result)
    assert result.returncode == 0, output
    assert f'Task "{WAKE}"' not in output
    assert re.search(f'No wake task "{WAKE}"\\. .*times\\.wake_every_h', output), output
    assert f"would take out: {WAKE}" in output


@only_windows
@pytest.mark.parametrize(
    ("changed", "triggers"),
    [
        ({}, 8),
        # A free day has its own distance: a time of day only on some weekdays.
        ({"wake_every_h": 4, "wake_free_day_every_h": 5}, 7),
        ({"wake_every_h": 0, "wake_free_day_every_h": 24, "wake_night_every_h": 0}, 1),
        # Over midnight: the hours after it belong to the day before.
        ({"wake_window_start": 22, "wake_window_end": 6, "wake_free_day_every_h": 3}, 5),
        ({"wake_every_h": 1, "wake_window_start": 0, "wake_window_end": 0}, 24),
    ],
)
def test_wake_task_in_energy_saving_mode(tmp_path, changed, triggers):
    """Energy saving mode: the wake task wakes the computer and starts the service like
    vbkb-service; its triggers give the wake plan of `time_rule.wake_times`."""
    times = _wake_settings(**changed)
    place = _wake_location(tmp_path, **times)

    result = _script("-Config", str(place.config))

    output = _output(result)
    assert result.returncode == 0, output
    block = _wake_block(output)
    assert _shown_plan(block) == _rule_plan(times)
    assert len(WAKE_TRIGGER.findall(block)) == triggers
    assert "WakeToRun" in block
    assert "-Run Service" in block
    assert "vbkb.cmd service" in block
    assert "at logon of" not in block
    assert "WakeToRun" not in output.split(f'Task "{WAKE}"', 1)[0]
    assert "run the setup again" in output


@only_windows
def test_the_wake_task_gets_a_weekly_trigger_per_time_of_day(bench, tmp_path):
    """What the setup hands to the Task Scheduler (its stand-in): per time of day one weekly
    trigger with its weekdays, in local time without zone."""
    times = _wake_settings(wake_every_h=4, wake_free_day_every_h=5, wake_night_every_h=0)
    place = _wake_location(tmp_path, **times)

    result = bench.run(
        SCRIPT, "-Setup", "-Config", str(place.config), STAND_IN_RTC_AC="1", STAND_IN_RTC_DC="1"
    )

    assert result.returncode == 0, _output(result)
    assert f"register {WAKE} enabled=True" in bench.calls()
    tasks = json.loads(bench.tasks_file.read_text(encoding="utf-8-sig"))
    (task,) = [task for task in tasks if task["TaskName"] == WAKE]
    working = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    free = ["Saturday", "Sunday"]
    assert all(trigger["Weekly"] for trigger in task["Triggers"])
    assert all(
        re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:00:00", trigger["StartBoundary"])
        for trigger in task["Triggers"]
    )
    assert [(t["StartBoundary"][11:16], t["DaysOfWeek"]) for t in task["Triggers"]] == [
        ("08:00", working + free),
        ("12:00", working),
        ("13:00", free),
        ("16:00", working),
        ("18:00", free),
    ]


@only_windows
@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"STAND_IN_WAKE_CODE": "1"}, "exit code 1): no wake plan today"),
        ({"STAND_IN_WAKE_CODE": "3"}, "exit code 3): no wake plan today"),
        ({"STAND_IN_WAKE_CODE": "0", "STAND_IN_WAKE_LINE": "Mon 04:00 later"}, "Mon 04:00 later"),
    ],
)
def test_an_unknown_wake_plan_leaves_a_present_wake_task_alone(
    bench, location, tmp_path, answer, reason
):
    """Every exit code but 0 and an answer the script does not understand: the plan is unknown,
    which is not the same as no plan. The other tasks are set up as always."""
    script, log_file = _quota_bench(tmp_path)
    present = _task(WAKE, "Ready")
    bench.write_tasks([present])

    result = bench.run(
        script,
        "-Setup",
        "-Config",
        str(location.config),
        QUOTA_LOG=str(log_file),
        STAND_IN_QUOTA_CODE="0",
        STAND_IN_AGENT_CODE="0",
        **answer,
    )

    output = _output(result)
    assert result.returncode == 0, output
    assert f'Wake plan unknown, a present task "{WAKE}" stays as it is' in output
    assert reason in output
    assert "Done, but the wake plan is unknown" in output
    assert bench.calls() == [f"register {name} enabled=True" for name in NAMES]
    tasks = json.loads(bench.tasks_file.read_text(encoding="utf-8-sig"))
    assert present in tasks


def _power_bench(tmp_path: Path, **answers: str) -> dict[str, str]:
    """The answers of `POWER_STAND_IN` and the place where it notes its calls."""
    return {"POWER_LOG": str(tmp_path / "power.log"), **answers}


def _power_calls(tmp_path: Path) -> list[str]:
    log_file = tmp_path / "power.log"
    return [c.strip() for c in log_file.read_text(encoding="ascii").splitlines()]


@only_windows
def test_setup_as_dry_run_checks_the_wake_timers_only_reading(tmp_path):
    """With the wake task the setup reads the power options and says what they mean; it
    changes nothing, and in a trial it does not look for the task among the wake timers."""
    place = _wake_location(tmp_path, rest_days=WEEK)
    environment = _power_bench(
        tmp_path, STAND_IN_RTC_AC="00000000", STAND_IN_RTC_DC="00000002", STAND_IN_S0="1"
    )
    result = _script("-Setup", "-DryRun", "-Config", str(place.config), **environment)

    output = _output(result)
    assert result.returncode == 0, output
    assert f'Task "{WAKE}"' in output
    assert "Trial: no task created" in output
    assert "Wake timers on mains power: off" in output
    assert "will not wake" in output
    assert "Allow wake timers" in output
    assert "Wake timers on battery: important wake timers only" in output
    assert "Modern Standby" in output
    assert _power_calls(tmp_path) == ["/query SCHEME_CURRENT SUB_SLEEP RTCWAKE", "/a"]


@only_windows
def test_a_failing_powercfg_is_only_a_hint(tmp_path):
    place = _wake_location(tmp_path, rest_days=WEEK)
    environment = _power_bench(tmp_path, STAND_IN_POWER_CODE="1")

    result = _script("-Setup", "-DryRun", "-Config", str(place.config), **environment)

    output = _output(result)
    assert result.returncode == 0, output
    assert "Wake timers: setting not readable" in output
    assert "Sleep states: not readable" in output
    assert "Done." in output


@only_windows
def test_without_wake_task_no_powercfg(location, tmp_path):
    environment = _power_bench(tmp_path)

    result = _script("-Setup", "-DryRun", "-Config", str(location.config), **environment)

    assert result.returncode == 0, _output(result)
    assert not (tmp_path / "power.log").exists()


def test_powercfg_only_reads():
    """The script never changes the power options: powercfg only with reading switches."""
    script = SCRIPT.read_text(encoding="ascii")
    calls = re.findall(r"Invoke-PowerQuery\s+@\(([^)]*)\)", script)
    assert len(calls) == 3
    switches = {re.findall(r"'([^']*)'", call)[0].lower() for call in calls}
    assert switches == {"/query", "/a", "/waketimers"}
    code = "\n".join(
        line for line in script.split("#>", 1)[1].splitlines() if not line.lstrip().startswith("#")
    )
    assert len(re.findall(r"&\s*powercfg\b", code, re.IGNORECASE)) == 1
    for changing in ("/change", "/set", "/requestsoverride", "/hibernate", "/import", "/delete"):
        assert changing not in code.lower()


def test_wake_to_run_only_for_the_wake_task():
    """WakeToRun hangs only on the wake task; vbkb-service repeats every 15 minutes and would
    wake the computer each time."""
    script = SCRIPT.read_text(encoding="ascii")
    body = script.split("function Register-VbkbTask", 1)[1].split("\nfunction ", 1)[0]
    assert body.count("WakeToRun") == 1
    place = body.index("WakeToRun")
    assert body[body.rfind("if (", 0, place) :].startswith("if ($Task.Wake)")


def test_triggers_with_a_time_start_in_local_time_without_zone():
    """New-ScheduledTaskTrigger -At converts to UTC (...Z) under Windows PowerShell 5.1: the
    task would start at a fixed UTC time, an hour off half of the year. Every daily or weekly
    trigger gets its StartBoundary without zone."""
    script = SCRIPT.read_text(encoding="ascii")
    body = script.split("function Register-VbkbTask", 1)[1].split("\nfunction ", 1)[0]
    assert len(re.findall(r"New-ScheduledTaskTrigger\s+-(?:Daily|Weekly)\b", body)) == 2
    boundaries = re.findall(r"\.StartBoundary\s*=\s*([^\n]*)", body)
    assert len(boundaries) == 2
    for boundary in boundaries:
        assert "'yyyy-MM-ddTHH:mm:ss'" in boundary
        assert "ToUniversalTime" not in boundary
    # Culture-independent: a set culture (th-TH, fi-FI ...) must not change the digits or
    # separators.
    assert len(re.findall(r"\[Globalization\.CultureInfo\]::InvariantCulture", body)) == 2
    for text in re.findall(r"\.StartBoundary\s*=\s*([^\n]*\n[^\n]*)", body):
        assert "InvariantCulture" in text


def test_only_the_wake_task_runs_in_parallel():
    """A service restarted by vbkb-wake runs as long as the service; with IgnoreNew the later wake
    triggers would be dropped. The other tasks keep IgnoreNew."""
    script = SCRIPT.read_text(encoding="ascii")
    body = script.split("function Register-VbkbTask", 1)[1].split("\nfunction ", 1)[0]
    assert body.count("'IgnoreNew'") == 1
    assert body.count("'Parallel'") == 1
    place = body.index("'Parallel'")
    assert body[body.rfind("if (", 0, place) :].startswith("if ($Task.Wake)")
    assert "MultipleInstances Parallel" in script.split("function Show-Task", 1)[1]


def test_the_waketimers_message_names_the_exit_code():
    script = SCRIPT.read_text(encoding="ascii")
    place = script.index("Invoke-PowerQuery @('/waketimers')")
    message = script[place : place + 500]
    assert "exit code $($r.Code)" in message
    assert "probably admin rights are missing" in message
    assert "not readable without admin rights" not in script


def test_the_help_names_the_wake_task_as_optional():
    script = SCRIPT.read_text(encoding="ascii")
    head = script.split("#>", 1)[0]
    assert "the three tasks" not in head
    assert "vbkb-wake only in" in head


def test_wake_task_has_one_weekly_trigger_per_wake_time_without_repetition():
    """Windows arms the wake timer only for a trigger itself, not for its repetitions: every
    time of day gets its own weekly trigger. The script does not calculate the wake times."""
    script = SCRIPT.read_text(encoding="ascii")
    body = script.split("function Register-VbkbTask", 1)[1].split("\nfunction ", 1)[0]
    wake = body.split("} elseif ($Task.Wake) {", 1)[1].split("} else {", 1)[0]
    assert "foreach ($time in $Plan.Times)" in wake
    assert "$triggers += $trigger" in wake
    assert "-Weekly" in wake
    assert "Repetition" not in wake
    plan = script.split("function Get-WakePlan", 1)[1].split("function Get-SetupTask", 1)[0]
    assert "@('wake-times')" in plan
    assert "Get-Value" not in plan


def test_tasks_start_without_a_window_through_conhost_headless():
    """-WindowStyle Hidden does not work when Windows Terminal is the default terminal: the
    action starts powershell.exe through `conhost.exe --headless`, one place for action and
    display."""
    script = SCRIPT.read_text(encoding="ascii")
    assert (
        "--headless powershell.exe "
        in script.split("function Get-TaskList", 1)[1].split("\nfunction ", 1)[0]
    )
    body = script.split("function Register-VbkbTask", 1)[1].split("\nfunction ", 1)[0]
    assert "-Execute $Task.Program" in body
    assert "-Execute 'powershell.exe'" not in script
    assert "Starts:   $($Task.Program) $($Task.Arguments)" in script


@only_windows
def test_the_display_names_the_headless_start(location):
    result = _script("-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    starts = re.findall(r"Starts:   (.*)", output)
    assert len(starts) >= 3
    for line in starts:
        assert line.startswith("conhost.exe --headless powershell.exe -NoProfile ")
        assert "-Run " in line


@only_windows
def test_the_tasks_name_only_existing_files_in_their_spelling(location):
    """Every file that the tasks start exists in the code folder, in lower case like the file;
    service and AI start at logon."""
    result = _script("-Config", str(location.config))

    mentioned = set(re.findall(r"[\w.-]+\.(?:cmd|ps1)\b", result.stdout))
    assert mentioned == {"vbkb.cmd", "vbkb_setup.ps1"}
    present = {p.name for p in CODE_FOLDER.iterdir() if p.is_file()}
    assert mentioned <= present
    assert all(name == name.lower() and name.startswith("vbkb") for name in mentioned)
    blocks = result.stdout.split('Task "')[1:]
    near_login = sorted(b.split('"')[0] for b in blocks if "at logon of" in b)
    assert near_login == ["vbkb-ai", "vbkb-service"]


@only_windows
def test_without_a_readable_config_it_sets_nothing_up(tmp_path):
    missing = tmp_path / "missing" / "config.json"

    result = _script("-Setup", "-DryRun", "-Config", str(missing))

    assert result.returncode == 1
    # The first step of the setup (vbkb ai-agent) already stops on the unreadable config.
    assert "Nothing set up: vbkb ai-agent" in _output(result)


# --- Check of the locations ------------------------------------------------------------------


@only_windows
@pytest.mark.parametrize("key", ["memory", "log_folder"])
def test_memory_or_log_dir_under_a_file_store_root(location, key):
    """Taken out of the start check of the service: if the memory or the log dir lies under a
    volume of the file store, the scan machine reads itself in."""
    under = location.volume(location.types[0]) / "_vbkb"
    under.mkdir()
    location.config_change({"machine": {key: str(under)}})

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 1, output
    assert f"machine.{key} lies under the volume" in output
    assert "Nothing set up" in output
    assert not (location.memory / docs_task.FOLDER).exists()


@only_windows
def test_same_root_in_another_spelling_counts_too(location):
    """Windows does not distinguish upper and lower case in the path; a trailing slash does not
    count."""
    root = str(location.volume(location.types[0]))
    location.config_change({"machine": {"log_folder": root.upper() + "\\"}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1
    assert "machine.log_folder lies under the volume" in _output(result)


@only_windows
def test_a_neighbor_with_the_same_beginning_is_not_below(location):
    neighbor = Path(str(location.volume(location.types[0])) + "_vbkb")
    neighbor.mkdir()
    location.config_change({"machine": {"log_folder": str(neighbor)}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 0, _output(result)
    assert "Locations fine" in _output(result)


@only_windows
def test_umlauts_in_the_path_are_compared_correctly(tmp_path):
    """The values come as UTF-8 from `vbkb value`; an umlaut must not upset the comparison."""
    location = test_locations.fresh_locations(
        tmp_path / "Häuser Übersicht",
        config={"ai": {"connector": "claude", "quota": "brake"}},
        example=False,
    )
    under = location.volume(location.types[0]) / "Gedächtnis"
    under.mkdir()
    location.config_change({"machine": {"memory": str(under)}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1, _output(result)
    assert "machine.memory lies under the volume" in _output(result)


@only_windows
@pytest.mark.parametrize("key", ["work_dir", "log_folder"])
def test_work_and_log_dir_not_on_the_network(location, key):
    """The work dir and the log dir (ledger, SQLite) must lie locally, no UNC path; reported at
    setup, not in the run."""
    location.config_change({"machine": {key: "\\\\rechner\\freigabe\\vbkb"}})

    result = _script("-Config", str(location.config))

    assert result.returncode == 1
    assert f"machine.{key} lies on the network" in _output(result)


# --- Start by the task -----------------------------------------------------------------------


@only_windows
def test_start_waits_for_the_memory_and_writes_the_start_log(location):
    """If the memory is missing, the start waits at most the waiting time and starts anyway; what
    happens before the program and what the service reports at start is in
    `_service_start.log` in the log dir."""
    rel_path = location.root / "memory_rel_path"
    location.config_change({"machine": {"memory": str(rel_path), "work_dir": ""}})

    result = _script("-Run", "Service", "-Config", str(location.config), "-WaitSeconds", "2")

    assert result.returncode == 1, _output(result)
    log = (location.log_folder / "_service_start.log").read_text(encoding="utf-8-sig")
    assert f"waiting for the memory {rel_path}" in log
    assert "not reachable after 2 s, starting anyway" in log
    assert "machine.work_dir" in log
    assert "vbkb.cmd service ended with 1" in log
    assert not (location.log_folder / "_service.log").exists()


@only_windows
def test_start_without_config_writes_to_the_default_folder(tmp_path):
    """Without a readable config there is no set log dir: then
    `%USERPROFILE%\\vbkb-logs`."""
    profile = tmp_path / "profile"
    profile.mkdir()
    missing = tmp_path / "missing" / "config.json"

    result = _script(
        "-Run",
        "Ai",
        "-Config",
        str(missing),
        "-WaitSeconds",
        "0",
        USERPROFILE=str(profile),
    )

    assert result.returncode == 1, _output(result)
    log = (profile / "vbkb-logs" / "_ai_start.log").read_text(encoding="utf-8-sig")
    assert "Log folder not readable" in log
    assert "vbkb.cmd ai-run ended with 1" in log


@only_windows
def test_start_does_not_create_a_missing_log_folder(location, tmp_path):
    """No self-healing: a lost log folder is never replaced by an empty one at start.
    The start log goes to the default folder with a note; the program's start check reports
    the missing folder."""
    location.log_folder.rmdir()
    profile = tmp_path / "profile"
    profile.mkdir()

    result = _script(
        "-Run",
        "Reconcile",
        "-Config",
        str(location.config),
        USERPROFILE=str(profile),
    )

    assert not location.log_folder.exists(), _output(result)
    log = (profile / "vbkb-logs" / "_reconcile.log").read_text(encoding="utf-8-sig")
    assert f"Log folder missing: {location.log_folder}" in log
    assert f"vbkb.cmd reconcile ended with {result.returncode}" in log


@only_windows
def test_setup_as_dry_run_creates_no_log_folder_but_reports_it(location):
    """A trial creates nothing: a missing log folder is only named as one that would be created
    (the real setup creates it once)."""
    location.log_folder.rmdir()

    result = _script("-Setup", "-DryRun", "-Config", str(location.config))

    output = _output(result)
    assert result.returncode == 0, output
    assert not location.log_folder.exists()
    assert f"Log folder would be created: {location.log_folder}" in output
    assert "Log folder created:" not in output


@only_windows
def test_start_of_the_reconcile_names_its_log_file(location):
    """The reconcile gets `_reconcile.log` via the environment variable of the log file and does
    not wait for the memory."""
    rel_path = location.root / "memory_rel_path"
    location.config_change({"machine": {"memory": str(rel_path)}})

    result = _script("-Run", "Reconcile", "-Config", str(location.config))

    log = (location.log_folder / "_reconcile.log").read_text(encoding="utf-8-sig")
    assert "waiting for the memory" not in log
    assert f"vbkb.cmd reconcile ended with {result.returncode}" in log
    assert len(log.splitlines()) > 2


# --- `vbkb ai-quota` first ------------------------------------------------------------------

QUOTA_MARK = "QUOTA-CALLED"
AGENT_MARK = "AGENT-CALLED"
CONNECTOR_READ = '"value" "ai.connector"'


def _quota_bench(tmp_path: Path) -> tuple[Path, Path]:
    """A copy of the script next to a stand-in `vbkb.cmd`: it notes every call in a file, answers
    `ai-agent` (a mark and `STAND_IN_AGENT_CODE`) and `ai-quota` itself (a mark and the return
    value from `STAND_IN_QUOTA_CODE`), with `STAND_IN_WAKE_CODE` also `wake-times`, and passes
    everything else on to the real `vbkb.cmd`."""
    code = tmp_path / "code"
    code.mkdir()
    (code / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    (code / "vbkb.cmd").write_text(
        "@echo off\r\n"
        'echo %*>>"%QUOTA_LOG%"\r\n'
        'if /i "%~1"=="ai-agent" goto agent\r\n'
        'if /i "%~1"=="ai-quota" goto quota\r\n'
        'if /i "%~1"=="value" if /i "%~2"=="ai.connector" goto connector\r\n'
        'if /i "%~1"=="wake-times" if defined STAND_IN_WAKE_CODE goto wake\r\n'
        f'call "{CODE_FOLDER / "vbkb.cmd"}" %*\r\n'
        "exit /b %ERRORLEVEL%\r\n"
        ":agent\r\n"
        f"echo {AGENT_MARK} %*\r\n"
        "exit /b %STAND_IN_AGENT_CODE%\r\n"
        ":quota\r\n"
        f"echo {QUOTA_MARK} %*\r\n"
        "exit /b %STAND_IN_QUOTA_CODE%\r\n"
        ":wake\r\n"
        "if defined STAND_IN_WAKE_LINE echo %STAND_IN_WAKE_LINE%\r\n"
        "echo no wake plan today 1>&2\r\n"
        "exit /b %STAND_IN_WAKE_CODE%\r\n"
        ":connector\r\n"
        "if defined STAND_IN_CONNECTOR_CODE echo no connector 1>&2\r\n"
        "if defined STAND_IN_CONNECTOR_CODE exit /b %STAND_IN_CONNECTOR_CODE%\r\n"
        'if /i not "%STAND_IN_CONNECTOR%"=="none" echo probe_connector\r\n'
        "exit /b 0\r\n",
        encoding="ascii",
    )
    return code / SCRIPT.name, tmp_path / "calls.log"


def _quota_run(
    tmp_path: Path, *arguments: str, code: int = 0, agent_code: int = 0, **stand_in: str
):
    script, log_file = _quota_bench(tmp_path)
    result = _script(
        *arguments,
        script=script,
        QUOTA_LOG=str(log_file),
        STAND_IN_QUOTA_CODE=str(code),
        STAND_IN_AGENT_CODE=str(agent_code),
        **stand_in,
    )
    calls = log_file.read_text(encoding="ascii").splitlines() if log_file.exists() else []
    # The read of `ai.connector` always comes first and is not what the tests look at.
    return result, [c.strip() for c in calls if not c.strip().startswith(CONNECTOR_READ)]


@only_windows
def test_agent_comes_before_quota_and_both_only_show(location, tmp_path):
    for arguments in (("-Setup", "-DryRun"), ()):
        folder = tmp_path / f"run{len(arguments)}"
        folder.mkdir()
        result, calls = _quota_run(folder, *arguments, "-Config", str(location.config))

        output = _output(result)
        assert result.returncode == 0, output
        assert calls[0].startswith("ai-agent --show")
        assert calls[0].endswith(str(location.config) + '"')
        assert calls[1].startswith("ai-quota --show")
        assert calls[1].endswith(str(location.config) + '"')
        assert output.index(AGENT_MARK) < output.index(QUOTA_MARK) < output.index('Task "')


@only_windows
def test_agent_and_quota_are_always_shown_even_with_a_real_setup(location, tmp_path):
    """Plain `-Setup` only shows too: it never asks again; the stand-in of ai-quota answers 1, so
    the setup stops after both."""
    result, calls = _quota_run(tmp_path, "-Setup", "-Config", str(location.config), code=1)

    assert result.returncode == 1
    assert calls[0].startswith("ai-agent --show")
    assert calls[1].startswith("ai-quota --show")


@pytest.mark.parametrize("arguments", [("-Setup", "-DryRun"), ("-Setup",), ()])
@only_windows
def test_quota_failing_sets_nothing_up(location, tmp_path, arguments):
    result, calls = _quota_run(tmp_path, *arguments, "-Config", str(location.config), code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-quota" in output
    assert 'Task "' not in output
    assert len(calls) == 2
    assert list(location.memory.iterdir()) == []


@pytest.mark.parametrize("arguments", [("-Setup", "-DryRun"), ("-Setup",), ()])
@only_windows
def test_agent_failing_sets_nothing_up_and_quota_is_not_called(location, tmp_path, arguments):
    result, calls = _quota_run(tmp_path, *arguments, "-Config", str(location.config), agent_code=1)

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: vbkb ai-agent" in output
    assert "vbkb check" in output
    assert QUOTA_MARK not in output
    assert 'Task "' not in output
    assert len(calls) == 1
    assert calls[0].startswith("ai-agent")
    assert list(location.memory.iterdir()) == []


@only_windows
def test_without_a_connector_quota_is_skipped_and_the_setup_goes_on(location, tmp_path):
    result, calls = _quota_run(
        tmp_path,
        "-Setup",
        "-DryRun",
        "-Config",
        str(location.config),
        code=1,
        STAND_IN_CONNECTOR="none",
    )

    output = _output(result)
    assert result.returncode == 0, output
    assert calls[0].startswith("ai-agent")
    assert not any(call.startswith("ai-quota") for call in calls)
    assert QUOTA_MARK not in output
    assert "Trial: no task created" in output


@only_windows
def test_an_unreadable_connector_stops_the_setup(location, tmp_path):
    result, calls = _quota_run(
        tmp_path,
        "-Setup",
        "-DryRun",
        "-Config",
        str(location.config),
        STAND_IN_CONNECTOR_CODE="1",
    )

    output = _output(result)
    assert result.returncode == 1
    assert "Nothing set up: config not readable (vbkb value ai.connector" in output
    assert "vbkb check" in output
    assert not any(call.startswith("ai-quota") for call in calls)
    assert 'Task "' not in output
    assert list(location.memory.iterdir()) == []


@only_windows
def test_no_quota_call_for_run_remove_and_reset(location, tmp_path):
    cases = [
        ("-Run", "Reconcile", "-Config", str(location.config)),
        ("-Remove", "-DryRun", "-Config", str(location.config)),
        ("-Reset", "Config", "-ConfigFolder", str(tmp_path / "missing")),
    ]
    for number, arguments in enumerate(cases):
        folder = tmp_path / f"case{number}"
        folder.mkdir()
        _result, calls = _quota_run(folder, *arguments, code=1)

        assert not any(call.startswith(("ai-agent", "ai-quota")) for call in calls), arguments


# --- Reset ----------------------------------------------------------------------------------


def _scan_computer(root: Path, *, setup: dict | None, pipeline: bool = True) -> dict:
    """Work directory with config folder and, next to it, the delivered state of the scan
    machine."""
    configuration = root / "program" / "Konfig"
    original = root / "program" / "Konfig.delivered"
    original.mkdir(parents=True)
    if pipeline:
        (original / "pipeline").mkdir()
        (original / "pipeline" / "config.json").write_text('{"new": 1}\n', encoding="utf-8")
    (configuration / "pipeline").mkdir(parents=True)
    (configuration / "pipeline" / "config.json").write_text('{"old": 1}\n', encoding="utf-8")
    if setup is not None:
        (configuration / "workplace").mkdir()
        (configuration / "workplace" / "setup.json").write_text(json.dumps(setup), encoding="utf-8")
    return {"configuration": configuration}


def _back_set(configuration: Path, *further: str):
    return _script("-Reset", "Config", "-ConfigFolder", str(configuration), *further)


@only_windows
def test_reset_renames_and_installs_the_delivered_state(tmp_path):
    locations = _scan_computer(tmp_path, setup=None)
    (locations["configuration"] / "workplace").mkdir()
    (locations["configuration"] / "workplace" / "setup.json").write_text(
        json.dumps({"computer_kind": "scan"}),
        encoding="utf-8",
    )
    configuration = locations["configuration"]
    today = date.today().isoformat()

    result = _back_set(configuration)

    output = _output(result)
    assert result.returncode == 0, output
    backup = configuration.parent / f"Konfig.{today}"
    assert json.loads((backup / "pipeline" / "config.json").read_text("utf-8")) == {"old": 1}
    assert json.loads((configuration / "pipeline" / "config.json").read_text("utf-8")) == {"new": 1}
    assert "is reset to the delivered state (scan)" in output
    assert str(backup) in output

    second = _back_set(configuration, "-MachineType", "scan")

    assert second.returncode == 0, _output(second)
    assert (configuration.parent / f"Konfig.{today}-2" / "pipeline" / "config.json").is_file()


@only_windows
def test_reset_without_a_previous_folder(tmp_path):
    locations = _scan_computer(tmp_path, setup=None)
    configuration = locations["configuration"]
    (configuration / "pipeline" / "config.json").unlink()
    (configuration / "pipeline").rmdir()
    configuration.rmdir()

    result = _back_set(configuration, "-MachineType", "scan")

    assert result.returncode == 0, _output(result)
    assert (configuration / "pipeline" / "config.json").is_file()
    assert "The previous version is in" not in _output(result)


def _unchanged(configuration: Path) -> bool:
    siblings = sorted(p.name for p in configuration.parent.iterdir())
    old = json.loads((configuration / "pipeline" / "config.json").read_text("utf-8"))
    return siblings == ["Konfig", "Konfig.delivered"] and old == {"old": 1}


@only_windows
def test_reset_without_machine_type_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={})

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "Reset aborted: machine type unknown" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_only_for_the_scan_machine(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "workplace"})

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "resets only the scan machine" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_without_the_delivered_state_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "scan"})
    (locations["configuration"].parent / "Konfig.delivered" / "pipeline" / "config.json").unlink()
    (locations["configuration"].parent / "Konfig.delivered" / "pipeline").rmdir()
    (locations["configuration"].parent / "Konfig.delivered").rmdir()

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "the delivered state is missing" in _output(result)
    assert json.loads(
        (locations["configuration"] / "pipeline" / "config.json").read_text("utf-8")
    ) == {"old": 1}


@only_windows
def test_reset_without_pipeline_in_the_delivered_state_aborts(tmp_path):
    locations = _scan_computer(tmp_path, setup={"computer_kind": "scan"}, pipeline=False)

    result = _back_set(locations["configuration"])

    assert result.returncode == 1
    assert "pipeline\\ is missing" in _output(result)
    assert _unchanged(locations["configuration"])


@only_windows
def test_reset_without_work_directory_aborts(tmp_path):
    result = _back_set(tmp_path / "gives_it_not" / "Konfig", "-MachineType", "scan")

    assert result.returncode == 1
    assert "Reset aborted: the work directory" in _output(result)
    assert not (tmp_path / "gives_it_not").exists()


@only_windows
def test_two_actions_at_once_are_a_call_error(location):
    result = _script("-Setup", "-Remove", "-Config", str(location.config))

    assert result.returncode == 2
    assert "only one action at a time" in _output(result)
    assert list(location.memory.iterdir()) == []


@only_windows
def test_dry_run_only_with_setup_or_removal(location):
    result = _script("-DryRun", "-Run", "Reconcile", "-Config", str(location.config))

    assert result.returncode == 2
    assert not (location.log_folder / "_reconcile.log").exists()


# --- Update -----------------------------------------------------------------------------------

# The setup script of the new state: it notes how it is called and with what the tasks look like.
NEW_SETUP = r"""
Add-Content -LiteralPath $env:STAND_IN_LOG -Encoding ascii -Value (
    "setup hold=$env:VBKB_SETUP_HOLD " + ($args -join '|'))
Write-Output 'new setup says hello'
if ($env:STAND_IN_WAITS -eq 'setup') { Start-Sleep -Seconds 60 }
exit [int]$env:STAND_IN_SETUP_CODE
"""

OLD_PYPROJECT = """\
[project]
name = "vbkb"
dependencies = ["olefile>=0.47"]

[project.optional-dependencies]
# A comment with [brackets]
telegram = [
    "Faster_Whisper[gpu]>=1.1",  # speech
]
mail = ["imap-tools>=1", 'html2text']
half = ["olefile>=0.47", "not-there"]

[tool.uv]
package = false
"""
NEW_PYPROJECT = OLD_PYPROJECT.replace("mail = [\"imap-tools>=1\", 'html2text']\n", "")


def _git(folder: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(folder), *arguments],
        env=_environment(
            GIT_AUTHOR_NAME="t",
            GIT_AUTHOR_EMAIL="t@example.org",
            GIT_COMMITTER_NAME="t",
            GIT_COMMITTER_EMAIL="t@example.org",
            GIT_CONFIG_GLOBAL=os.devnull,
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


class _UpdateBench(_Bench):
    """A clone of a small release repository with the real script, on branch `main` at `v0.8.9`; the
    origin has gone on to `v0.8.10`, whose script is only a stand-in that notes its call.
    `uv` and `vbkb.cmd` are stand-ins that note as well."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.root = root
        self.origin = root / "origin"
        self.code = root / "code folder"
        self.work = root / "work"
        self.uv_fails = root / "uv_fails"
        self.uv_fails_always = root / "uv_fails_always"
        self.work.mkdir()
        self.origin.mkdir()
        _git(self.origin, "init", "-q", "-b", "main")
        self.commit(
            "old",
            **{
                SCRIPT.name: SCRIPT.read_text(encoding="ascii"),
                "vbkb.cmd": "@echo off\n"
                'if "%~1"=="hold" ping -n %~2 127.0.0.1 >nul\n'
                'if "%~1"=="service" echo up>"%STAND_IN_WORK%\\up"\n'
                'if "%~1"=="service" ping -n 120 127.0.0.1 >nul\n'
                'if "%~1"=="docs" exit /b %STAND_IN_DOCS_CODE%\n'
                'if "%~1"=="wake-times" if defined STAND_IN_WAKE_LINE '
                "echo %STAND_IN_WAKE_LINE%\n"
                'if "%~1"=="wake-times" if defined STAND_IN_WAKE_CODE '
                "exit /b %STAND_IN_WAKE_CODE%\n"
                'if "%~2"=="machine.work_dir" echo %STAND_IN_WORK%\n'
                'if "%~2"=="machine.log_folder" echo %STAND_IN_LOG_FOLDER%\n'
                "exit /b 0\n",
                "pyproject.toml": OLD_PYPROJECT,
                ".gitignore": ".venv/\n",
            },
        )
        self.old = _git(self.origin, "rev-parse", "HEAD")
        _git(self.origin, "tag", "v0.8.9")
        _git(root, "clone", "-q", str(self.origin), str(self.code))
        self.new = self.commit(
            "new", **{SCRIPT.name: NEW_SETUP, "pyproject.toml": NEW_PYPROJECT, "new.txt": "new\n"}
        )
        # Annotated: the tag is an object of its own, the target is its commit.
        _git(self.origin, "tag", "-a", "-m", "release", "v0.8.10")
        self.unreleased = self.commit("later", **{"later.txt": "later\n"})
        for tag in ("v0.9.0-beta", "v0.8.11rc1", "nightly"):
            _git(self.origin, "tag", tag)
        packages = self.code / ".venv" / "Lib" / "site-packages"
        for name in ("faster_whisper-1.2.0", "imap_tools-1.0", "html2text-2025.4.15", "olefile-1"):
            (packages / f"{name}.dist-info").mkdir(parents=True)
        self.program(
            "uv",
            "@echo off\n"
            "for /f %%h in ('git -C . rev-parse HEAD') do set HEAD=%%h\n"
            'echo uv %* at %HEAD%>>"%STAND_IN_LOG%"\n'
            # Only the first call waits, not the one of the way back.
            f'if "%STAND_IN_WAITS%"=="uv" if not exist "{root / "waited"}" '
            f'(echo x>"{root / "waited"}" & ping -n 60 127.0.0.1 >nul)\n'
            f'if exist "{self.uv_fails_always}" exit /b 1\n'
            'echo %*| findstr /c:"--extra half" >nul && if defined STAND_IN_NO_HALF exit /b 1\n'
            f'if not exist "{self.uv_fails}" exit /b 0\n'
            f'ren "{self.uv_fails}" uv_failed\n'
            "echo no route to the index 1>&2\n"
            "exit /b 1\n",
        )
        self.set_tasks({name: "Running" for name in NAMES[:2]} | {NAMES[2]: "Ready"})

    def commit(self, message: str, **files: str) -> str:
        for name, text in files.items():
            (self.origin / name).write_text(text, encoding="ascii")
        _git(self.origin, "add", "-A")
        _git(self.origin, "commit", "-q", "-m", message)
        return _git(self.origin, "rev-parse", "HEAD")

    def set_tasks(self, states: dict[str, str], code: Path | None = None) -> None:
        self.write_tasks([_task(name, state, code or self.code) for name, state in states.items()])

    def uv_calls(self) -> list[str]:
        return [call for call in self.calls() if call.startswith("uv ")]

    def head(self) -> str:
        return _git(self.code, "rev-parse", "HEAD")

    def branch(self) -> str:
        return _git(self.code, "branch", "--show-current")

    def environment(self, **extra: str) -> dict[str, str]:
        own = {
            "STAND_IN_WORK": str(self.work),
            "STAND_IN_SETUP_CODE": "0",
            "STAND_IN_DOCS_CODE": "0",
            "STAND_IN_LOG_FOLDER": str(self.root / "logs"),
            "GIT_CONFIG_GLOBAL": os.devnull,
        }
        return super().environment(**(own | extra))

    def update(self, *arguments: str, **extra: str):
        return self.run(self.code / SCRIPT.name, "-Update", *arguments, cwd=self.root, **extra)

    def untouched(self) -> bool:
        return self.head() == self.old and self.branch() == "main" and self.calls() == []

    def release_with_the_script(self) -> str:
        """A newest release that carries the real setup script, as in earnest."""
        text = SCRIPT.read_text(encoding="ascii")
        commit = self.commit("real", **{SCRIPT.name: text, "real.txt": "real\n"})
        _git(self.origin, "tag", "v0.8.12")
        return commit

    @contextmanager
    def started(self, until: str, *arguments: str, **extra: str):
        """An update in a console of its own, come as far as this call of the stand-ins."""
        # A shell that ignores Ctrl+C hands that down; a console of the user does not.
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
        with (self.root / "output.txt").open("wb") as output:
            process = subprocess.Popen(
                self.call(self.code / SCRIPT.name, "-Update", *arguments),
                cwd=self.root,
                env=self.environment(**extra),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_CONSOLE,
                startupinfo=subprocess.STARTUPINFO(
                    dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE
                ),
            )
        try:
            limit = time.monotonic() + 60
            while not any(call.startswith(until) for call in self.calls()):
                assert process.poll() is None, self.output()
                assert time.monotonic() < limit, self.output()
                time.sleep(0.2)
            yield process
        finally:
            process.kill()
            process.wait()

    def output(self) -> str:
        return (self.root / "output.txt").read_text(encoding="utf-8", errors="replace")


@pytest.fixture
def update_bench(tmp_path) -> _UpdateBench:
    return _UpdateBench(tmp_path)


ALL_OFF = "All tasks of vbkb are off, so vbkb stands still. -Setup switches them on"
RUNNING_AGAIN = {"vbkb-service": "Running", "vbkb-ai": "Running", "vbkb-reconcile": "Ready"}


@only_windows
def test_update_to_a_commit(update_bench):
    """Stop, switch, uv sync, setup with the new script, start - in this order; the place of the
    config and the time of the reconcile come from the present tasks."""
    result = update_bench.update("-Commit", update_bench.unreleased)

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.head() == update_bench.unreleased
    assert "new setup says hello" in output
    calls = update_bench.calls()
    assert calls[:6] == [
        "disable vbkb-service",
        "disable vbkb-ai",
        "disable vbkb-reconcile",
        "stop vbkb-service",
        "stop vbkb-ai",
        f"uv sync --frozen --extra telegram at {update_bench.unreleased}",
    ]
    assert calls[6] == "setup hold=1 -Setup|-ReconcileAt|03:15|-Config|C:\\my place\\config.json"
    assert sorted(calls[7:]) == [
        "enable vbkb-ai",
        "enable vbkb-reconcile",
        "enable vbkb-service",
        "start vbkb-ai",
        "start vbkb-service",
    ]
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_takes_the_newest_release_by_version_order(update_bench):
    """v0.8.10 comes after v0.8.9; pre-releases and other tags do not count. What stands there
    already is only reported the second time."""
    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert "v0.8.10" in output
    assert update_bench.head() == update_bench.new

    before = update_bench.calls()
    _git(update_bench.code, "checkout", "-q", update_bench.old, "--", SCRIPT.name)
    _git(update_bench.code, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "own")
    again = update_bench.update()

    assert again.returncode == 0, _output(again)
    assert "nothing changed" in _output(again)
    assert update_bench.calls() == before


@only_windows
def test_update_already_on_the_newest_release_stops_nothing(update_bench):
    _git(update_bench.origin, "tag", "-d", "v0.8.10")

    result = update_bench.update()

    assert result.returncode == 0, _output(result)
    assert "Already on the target (release v0.8.9" in _output(result)
    assert "nothing changed" in _output(result)
    assert ALL_OFF not in _output(result)
    assert update_bench.untouched()


@only_windows
def test_update_to_the_present_commit_renews_the_setup(update_bench):
    """Add-ons outside the code folder may have changed: the tasks stop, the setup runs, they start
    again. The code, its branch and the installed packages stay."""
    result = update_bench.update("-Commit", update_bench.old[:10])

    output = _output(result)
    assert result.returncode == 0, output
    first = output.splitlines()[0]
    assert first.startswith("Already on the target (")
    assert first.endswith("setup renewed.")
    assert update_bench.head() == update_bench.old
    assert update_bench.branch() == "main"
    calls = update_bench.calls()
    assert calls[:8] == [
        "disable vbkb-service",
        "disable vbkb-ai",
        "disable vbkb-reconcile",
        "stop vbkb-service",
        "stop vbkb-ai",
        "register vbkb-service enabled=False",
        "register vbkb-ai enabled=False",
        "register vbkb-reconcile enabled=False",
    ]
    assert not any(call.startswith(("uv ", "register")) for call in calls[8:])
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_to_the_present_commit_with_given_extras_syncs(update_bench):
    result = update_bench.update("-Commit", update_bench.old, "-Extra", "mail")

    assert result.returncode == 0, _output(result)
    assert update_bench.uv_calls() == [f"uv sync --frozen --extra mail at {update_bench.old}"]
    assert update_bench.branch() == "main"


@only_windows
def test_update_to_the_present_commit_as_dry_run_shows_the_steps(update_bench):
    result = update_bench.update("-Commit", update_bench.old, "-DryRun")

    output = _output(result)
    assert result.returncode == 0, output
    assert "setup would be renewed" in output.splitlines()[0]
    assert "1. stop the tasks" in output
    assert "2. vbkb_setup.ps1 -Setup" in output
    assert "3. start the tasks" in output
    assert "checkout" not in output
    assert "uv sync" not in output
    assert update_bench.untouched()


@only_windows
def test_update_to_the_present_commit_with_a_failing_setup_brings_the_tasks_back(update_bench):
    result = update_bench.update("-Commit", update_bench.old, STAND_IN_DOCS_CODE="4")

    output = _output(result)
    assert result.returncode == 1, output
    assert "old state is back" in output
    assert "restore vbkb-service" in update_bench.calls()
    assert update_bench.uv_calls() == []
    assert update_bench.branch() == "main"
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_of_a_dirty_clone_changes_nothing(update_bench):
    (update_bench.code / "pyproject.toml").write_text("own = 1\n", encoding="ascii")
    (update_bench.code / "own.txt").write_text("own\n", encoding="ascii")

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "pyproject.toml" in output
    assert "own.txt" in output
    assert update_bench.untouched()


@only_windows
@pytest.mark.parametrize("commit", ["0123456789abcdef0123456789abcdef01234567", "deadbee"])
def test_update_to_an_unknown_commit_changes_nothing(update_bench, commit):
    result = update_bench.update("-Commit", commit)

    assert result.returncode == 1, _output(result)
    assert commit in _output(result)
    assert update_bench.untouched()


@only_windows
@pytest.mark.parametrize(
    "arguments",
    [
        ("-Update", "-Commit", "main"),
        ("-Update", "-Commit", "v0.8.10"),
        ("-Update", "-Setup"),
        ("-Setup", "-Commit", "deadbeef"),
        ("-Setup", "-Extra", "telegram"),
        ("-Update", "-Extra", "--bad"),
    ],
)
def test_update_wrong_call(update_bench, arguments):
    result = update_bench.run(update_bench.code / SCRIPT.name, *arguments)

    assert result.returncode == 2, _output(result)
    assert "Wrong call" in _output(result)
    assert update_bench.untouched()


@only_windows
@pytest.mark.parametrize("on_branch", [True, False])
def test_update_failing_uv_sync_brings_the_old_state_back(update_bench, on_branch):
    if not on_branch:
        _git(update_bench.code, "checkout", "-q", "--detach")
    update_bench.uv_fails.touch()

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "uv sync" in output
    assert "no route to the index" in output
    assert "old state is back" in output
    assert update_bench.head() == update_bench.old
    assert update_bench.branch() == ("main" if on_branch else "")
    assert _git(update_bench.code, "status", "--porcelain") == ""
    assert update_bench.uv_calls() == [
        f"uv sync --frozen --extra telegram at {update_bench.new}",
        f"uv sync --frozen --extra mail --extra telegram at {update_bench.old}",
    ]
    assert "Docs" not in output
    assert not any(call.startswith("setup") for call in update_bench.calls())
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_failing_setup_brings_the_old_state_and_tasks_back(update_bench):
    """Tasks that were off before stay off; the definitions of the old tasks come back."""
    update_bench.set_tasks(
        {"vbkb-service": "Running", "vbkb-ai": "Disabled", "vbkb-reconcile": "Ready"}
    )

    result = update_bench.update(STAND_IN_SETUP_CODE="7")

    output = _output(result)
    assert result.returncode == 1, output
    assert "exit code 7" in output
    assert "Docs the new setup has already put into the memory stay" in output
    assert "old state is back" in output
    assert update_bench.head() == update_bench.old
    assert update_bench.branch() == "main"
    calls = update_bench.calls()
    assert "restore vbkb-service" in calls
    assert not any(call in ("enable vbkb-ai", "start vbkb-ai") for call in calls)
    assert update_bench.states() == {
        "vbkb-service": "Running",
        "vbkb-ai": "Disabled",
        "vbkb-reconcile": "Ready",
    }


@only_windows
def test_update_leaves_a_task_off_that_was_off(update_bench):
    update_bench.set_tasks({"vbkb-service": "Running", "vbkb-ai": "Disabled"})

    result = update_bench.update()

    assert result.returncode == 0, _output(result)
    assert update_bench.states() == {"vbkb-service": "Running", "vbkb-ai": "Disabled"}


@only_windows
def test_update_says_what_to_do_when_the_way_back_fails(update_bench):
    update_bench.uv_fails_always.touch()

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 1, output
    assert "By hand" in output
    assert "checkout --force main" in output
    assert "uv sync --frozen --extra mail --extra telegram" in output
    assert "-Setup (step 4) switches them on" in output
    assert "repeat" not in output


@only_windows
@pytest.mark.parametrize("renew", [True, False])
def test_update_with_an_extra_that_cannot_be_installed_goes_back(update_bench, renew):
    """The way back installs what was there before, not the extra that has just failed."""
    commit = update_bench.old if renew else update_bench.new

    result = update_bench.update("-Commit", commit, "-Extra", "half", STAND_IN_NO_HALF="1")

    output = _output(result)
    assert result.returncode == 1, output
    assert "old state is back" in output
    assert update_bench.uv_calls() == [
        f"uv sync --frozen --extra half at {commit}",
        f"uv sync --frozen --extra mail --extra telegram at {update_bench.old}",
    ]
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
@pytest.mark.parametrize(
    ("plan", "fails"),
    [
        (None, False),
        *[(plan, fails) for plan in ("plan", "empty", "unknown") for fails in (False, True)],
    ],
)
def test_update_with_the_wake_task(update_bench, plan, fails):
    """vbkb-wake is switched on again but not started. With the real setup script (the update to
    the present commit) a wake plan renews it, no plan takes it out and an unknown plan leaves it
    alone; a setup that then fails brings the old task back. `None`: the new state's stand-in."""
    before = {"vbkb-service": "Running", "vbkb-ai": "Running", "vbkb-reconcile": "Ready"}
    with_wake = before | {"vbkb-wake": "Ready"}
    update_bench.set_tasks(with_wake)

    def wake_task() -> list[dict]:
        tasks = json.loads(update_bench.tasks_file.read_text(encoding="utf-8-sig"))
        return [task for task in tasks if task["TaskName"] == WAKE]

    present = wake_task()
    answer = {
        None: {},
        "plan": {"STAND_IN_WAKE_LINE": "Mon 04:00"},
        "empty": {},
        "unknown": {"STAND_IN_WAKE_CODE": "3"},
    }[plan]
    commit = () if plan is None else ("-Commit", update_bench.old)

    result = update_bench.update(*commit, STAND_IN_DOCS_CODE="4" if fails else "0", **answer)

    output = _output(result)
    assert result.returncode == int(fails), output
    calls = update_bench.calls()
    assert "start vbkb-wake" not in calls
    # Registered off, the update switches it on at the end.
    assert (f"register {WAKE} enabled=False" in calls) == (plan == "plan")
    assert (f"unregister {WAKE}" in calls) == (plan == "empty")
    if fails and plan in ("plan", "empty"):
        assert f"restore {WAKE}" in calls
    assert ("Wake plan unknown" in output) == (plan == "unknown")
    if plan == "empty" and not fails:
        assert update_bench.states() == before
        return
    assert update_bench.states() == with_wake
    if plan == "plan" and not fails:
        (task,) = wake_task()
        assert [(t["StartBoundary"][11:], t["DaysOfWeek"]) for t in task["Triggers"]] == [
            ("04:00:00", ["Monday"])
        ]
    else:
        assert wake_task() == present


@only_windows
@pytest.mark.parametrize(
    ("waits", "until"), [("end", "stop vbkb-ai"), ("uv", "uv sync"), ("setup", "setup ")]
)
def test_update_interrupted_with_ctrl_c_goes_back(update_bench, waits, until):
    """Ctrl+C while the update waits for the end of vbkb, installs or sets up: the old state comes
    back, no task stays off that was on."""
    states = {"vbkb-service": "Running", "vbkb-ai": "Running", "vbkb-reconcile": "Disabled"}
    update_bench.set_tasks(states)
    lock = None
    if waits == "end":
        lock = locks.take(update_bench.work / run.RUNNING / service.SERVICE_LOCK)
    script = update_bench.code / SCRIPT.name
    # Later the clone may hold the script of the new state.
    sender = update_bench.root / SCRIPT.name
    shutil.copyfile(script, sender)
    try:
        with update_bench.started(until, STAND_IN_WAITS=waits) as process:
            time.sleep(1)
            sent = update_bench.run(sender, "-EndConsole", str(process.pid))
            assert sent.returncode == 0, _output(sent)
            process.wait(timeout=60)
    finally:
        if lock:
            locks.release(lock)

    assert "interrupted" in update_bench.output()
    assert update_bench.states() == states, update_bench.output()
    assert (update_bench.head(), update_bench.branch()) == (update_bench.old, "main")
    assert _git(update_bench.code, "status", "--porcelain") == ""


@only_windows
def test_after_a_killed_update_the_setup_switches_the_tasks_on(update_bench):
    """Window closed, computer restarted: no way back runs and the tasks stay off. The next update
    leaves them so, but says how they are switched on."""
    update_bench.release_with_the_script()
    with update_bench.started("uv sync", STAND_IN_WAITS="uv"):
        pass
    assert set(update_bench.states().values()) == {"Disabled"}

    result = update_bench.update()

    output = _output(result)
    assert result.returncode == 0, output
    assert "nothing changed" in output
    assert ALL_OFF in output
    assert set(update_bench.states().values()) == {"Disabled"}

    result = update_bench.run(update_bench.code / SCRIPT.name, "-Setup")

    assert result.returncode == 0, _output(result)
    assert set(update_bench.states().values()) == {"Ready"}


@only_windows
@pytest.mark.parametrize("to", ["new", "old"])
@pytest.mark.parametrize("on", [True, False])
def test_update_says_at_the_end_that_all_tasks_are_off(update_bench, to, on):
    """Only if really none is on."""
    states = dict.fromkeys(NAMES, "Disabled")
    if on:
        states["vbkb-reconcile"] = "Ready"
    update_bench.set_tasks(states)

    result = update_bench.update("-Commit", getattr(update_bench, to))

    output = _output(result)
    assert result.returncode == 0, output
    assert (ALL_OFF in output.splitlines()[-1]) is not on
    assert update_bench.states() == states


@only_windows
@pytest.mark.parametrize("switched", [True, False])
@pytest.mark.parametrize("on", [True, False])
def test_update_that_gives_up_says_that_all_tasks_are_off(update_bench, switched, on):
    """After a killed update the next one may fail too: the old state or the unchanged code is
    there again, and still no task is on."""
    states = dict.fromkeys(NAMES, "Disabled")
    if on:
        states["vbkb-reconcile"] = "Ready"
    update_bench.set_tasks(states)
    if switched:
        update_bench.uv_fails.touch()
        result = update_bench.update()
    else:
        lock = locks.take(update_bench.work / run.RUNNING / service.SERVICE_LOCK)
        assert lock is not None
        try:
            result = update_bench.update("-WaitSeconds", "1")
        finally:
            locks.release(lock)

    output = _output(result)
    assert result.returncode == 1, output
    assert ("old state is back" if switched else "the code is unchanged") in output
    assert (ALL_OFF in output.splitlines()[-1]) is not on
    assert update_bench.states() == states


@only_windows
def test_update_with_a_location_the_setup_refuses_stops_nothing(update_bench):
    """The setup would end with an error and the update go back again."""
    result = update_bench.update(STAND_IN_LOG_FOLDER="\\\\pretend\\logs")

    assert result.returncode == 1, _output(result)
    assert "machine.log_folder lies on the network" in _output(result)
    assert update_bench.untouched()


@only_windows
def test_the_console_end_goes_only_to_the_process_meant(update_bench):
    """The number of an ended process may be given to another one: the start time tells."""
    script = update_bench.code / SCRIPT.name
    process = subprocess.Popen(
        ["ping", "-n", "60", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        startupinfo=subprocess.STARTUPINFO(
            dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE
        ),
    )
    try:
        other = update_bench.run(script, "-EndConsole", str(process.pid), "-ConsoleBegan", "1")
        mixed = update_bench.run(script, "-EndConsole", str(process.pid), "-Setup")
        time.sleep(1)
        assert process.poll() is None
    finally:
        process.kill()

    assert other.returncode == 1, _output(other)
    assert mixed.returncode == 2, _output(mixed)


@only_windows
def test_update_takes_the_extras_of_the_call(update_bench):
    """Given extras count instead of the ones found; one the target no longer has is reported."""
    result = update_bench.update("-Extra", "half", "mail")

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.uv_calls() == [f"uv sync --frozen --extra half at {update_bench.new}"]
    assert "Extra no longer there in the target, left out: mail" in output


@only_windows
def test_update_with_an_extra_nobody_knows_changes_nothing(update_bench):
    result = update_bench.update("-Extra", "telegramm")

    assert result.returncode == 1, _output(result)
    assert "telegramm" in _output(result)
    assert update_bench.untouched()


@only_windows
def test_update_as_dry_run_changes_nothing(update_bench):
    before = update_bench.states()

    result = update_bench.update("-DryRun")

    output = _output(result)
    assert result.returncode == 0, output
    assert "v0.8.10" in output
    assert update_bench.new in output
    assert "Extras: telegram" in output
    assert "uv sync --frozen --extra telegram" in output
    assert "Trial: nothing changed." in output
    assert update_bench.untouched()
    assert update_bench.states() == before


@only_windows
def test_update_leaves_tasks_of_another_installation_alone(update_bench, tmp_path):
    """The setup would replace tasks of the same name: with those of another code folder the
    update stops before any change."""
    update_bench.set_tasks({"vbkb-service": "Running"}, code=tmp_path / "code folder 2")

    result = update_bench.update()

    assert result.returncode == 1, _output(result)
    assert "another" in _output(result)
    assert "vbkb-service" in _output(result)
    assert update_bench.untouched()


@only_windows
def test_update_gives_up_while_vbkb_still_runs(update_bench):
    """Nothing is killed: after the time limit the tasks run again and nothing is switched."""
    call = f'cmd.exe /d /s /c ""{update_bench.code / "vbkb.cmd"}" "hold" "30""'
    process = subprocess.Popen(call, stdout=subprocess.DEVNULL)
    try:
        result = update_bench.update("-WaitSeconds", "1")
        still_running = process.poll() is None
    finally:
        process.terminate()

    output = _output(result)
    assert result.returncode == 1, output
    assert still_running
    assert str(process.pid) in output
    assert "after 1 s" in output
    assert update_bench.head() == update_bench.old
    assert update_bench.uv_calls() == []
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_waits_for_the_end_of_vbkb(update_bench):
    call = f'cmd.exe /d /s /c ""{update_bench.code / "vbkb.cmd"}" "hold" "12""'
    process = subprocess.Popen(call, stdout=subprocess.DEVNULL)
    result = update_bench.update("-WaitSeconds", "60")

    assert result.returncode == 0, _output(result)
    assert process.poll() is not None
    assert update_bench.head() == update_bench.new


@only_windows
def test_update_ends_what_runs_below_a_task(update_bench):
    """Ending a task may end only conhost.exe, and the program below it would run on until the time
    limit. The update sends Ctrl+C to its console first, then everything ends by itself."""
    script = update_bench.code / SCRIPT.name
    profile = update_bench.root / "profile"
    profile.mkdir()
    # A shell that ignores Ctrl+C hands that down; the Task Scheduler does not.
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    task = subprocess.Popen(
        ["conhost.exe", "--headless", *update_bench.call(script, "-Run", "Service")],
        cwd=update_bench.root,
        env=update_bench.environment(USERPROFILE=str(profile)),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        startupinfo=subprocess.STARTUPINFO(
            dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE
        ),
    )
    try:
        until = time.monotonic() + 60
        while not (update_bench.work / "up").exists():
            assert time.monotonic() < until
            time.sleep(0.2)
        result = update_bench.update("-WaitSeconds", "20", STAND_IN_CONHOST=str(task.pid))
    finally:
        task.kill()

    output = _output(result)
    assert result.returncode == 0, output
    assert update_bench.head() == update_bench.new
    assert update_bench.states() == RUNNING_AGAIN


@only_windows
def test_update_sees_a_held_lock_of_the_work_folder(update_bench):
    """A process whose starter is gone shows neither code folder nor parent; its lock does."""
    lock = locks.take(update_bench.work / run.RUNNING / service.SERVICE_LOCK)
    assert lock is not None
    try:
        result = update_bench.update("-WaitSeconds", "1")
    finally:
        locks.release(lock)

    assert result.returncode == 1, _output(result)
    assert service.SERVICE_LOCK in _output(result)
    assert str(os.getpid()) in _output(result)
    assert update_bench.head() == update_bench.old


@only_windows
@pytest.mark.parametrize(("hold", "enabled"), [("", "True"), ("1", "False")])
def test_setup_registers_the_tasks_switched_off_only_under_an_update(
    bench, location, hold, enabled
):
    """Under an update no task starts before the update is through. An old task goes."""
    bench.write_tasks([_task(OLD_NAMES[0], "Ready")])

    result = bench.run(SCRIPT, "-Setup", "-Config", str(location.config), VBKB_SETUP_HOLD=hold)

    assert result.returncode == 0, _output(result)
    assert bench.calls() == [
        f"unregister {OLD_NAMES[0]}",
        *(f"register {name} enabled={enabled}" for name in NAMES),
    ]
    assert not bench.power_log.exists()


# --- Guard: no Python module names the Task Scheduler ----------------------------------------

TASK_SCHEDULER = re.compile(
    r"schtasks|scheduledtask|schedule\.service|taskschd|shell:startup|\\startup\b"
    r"|vbkb_setup",
    re.IGNORECASE,
)


def mentioned_task_scheduler(text: str) -> list[str]:
    """What in a Python text points to setting up, querying or presupposing the Task Scheduler
    or autostart."""
    return [hit[0] for hit in TASK_SCHEDULER.finditer(text)]


def test_guard_finds_the_means_of_the_task_scheduler():
    test = (
        'subprocess.run(["schtasks", "/create"])\n'
        "# Register-ScheduledTask -TaskName x\n"
        'win32com.client.Dispatch("Schedule.Service")\n'
        'ORT = "shell:startup"\n'
        'SKRIPT = "vbkb_setup.ps1"\n'
    )
    assert mentioned_task_scheduler(test) == [
        "schtasks",
        "ScheduledTask",
        "Schedule.Service",
        "shell:startup",
        "vbkb_setup",
    ]
    assert mentioned_task_scheduler('"""Gestartet von außen; die Aufgabenplanung."""') == []


def test_no_python_module_names_the_task_scheduler():
    """The program is only started and ends; setting up, querying and presupposing the Task
    Scheduler appears only in the setup path."""
    discoveries = {
        file.relative_to(CODE_FOLDER).as_posix(): hit
        for file in sorted((CODE_FOLDER / "vbkb").rglob("*.py"))
        if (hit := mentioned_task_scheduler(file.read_text(encoding="utf-8")))
    }
    assert discoveries == {}
