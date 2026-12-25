<#
.SYNOPSIS
Sets up the mail assistant for Thunderbird on this workstation, without admin rights. A person
starts it by double-clicking mail_setup.cmd; starting it again renews the program.

.DESCRIPTION
Puts the helper, its starter and the packed add-on into the target and enters the helper in the
registry for Thunderbird. Nothing is written next to this script: it lies in a skill folder that
gets synced. Exit code 0: done, 1: failed, with the reason.

.PARAMETER Target
Folder instead of %USERPROFILE%\vbkb-mail, for tests. Then nothing is entered in the registry.

.PARAMETER Python
Python 3.14 to use instead of searching for one.

.PARAMETER NoRegister
Leaves the registry alone.

.PARAMETER Remove
Removes program, add-on file and registry entry. Mails, answers, settings and the mail memory
stay.
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [ValidateNotNullOrEmpty()][string]$Target,
    [ValidateNotNullOrEmpty()][string]$Python,
    [switch]$NoRegister,
    [switch]$Remove
)

$ErrorActionPreference = 'Stop'

$Register = -not ($NoRegister -or $Target)
if (-not $Target) {
    $Target = Join-Path $env:USERPROFILE 'vbkb-mail'
} elseif (-not (Split-Path -IsAbsolute $Target)) {
    $Target = Join-Path (Get-Location).Path $Target
}
$Program = Join-Path $Target 'program'
$AddOn = Join-Path $Target 'vbkb-mail.xpi'
$Name = 'de.vectorbrain.vbkb_mail'
$RegistryKey = "HKCU:\Software\Mozilla\NativeMessagingHosts\$Name"

$Texts = @{
    de = @{
        Done = "Fertig. So geht es in Thunderbird weiter:`n" +
            "  1. Im Menü `„Extras`“ auf `„Add-ons und Themes`“ klicken.`n" +
            "  2. Auf das Zahnrad klicken und `„Add-on aus Datei installieren…`“ wählen.`n" +
            "  3. Diese Datei auswählen:`n     {0}"
        NotRegistered = 'In Thunderbird nicht eingetragen (Testlauf).'
        Removed = "Fertig. Der Mailassistent ist ausgetragen.`n" +
            "Mails, Antworten, Einstellungen und Mail-Gedächtnis sind noch da:`n  {0}`n" +
            'Das Add-on entfernen Sie in Thunderbird unter „Add-ons und Themes“.'
        Failed = 'Das hat nicht geklappt: {0}'
        FileMissing = 'Es fehlt {0}. Bitte den Ordner vollständig kopieren.'
        GettingPython = 'Python 3.14 wird installiert. Das kann ein paar Minuten dauern.'
        WrongPython = '{0} ist kein Python 3.14.'
        NoWinget = '„winget“ fehlt. Bitte im Microsoft Store den „App-Installer“ installieren ' +
            'und die Einrichtung noch einmal starten.'
        NoPython = 'Python 3.14 ließ sich nicht installieren. Bitte die Internetverbindung ' +
            'prüfen und die Einrichtung noch einmal starten.'
        InUse = 'Der Mailassistent läuft gerade. Bitte Thunderbird schließen und die ' +
            'Einrichtung noch einmal starten.'
        NotOwn = '{0} gehört nicht zum Mailassistenten. Es wurde nichts geändert.'
        NotStarted = "Das Hilfsprogramm startet nicht.`n{0}"
    }
    en = @{
        Done = "Done. Continue in Thunderbird:`n" +
            "  1. In the menu `“Tools`”, click `“Add-ons and Themes`”.`n" +
            "  2. Click the gear and choose `“Install Add-on From File…`”.`n" +
            "  3. Select this file:`n     {0}"
        NotRegistered = 'Not registered in Thunderbird (test run).'
        Removed = "Done. The mail assistant is removed.`n" +
            "Mails, answers, settings and the mail memory are still there:`n  {0}`n" +
            'Remove the add-on in Thunderbird under “Add-ons and Themes”.'
        Failed = 'That did not work: {0}'
        FileMissing = '{0} is missing. Please copy the complete folder.'
        GettingPython = 'Installing Python 3.14. This can take a few minutes.'
        WrongPython = '{0} is not Python 3.14.'
        NoWinget = '“winget” is missing. Please install “App Installer” from the Microsoft ' +
            'Store and start the setup again.'
        NoPython = 'Python 3.14 could not be installed. Please check the internet connection ' +
            'and start the setup again.'
        InUse = 'The mail assistant is running. Please close Thunderbird and start the setup again.'
        NotOwn = '{0} does not belong to the mail assistant. Nothing was changed.'
        NotStarted = "The helper does not start.`n{0}"
    }
    es = @{
        Done = "Listo. Continúa en Thunderbird:`n" +
            "  1. En el menú «Herramientas», haz clic en «Complementos y temas».`n" +
            "  2. Haz clic en la rueda dentada y elige «Instalar complemento desde archivo…».`n" +
            "  3. Selecciona este archivo:`n     {0}"
        NotRegistered = 'No registrado en Thunderbird (prueba).'
        Removed = "Listo. El asistente de correo se ha quitado.`n" +
            "Los correos, las respuestas, los ajustes y la memoria de correo siguen ahí:`n  {0}`n" +
            'Quita el complemento en Thunderbird, en «Complementos y temas».'
        Failed = 'No ha funcionado: {0}'
        FileMissing = 'Falta {0}. Copia la carpeta completa.'
        GettingPython = 'Instalando Python 3.14. Puede tardar unos minutos.'
        WrongPython = '{0} no es Python 3.14.'
        NoWinget = 'Falta «winget». Instala «Instalador de aplicación» desde Microsoft Store ' +
            'e inicia la instalación de nuevo.'
        NoPython = 'No se ha podido instalar Python 3.14. Comprueba la conexión a internet ' +
            'e inicia la instalación de nuevo.'
        InUse = 'El asistente de correo está en marcha. Cierra Thunderbird e inicia la ' +
            'instalación de nuevo.'
        NotOwn = '{0} no pertenece al asistente de correo. No se ha cambiado nada.'
        NotStarted = "El programa auxiliar no se inicia.`n{0}"
    }
}
$Text = $Texts[(Get-UICulture).TwoLetterISOLanguageName]
if (-not $Text) {
    $Text = $Texts['en']
}

