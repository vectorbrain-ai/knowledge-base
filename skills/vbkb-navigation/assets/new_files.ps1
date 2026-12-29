[CmdletBinding()]
param([Parameter(Mandatory)][string]$Index, [Parameter(Mandatory)][string]$Folder)
$ErrorActionPreference = 'Stop'

# Names the files of a case folder that came or changed after the scan machine last read it.
# $Index: _Document_Index.md of the case, $Folder: its original folder. Reads only names and times.
# On Linux: new_files.py.

$limit = 20
$most = 30
# Longer there and still not read: probably excluded by the company, so no reason for a request.
$missing = (Get-Date).AddDays(-2)
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$dot = [char]0xB7
$root = '(root folder)', '(stammordner)', ('(carpeta ra' + [char]0xED + 'z)')

function Get-Plain([string]$Text) { $Text.Normalize('FormC').ToLowerInvariant() }

$text = [IO.File]::ReadAllText($Index).Replace("`r", '')
if (-not [IO.Directory]::Exists($Folder)) { throw 'original folder not reachable' }
$state = [regex]::Match($text, '(?m)^(?:As of|Stand|Estado a): (\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)')
if (-not $state.Success) { throw 'no time in the document index' }
$asOf = [datetime]::Parse($state.Groups[1].Value, [Globalization.CultureInfo]::InvariantCulture)

$sections = @{}
foreach ($block in ([regex]::Split($text, '(?m)^## ') | Select-Object -Skip 1)) {
    $heading, $lines = $block -split "`n", 2
    $heading = Get-Plain $heading.Trim()
    if ($root -ccontains $heading) { $heading = '' }
    $incomplete = [regex]::IsMatch($lines, '(?m)^- (Series|Serie): | (and others|u\. a\.|y otros)$')
    $sections[$heading] = @{ lines = (Get-Plain $lines); incomplete = $incomplete }
}

$found = New-Object Collections.Generic.List[object]
$unreadable = 0
$watch = [Diagnostics.Stopwatch]::StartNew()
$folders = New-Object Collections.Generic.Stack[object]
$folders.Push(@('', (New-Object IO.DirectoryInfo $Folder)))
while ($folders.Count -and $watch.Elapsed.TotalSeconds -lt $limit) {
    $relPath, $current = $folders.Pop()
    $section = $sections[(Get-Plain $relPath)]
    if (-not $section) { $section = @{ lines = ''; incomplete = $false } }
    # A file moved here keeps its times, but the folder gets a new one.
    try { $folderTime = $current.LastWriteTime; $entries = $current.GetFileSystemInfos() }
    catch { $unreadable++; continue }
    foreach ($entry in $entries) {
        $path = if ($relPath) { "$relPath/$($entry.Name)" } else { $entry.Name }
        if ($entry -is [IO.DirectoryInfo]) {
            if (-not ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                $folders.Push(@($path, $entry))
            }
            continue
        }
        if ($entry.Name -match '^(~\$|\.)|^(thumbs\.db|desktop\.ini)$') { continue }
        $changed = $entry.LastWriteTime
        $came = if ($entry.CreationTime -gt $changed) { $entry.CreationTime } else { $changed }
        $name = [regex]::Escape((Get-Plain $entry.Name))
        $listed = [regex]::IsMatch($section.lines, "(?m)(^- |: |, )$name(?=[ ,]|`$)")
        if ($listed) {
            if ($changed -gt $asOf) { $found.Add(@($came, 'changed', $path)) }
        } elseif ($came -gt $asOf) {
            $found.Add(@($came, 'new', $path))
        } elseif ($folderTime -gt $asOf -and -not $section.incomplete) {
            $found.Add(@($folderTime, 'new', $path))
        }
    }
}

"last read: $($state.Groups[1].Value)"
$found | Sort-Object { $_[0] } -Descending | Select-Object -First $most | ForEach-Object {
    $kind = if ($_[1] -eq 'new' -and $_[0] -lt $missing) { 'missing' } else { $_[1] }
    "$kind $dot $($_[0].ToString('yyyy-MM-dd HH:mm', [Globalization.CultureInfo]::InvariantCulture)) $dot $($_[2])"
}
if ($found.Count -gt $most) { "and $($found.Count - $most) more" }
if (-not $found.Count) { 'nothing new' }
if ($folders.Count) { "stopped after $limit s, not every folder looked at" }
if ($unreadable) { "not readable: $unreadable" }
