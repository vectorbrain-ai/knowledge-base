[CmdletBinding()]
param([string]$Setup)
$ErrorActionPreference = 'Stop'

# Only for Claude Code (Claude subscription); opencode reads the distributor itself.
# Brings the skills from the skills distributor (<memory>\Skills) to ~\.claude\skills at every
# session start. Called by the SessionStart hook with the path of setup.json
# (<config folder>\setup.json); the distributor is its field "distributor", otherwise the
# one remembered from the last good run (~\.claude\vbkb\distributor.txt).
#
# - Folders in the distributor starting with "_" or "." are not skills and are never copied.
# - Every copied skill gets the file .vbkb-managed with the fingerprint of the copy.
# - Changed in the distributor: replaced; the old copy goes to <config folder>\backup\.
# - Changed here by the user (fingerprint differs from .vbkb-managed): left alone, said once per
#   state of the distributor. Delete the folder to get the standard back.
# - A skill here without .vbkb-managed is the user's own: never touched.
# - Gone from the distributor: moved to the backup, unless changed here.
# - Nothing is deleted. Distributor unreachable: nothing happens, silently.
# Lines on the standard output reach Claude.

function Get-Base   { Join-Path $env:USERPROFILE '.claude\vbkb' }
function Get-Local  { Join-Path $env:USERPROFILE '.claude\skills' }
function Get-Marker { '.vbkb-managed' }
function Get-Today  { Get-Date -Format 'yyyy-MM-dd' }