# Python code for `-c`: without double quotes, which PowerShell 5.1 does not pass on.
# The base interpreter, because the application control of Windows can block the copy in a venv.
$FindBase = 'import sys; sys.version_info[:2] == (3, 14) or sys.exit(1); print(sys._base_executable)'
# `Compress-Archive` writes backslashes into the names, which Thunderbird does not understand.
$PackAddOn = @'
import os, sys, zipfile
source, target = sys.argv[1:]
with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False) as add_on:
    for folder, _, names in os.walk(source):
        for name in names:
            path = os.path.join(folder, name)
            add_on.write(path, os.path.relpath(path, source))
'@

# One line for the call, with its own `exit`: cmd reads a batch file while it runs, and a renewal
# may replace it meanwhile. The code page is for a Python path with umlauts.
$Starter = @'
@chcp 65001 <nul >nul
@for /f "usebackq delims=" %%p in ("%~dp0python.txt") do @"%%p" -I -X utf8 "%~dp0helper" & exit /b
'@

# Thunderbird quotes the path for cmd only if it contains a space. Without quotes, a user name
# with `&` would split the command; so the path takes a detour with a space in it.
$Manifest = @"
{
  "name": "$Name",
  "description": "Mail assistant",
  "path": "with space\\..\\start.cmd",
  "type": "stdio",
  "allowed_extensions": ["vbkb-mail@vectorbrain.de"]
}
"@

function Invoke-Program([string]$File, [string[]]$Arguments) {
    # Exit code, standard output and everything the program said.
    $ErrorActionPreference = 'Continue'  # With 'Stop', a line on stderr would end the script.
    try {
        $lines = @(& $File @Arguments 2>&1)
        $code = $LASTEXITCODE
    } catch {
        return @{ Code = 1; Output = ''; All = $_.Exception.Message }
    }
    $output = @($lines | Where-Object { $_ -isnot [Management.Automation.ErrorRecord] })
    return @{
        Code = $code
        Output = ($output -join "`n").Trim()
        All = (@($lines | ForEach-Object { "$_" }) -join "`n").Trim()
    }
}

function Resolve-Python([string]$File) {
    $answer = Invoke-Program $File @('-I', '-X', 'utf8', '-c', $FindBase)
    if ($answer.Code -eq 0) {
        return $answer.Output
    }
}

function Find-Program([string]$File) {
    return Get-Command $File -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty Source
}

function Find-UvPython([string]$Uv) {
    $found = Invoke-Program $Uv @('python', 'find', '--no-project', '--system', '3.14')
    if ($found.Code -eq 0) {
        return Resolve-Python $found.Output
    }
}

