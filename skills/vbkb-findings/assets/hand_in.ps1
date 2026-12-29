[CmdletBinding()]
param([Parameter(Mandatory)][string]$Setup)
$ErrorActionPreference = 'Stop'

# Hands in the findings in <temp>\vbkb_findings.json through the inbox and prints their ids.
# Everything that changes stands in that file: Claude Code keeps a yes only for exactly the same
# command. On Linux: hand_in.py.

$settings = [IO.File]::ReadAllText($Setup) | ConvertFrom-Json
$inbox = if ($settings.inbox) { $settings.inbox } else { Join-Path $settings.memory '_Requests' }
if (-not (Test-Path -LiteralPath $inbox)) { throw 'inbox not reachable' }
$list = Join-Path $settings.temp 'vbkb_findings.json'

$data = [IO.File]::ReadAllText($list) | ConvertFrom-Json
if ($data -is [array] -or $data.findings -isnot [array]) { throw 'not a list' }
if ($data.dossier_id -cnotmatch '^\w+$') { throw 'dossier_id wrong' }
foreach ($item in $data.findings) {
    if ($item.id -ceq 'NEW') {
        do { $item.id = [guid]::NewGuid().ToString('N').Substring(0, 6) } until ($item.id -match '[a-f]')
    }
    $count = switch -CaseSensitive ($item.kind) { 'contradiction' { 2 } 'unclear' { 1 } default { 0 } }
    $bad = @($item.places | Where-Object {
            -not $_.rel_path -or $_.value -isnot [string] -or -not $_.value.Trim() })
    if ($item.id -cnotmatch '^(?=.*[a-f])[0-9a-f]{6}$' -or -not $item.subject -or $bad.Count -or
        $item.places -isnot [array] -or $item.places.Count -ne $count) {
        throw "id, subject, kind or places wrong: $($item.subject)"
    }
}

# Written anew instead of passed on: ConvertFrom-Json also reads what is no valid JSON, such as a
# line break inside a text, and the scan machine would drop the whole file.
$json = [ordered]@{
    dossier_id = $data.dossier_id
    computer   = $env:COMPUTERNAME
    time       = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
    findings   = $data.findings
} | ConvertTo-Json -Depth 9 -Compress
$folder = Join-Path $inbox 'findings'
[void][IO.Directory]::CreateDirectory($folder)
$name = $data.dossier_id + '_' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json'
$provisional = Join-Path $folder ".$name.tmp"
[IO.File]::WriteAllText($provisional, $json, (New-Object Text.UTF8Encoding $false))
Move-Item -LiteralPath $provisional -Destination (Join-Path $folder $name)
Remove-Item -LiteralPath $list
foreach ($item in $data.findings) { "$($item.id) $($item.subject)" }