function Write-Utf8([string]$Path, [string]$Text) {
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false)))
}
function Read-Text([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $null }
    try { return ([System.IO.File]::ReadAllText($Path)).Trim() } catch { return $null }
}
function Read-Json([string]$Path) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $null }
    try { return ([System.IO.File]::ReadAllText($Path) | ConvertFrom-Json) } catch { return $null }
}
function Get-Fingerprint([string]$Folder) {
    # SHA-256 over relative path and content of every file, without the marker.
    if (-not (Test-Path -LiteralPath $Folder)) { return $null }
    # Same form as FullName of the files below; Resolve-Path would put the provider in front of
    # a network path (\\server\share) and Substring would break.
    $root = (Get-Item -LiteralPath $Folder).FullName
    $sb = New-Object System.Text.StringBuilder
    Get-ChildItem -LiteralPath $root -Recurse -File |
        Where-Object { $_.Name -ne (Get-Marker) } |
        ForEach-Object { [pscustomobject]@{ Rel = $_.FullName.Substring($root.Length).TrimStart('\', '/').Replace('\', '/'); Full = $_.FullName } } |
        Sort-Object { $_.Rel.ToLowerInvariant() } |
        ForEach-Object { [void]$sb.AppendLine("$($_.Rel)|$((Get-FileHash -LiteralPath $_.Full -Algorithm SHA256).Hash)") }
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($sb.ToString())
    $stream = New-Object System.IO.MemoryStream(, $bytes)
    try { return (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash } finally { $stream.Dispose() }
}
function Get-FreeName([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $Path }
    $n = 2
    while (Test-Path -LiteralPath "$Path-$n") { $n++ }
    return "$Path-$n"
}
function Move-Folder([string]$From, [string]$To) {
    # Move-Item; across drives copy and remove.
    $parent = Split-Path -Parent $To
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    try { Move-Item -LiteralPath $From -Destination $To }
    catch {
        if (Test-Path -LiteralPath $To) { throw }
        Copy-Item -LiteralPath $From -Destination $To -Recurse
        Remove-Item -LiteralPath $From -Recurse -Force
    }
}
function Move-ToBackup([string]$SkillDir, [string]$Backup) {
    $target = Get-FreeName (Join-Path $Backup "$(Split-Path -Leaf $SkillDir).$(Get-Today)")
    Move-Folder -From $SkillDir -To $target
    return $target
}
function Install-Skill([string]$From, [string]$To, [string]$Backup) {
    # Copy completely to a temporary folder first (Claude must never see half a skill), then put
    # the old copy into the backup and the new one in its place; if that fails, the old one comes back.
    $ready = Join-Path ([System.IO.Path]::GetTempPath()) ('vbkb-' + [guid]::NewGuid().ToString('N'))
    $saved = $null
    try {
        Copy-Item -LiteralPath $From -Destination $ready -Recurse
        if (Test-Path -LiteralPath $To) { $saved = Move-ToBackup -SkillDir $To -Backup $Backup }
        try { Move-Folder -From $ready -To $To }
        catch {
            if ($saved -and -not (Test-Path -LiteralPath $To)) { Move-Item -LiteralPath $saved -Destination $To }
            throw
        }
    } finally {
        if (Test-Path -LiteralPath $ready) { Remove-Item -LiteralPath $ready -Recurse -Force }
    }
    Write-Utf8 (Join-Path $To (Get-Marker)) (Get-Fingerprint $To)
}
function Test-SaidOnce([string]$Key, [string]$Value) {
    # True if this message was already given for this state; otherwise remembers it.
    $file = Join-Path (Get-Base) 'said.json'
    $said = @{}
    $o = Read-Json $file
    if ($o) { foreach ($p in $o.PSObject.Properties) { $said[$p.Name] = [string]$p.Value } }
    if ($said[$Key] -eq $Value) { return $true }
    $said[$Key] = $Value
    Write-Utf8 $file ($said | ConvertTo-Json)
    return $false
}

function Invoke-Sync([string]$Setup) {
    $base = Get-Base
    $remembered = Join-Path $base 'distributor.txt'
    $cfg = Read-Json $Setup
    $distributor = if ($cfg -and $cfg.distributor) { [string]$cfg.distributor } else { Read-Text $remembered }
    if (-not $distributor -or -not (Test-Path -LiteralPath $distributor)) { return }

    $skills = @(Get-ChildItem -LiteralPath $distributor -Directory |
        Where-Object { -not $_.Name.StartsWith('_') -and -not $_.Name.StartsWith('.') -and (Test-Path -LiteralPath (Join-Path $_.FullName 'SKILL.md')) })
    if ($skills.Count -eq 0) {
        "There is no skill in the skills distributor $distributor (empty or wrong path?). Nothing synced, nothing moved."
        return
    }
    $state = Read-Text (Join-Path $distributor '_stand.txt')
    if (-not $state) { $state = 'unknown' }
    $backup = if ($Setup) { Join-Path (Split-Path -Parent $Setup) 'backup' } else { Join-Path $base 'backup' }
    $local = Get-Local
    if (-not (Test-Path -LiteralPath $local)) { New-Item -ItemType Directory -Path $local -Force | Out-Null }

    $names = @()
    foreach ($s in $skills) {
        $names += $s.Name
        $here = Join-Path $local $s.Name
        $marker = Join-Path $here (Get-Marker)
        if (-not (Test-Path -LiteralPath $here)) { Install-Skill -From $s.FullName -To $here -Backup $backup; continue }
        if (-not (Test-Path -LiteralPath $marker)) {
            if (-not (Test-SaidOnce "own:$($s.Name)" $state)) {
                "Your own skill $($s.Name) has the name of a shipped skill; it is left as it is and the shipped one is not installed."
            }
            continue
        }
        $installed = Read-Text $marker
        if ((Get-Fingerprint $here) -ne $installed) {
            if (((Get-Fingerprint $s.FullName) -ne $installed) -and -not (Test-SaidOnce "changed:$($s.Name)" $state)) {
                "Skill $($s.Name) was changed on this computer and is left as it is; the shipped version is newer (state $state). To get it: delete the folder $here, the next start brings it."
            }
            continue
        }
        if ((Get-Fingerprint $s.FullName) -ne $installed) { Install-Skill -From $s.FullName -To $here -Backup $backup }
    }
    foreach ($d in (Get-ChildItem -LiteralPath $local -Directory)) {
        $marker = Join-Path $d.FullName (Get-Marker)
        if ($names -contains $d.Name -or -not (Test-Path -LiteralPath $marker)) { continue }
        if ((Get-Fingerprint $d.FullName) -ne (Read-Text $marker)) {
            if (-not (Test-SaidOnce "gone:$($d.Name)" $state)) {
                "Skill $($d.Name) is no longer shipped, but was changed on this computer; it is left as it is."
            }
            continue
        }
        $to = Move-ToBackup -SkillDir $d.FullName -Backup $backup
        "Skill $($d.Name) is no longer shipped; it was moved to $to."
    }
    Write-Utf8 (Join-Path $base 'skill-state.txt') $state
    Write-Utf8 $remembered $distributor
}

if ($MyInvocation.InvocationName -ne '.') {
    try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
    try { Invoke-Sync -Setup $Setup } catch { "Skill sync stopped: $($_.Exception.Message)" }
    exit 0
}