function Get-Python {
    if ($Python) {
        $found = Resolve-Python $Python
        if (-not $found) {
            throw ($Text.WrongPython -f $Python)
        }
        return $found
    }
    $onPath = Find-Program 'python.exe'
    if ($onPath) {
        $found = Resolve-Python $onPath
        if ($found) {
            return $found
        }
    }
    $uv = Find-Program 'uv.exe'
    if ($uv) {
        $found = Find-UvPython $uv
        if ($found) {
            return $found
        }
    }
    Write-Host $Text.GettingPython
    if (-not $uv) {
        if (-not (Find-Program 'winget.exe')) {
            throw $Text.NoWinget
        }
        & winget.exe install --exact --id astral-sh.uv --source winget `
            --accept-source-agreements --accept-package-agreements | Out-Host
        # winget changes the PATH of the user, not that of a running program.
        $env:PATH += ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
        $uv = Find-Program 'uv.exe'
        if (-not $uv) {
            throw $Text.NoPython
        }
    }
    & $uv python install 3.14 | Out-Host
    $found = Find-UvPython $uv
    if (-not $found) {
        throw $Text.NoPython
    }
    return $found
}

function Remove-Leftover([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
}

function Rename-Program([string]$From, [string]$To) {
    # Windows refuses this while a program uses the folder; nothing has changed then.
    try {
        [IO.Directory]::Move($From, $To)
    } catch {
        throw $Text.InUse
    }
}

function Write-Swapped([string]$Path, [string]$Content) {
    # UTF-8 without BOM.
    [IO.File]::WriteAllText("$Path.new", $Content)
    Move-Item -LiteralPath "$Path.new" -Destination $Path -Force
}

function Install-Assistant {
    $helper = Join-Path $Program 'helper'
    $new = "$helper.new"
    $old = "$helper.old"
    # A run broken off in the middle of the swap: the old copy is the only good one.
    if ((Test-Path -LiteralPath $old) -and -not (Test-Path -LiteralPath $helper)) {
        Rename-Program $old $helper
    }
    foreach ($file in 'helper\__main__.py', 'thunderbird\manifest.json') {
        if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $file))) {
            throw ($Text.FileMissing -f (Join-Path $PSScriptRoot $file))
        }
    }
    $pythonFile = Get-Python
    [void][IO.Directory]::CreateDirectory($Program)
    Remove-Leftover $new
    Remove-Leftover $old

    # Until the swap the old state stays; if something fails after it, the next run completes it.
    try {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'helper') -Destination $new -Recurse
        $env:VBKB_MAIL_HOME = $Target
        $check = Invoke-Program $pythonFile @('-I', '-B', '-X', 'utf8', $new, 'check')
        if ($check.Code -ne 0) {
            throw ($Text.NotStarted -f $check.All)
        }
        $packed = Invoke-Program $pythonFile `
            @('-I', '-c', $PackAddOn, (Join-Path $PSScriptRoot 'thunderbird'), "$AddOn.new")
        if ($packed.Code -ne 0) {
            throw $packed.All
        }
        if (Test-Path -LiteralPath $helper) {
            Rename-Program $helper $old
        }
    } catch {
        $reason = $_
        Remove-Leftover $new
        Remove-Leftover "$AddOn.new"
        throw $reason
    }
    try {
        [IO.Directory]::Move($new, $helper)
    } catch {
        if (Test-Path -LiteralPath $old) {
            [IO.Directory]::Move($old, $helper)
        }
        throw
    }
    Write-Swapped (Join-Path $Program 'python.txt') "$pythonFile`n"
    Write-Swapped (Join-Path $Program 'start.cmd') (($Starter -replace "`r?`n", "`r`n") + "`r`n")
    $manifestFile = Join-Path $Program "$Name.json"
    Write-Swapped $manifestFile $Manifest
    Move-Item -LiteralPath "$AddOn.new" -Destination $AddOn -Force
    if ($Register) {
        New-Item -Path $RegistryKey -Value $manifestFile -Force | Out-Null
    }
    # Whatever is still open in there goes with the next run.
    Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue

    Write-Host ($Text.Done -f $AddOn)
    if (-not $Register) {
        Write-Host $Text.NotRegistered
    }
}

function Test-OwnProgram {
    # Empty or without a finished helper: a first run that was broken off.
    $own = "$Name.json", 'helper\vbkb_mail', 'helper.new', 'helper.old\vbkb_mail'
    return -not (Get-ChildItem -LiteralPath $Program -Force) -or
        ($own | Where-Object { Test-Path -LiteralPath (Join-Path $Program $_) })
}

function Remove-Assistant {
    # A name of our own: what lies there is deleted without a look inside.
    $old = Join-Path $Target "$Name.old"
    Remove-Leftover $old
    if (Test-Path -LiteralPath $Program) {
        Rename-Program $Program $old
    }
    if ($Register -and (Test-Path -LiteralPath $RegistryKey)) {
        Remove-Item -LiteralPath $RegistryKey
    }
    Remove-Leftover $AddOn
    Remove-Leftover $old
    Write-Host ($Text.Removed -f $Target)
}

# uv and the helper write UTF-8; the console gets its own encoding back at the end.
$encoding = [Console]::OutputEncoding
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$status = 0
try {
    if ((Test-Path -LiteralPath $Program) -and -not (Test-OwnProgram)) {
        throw ($Text.NotOwn -f $Program)
    }
    if ($Remove) {
        Remove-Assistant
    } else {
        Install-Assistant
    }
} catch {
    Write-Host ($Text.Failed -f $_.Exception.Message)
    $status = 1
} finally {
    [Console]::OutputEncoding = $encoding
}
exit $status
