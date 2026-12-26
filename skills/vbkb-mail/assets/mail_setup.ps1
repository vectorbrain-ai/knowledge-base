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
$OwnPython = Join-Path $Program 'python'
$AddOn = Join-Path $Target 'vbkb-mail.xpi'
$Name = 'de.vectorbrain.vbkb_mail'
# The embeddable package: unpacked, not installed, and all the helper needs. The checksum is in the
# file `python-….zip.spdx.json` next to it.
$PackageUrl = 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip'
$PackageHash = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
$RegistryKey = "HKCU:\Software\Mozilla\NativeMessagingHosts\$Name"

$Texts = @{
    de = @{
        Done = "Fertig. So geht es in Thunderbird weiter:`n" +
            "  1. Rechts oben auf die drei Striche klicken, dann auf `„Add-ons und Themes`“.`n" +
            "  2. Auf das Zahnrad klicken und `„Add-on aus Datei installieren…`“ wählen.`n" +
            "  3. Diese Datei auswählen:`n     {0}"
        NotRegistered = 'In Thunderbird nicht eingetragen (Testlauf).'
        Removed = "Fertig. Der Mailassistent ist ausgetragen.`n" +
            "Mails, Antworten, Einstellungen und Mail-Gedächtnis sind noch da:`n  {0}`n" +
            'Das Add-on entfernen Sie in Thunderbird unter „Add-ons und Themes“.'
        Failed = 'Das hat nicht geklappt: {0}'
        FileMissing = 'Es fehlt {0}. Bitte den Ordner vollständig kopieren.'
        GettingPython = "Der Mailassistent braucht Python 3.14. Es wird jetzt von www.python.org geladen (rund 12 MB).`n" +
            "Es kommt nur in diesen Ordner und wird nicht in Windows installiert:`n  {0}`n" +
            'Das kann ein paar Minuten dauern.'
        WrongPython = '{0} ist kein Python 3.14.'
        NoPython = "Python 3.14 ließ sich nicht von www.python.org holen. Bitte die " +
            "Internetverbindung prüfen und die Einrichtung noch einmal starten.`n{0}"
        InUse = 'Der Mailassistent läuft gerade. Bitte Thunderbird schließen und die ' +
            'Einrichtung noch einmal starten.'
        NotOwn = '{0} gehört nicht zum Mailassistenten. Es wurde nichts geändert.'
        NotStarted = "Das Hilfsprogramm startet nicht.`n{0}"
    }
    en = @{
        Done = "Done. Continue in Thunderbird:`n" +
            "  1. Click the three lines at the top right, then `“Add-ons and Themes`”.`n" +
            "  2. Click the gear and choose `“Install Add-on From File…`”.`n" +
            "  3. Select this file:`n     {0}"
        NotRegistered = 'Not registered in Thunderbird (test run).'
        Removed = "Done. The mail assistant is removed.`n" +
            "Mails, answers, settings and the mail memory are still there:`n  {0}`n" +
            'Remove the add-on in Thunderbird under “Add-ons and Themes”.'
        Failed = 'That did not work: {0}'
        FileMissing = '{0} is missing. Please copy the complete folder.'
        GettingPython = "The mail assistant needs Python 3.14. It is now downloaded from www.python.org (about 12 MB).`n" +
            "It only goes into this folder and is not installed in Windows:`n  {0}`n" +
            'This can take a few minutes.'
        WrongPython = '{0} is not Python 3.14.'
        NoPython = "Python 3.14 could not be fetched from www.python.org. Please check the " +
            "internet connection and start the setup again.`n{0}"
        InUse = 'The mail assistant is running. Please close Thunderbird and start the setup again.'
        NotOwn = '{0} does not belong to the mail assistant. Nothing was changed.'
        NotStarted = "The helper does not start.`n{0}"
    }
    es = @{
        Done = "Listo. Continúa en Thunderbird:`n" +
            "  1. Haz clic en las tres rayas de arriba a la derecha y luego en «Complementos y temas».`n" +
            "  2. Haz clic en la rueda dentada y elige «Instalar complemento desde archivo…».`n" +
            "  3. Selecciona este archivo:`n     {0}"
        NotRegistered = 'No registrado en Thunderbird (prueba).'
        Removed = "Listo. El asistente de correo se ha quitado.`n" +
            "Los correos, las respuestas, los ajustes y la memoria de correo siguen ahí:`n  {0}`n" +
            'Quita el complemento en Thunderbird, en «Complementos y temas».'
        Failed = 'No ha funcionado: {0}'
        FileMissing = 'Falta {0}. Copia la carpeta completa.'
        GettingPython = "El asistente de correo necesita Python 3.14. Se descarga ahora de www.python.org (unos 12 MB).`n" +
            "Solo va a esta carpeta y no se instala en Windows:`n  {0}`n" +
            'Puede tardar unos minutos.'
        WrongPython = '{0} no es Python 3.14.'
        NoPython = "No se ha podido descargar Python 3.14 de www.python.org. Comprueba la " +
            "conexión a internet e inicia la instalación de nuevo.`n{0}"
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

function Get-OwnPython {
    # Unpacked next to its final place first: a broken-off run leaves no half Python there.
    $new = Join-Path $Program 'python.new'
    $package = "$new.zip"
    [void][IO.Directory]::CreateDirectory($Program)
    Remove-Leftover $new
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $client = New-Object Net.WebClient
        if ($client.Proxy) {
            $client.Proxy.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials
        }
        $client.DownloadFile($PackageUrl, $package)
        if ((Get-FileHash -LiteralPath $package -Algorithm SHA256).Hash -ne $PackageHash) {
            throw 'SHA-256'
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($package, $new)
        Remove-Leftover $OwnPython
        [IO.Directory]::Move($new, $OwnPython)
    } catch {
        $reason = $_.Exception.GetBaseException().Message
        Remove-Leftover $new
        throw ($Text.NoPython -f $reason)
    } finally {
        Remove-Leftover $package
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
    $file = Join-Path $OwnPython 'python.exe'
    foreach ($candidate in $file, (Find-Program 'python.exe')) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            $found = Resolve-Python $candidate
            if ($found) {
                return $found
            }
        }
    }
    Write-Host ($Text.GettingPython -f $OwnPython)
    Get-OwnPython
    $found = Resolve-Python $file
    if (-not $found) {
        throw ($Text.WrongPython -f $file)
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
            @('-I', '-X', 'utf8', '-c', $PackAddOn, (Join-Path $PSScriptRoot 'thunderbird'), "$AddOn.new")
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
    $own = "$Name.json", 'helper\vbkb_mail', 'helper.new', 'helper.old\vbkb_mail',
        'python.new', 'python.new.zip', 'python\python314._pth'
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

# The helper writes UTF-8; the console gets its own encoding back at the end.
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
