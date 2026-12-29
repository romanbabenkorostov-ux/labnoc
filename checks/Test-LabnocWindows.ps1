# Windows PowerShell 5.1. Run beside the private QA fixture, not the live database.
[CmdletBinding(DefaultParameterSetName='Existing')]
param(
    [Parameter(Mandatory, ParameterSetName='Install')][switch]$Install,
    [Parameter(Mandatory, ParameterSetName='Existing')][string]$ExistingExe,
    [string]$WorkRoot = $env:TEMP
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$work = Join-Path $WorkRoot ("LabNOC-QA-" + [guid]::NewGuid())
$work = (New-Item -ItemType Directory -Path $work).FullName
$state = [ordered]@{
    mode = $PSCmdlet.ParameterSetName
    computer = $env:COMPUTERNAME
    windows = [Environment]::OSVersion.VersionString
    started = [DateTime]::UtcNow.ToString('o')
    passed = @()
    result = 'FAIL'
}
function Confirm-LabnocStep([bool]$ok, [string]$name) {
    if (!$ok) { throw "Failed: $name" }
    $state.passed += $name
    Write-Output "OK $name"
}
function Invoke-LabnocCheck([string]$file, [string]$arguments) {
    $p = Start-Process -FilePath $file -ArgumentList $arguments -WorkingDirectory $work -PassThru -WindowStyle Hidden
    if (!$p.WaitForExit(600000)) { throw "Timeout, inspect PID $($p.Id): $arguments" }
    if ($p.ExitCode -ne 0) { throw "Exit $($p.ExitCode): $arguments" }
}
function Read-LabnocCells($archive, [string]$part, [string]$cell) {
    $entry = $archive.GetEntry($part)
    if (!$entry) { throw "Missing $part" }
    $stream = $entry.Open()
    try {
        $xml = New-Object System.Xml.XmlDocument
        $xml.XmlResolver = $null
        $xml.Load($stream)
        foreach ($node in $xml.SelectNodes("//*[local-name()='$cell']")) {
            $values = foreach ($t in $node.SelectNodes(".//*[local-name()='t']")) { $t.InnerText }
            [string]($values -join '')
        }
    } finally { $stream.Dispose() }
}
function Confirm-LabnocCells($cells, [string]$name, [int]$count, [string]$expected) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes(($cells -join "`n"))
        $hash = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '')
        Confirm-LabnocStep ($cells.Count -eq $count -and $hash -eq $expected) "$name / $count cells"
    } finally { $sha.Dispose() }
}

$originalPath = $env:Path
Write-Output "Results: $work"
try {
    if (![Environment]::Is64BitOperatingSystem) { throw 'Windows x64 required' }
    $id = '01a2abcb-bbee-702e-aa46-91d749030c45'
    $files = @{
        'soilcontrol-setup-x64.exe' = 'A49C9E0FD86E48C15AF40B109C8B794DF4079E1E5A646598302871BFBEB96C8A'
        "registry\$id.sqlite" = 'C76B51B1B8DD420F2B7379EFB5D1C536BB7B0E4E6AC9DD64543C11B3B8628586'
        "registry\$id.kmz" = 'E9BAB40E83615D556CBEF646C1077309044BC60E7DED17D71C4A59BE6613E34A'
    }
    foreach ($name in $files.Keys) {
        $hash = (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot $name) -Algorithm SHA256).Hash
        Confirm-LabnocStep ($hash -eq $files[$name]) "SHA256 $name"
    }
    $env:Path = "$env:WINDIR\System32;$env:WINDIR"
    if ($Install) {
        $app = Join-Path $env:LOCALAPPDATA 'Programs\soilcontrol'
        $link = Join-Path ([Environment]::GetFolderPath('Programs')) 'soilcontrol.lnk'
        if ((Test-Path $app) -or (Test-Path $link) -or
            (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\LabnocSoilControl_is1')) {
            throw 'Existing installation detected. Use a fresh Windows profile.'
        }
        Invoke-LabnocCheck "$PSScriptRoot\soilcontrol-setup-x64.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$work\setup.log`""
        $exe = Join-Path $app 'soilcontrol.exe'
        $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
        Confirm-LabnocStep ((Test-Path $link) -and $shortcut.TargetPath -eq $exe) 'Start menu shortcut'
    } else {
        $exe = (Resolve-Path -LiteralPath $ExistingExe).Path
        $app = Split-Path $exe
    }
    $state.exe = (Get-FileHash -LiteralPath $exe).Hash
    Confirm-LabnocStep ($state.exe -eq '9326238B502E8B87444885B1DD1A8A71EF0A66D05136F9120EB9B9EF47752D16') 'SHA256 soilcontrol.exe'
    $demo = Join-Path $work 'sample'
    Copy-Item -LiteralPath "$app\sample" -Destination $demo -Recurse
    foreach ($mode in 'package','restart') {
        Invoke-LabnocCheck $exe "--verify-$mode `"$demo`""
        $file = if ($mode -eq 'package') { 'check.json' } else { 'restart.json' }
        $result = Get-Content -LiteralPath "$demo\$file" -Encoding UTF8 -Raw | ConvertFrom-Json
        Confirm-LabnocStep ($result.kmz -and $result.received_rows -eq 5 -and $result.database -eq "$demo\demo.sqlite") $mode
    }
    $registry = Join-Path $work 'registry'
    [void][IO.Directory]::CreateDirectory($registry)
    foreach ($ext in 'sqlite','kmz') {
        Copy-Item -LiteralPath "$PSScriptRoot\registry\$id.$ext" -Destination $registry
    }
    foreach ($i in 1,2) {
        Invoke-LabnocCheck $exe "--init-workspace `"$registry`""
        foreach ($ext in 'sqlite','kmz') {
            $pairFile = @(Get-ChildItem -LiteralPath $registry -Filter "*.$ext" -File)
            Confirm-LabnocStep ($pairFile.Count -eq 1 -and $pairFile[0].Name -eq "$id.$ext" -and $pairFile[0].Length -gt 0) "Open registry $i $ext"
        }
    }
    $out = Join-Path $work 'report'
    Invoke-LabnocCheck $exe "--sfedu-report `"$registry\$id.sqlite`" `"$out`""
    $expected = 'FB2931340B61A6C53A188F2097A45200578C68C43B6D95509981A23556BBA97C'
    $html = Get-Content -LiteralPath "$out\report-3.4.html" -Encoding UTF8 -Raw
    $cells = foreach ($m in [regex]::Matches($html,'<t[hd]>(.*?)</t[hd]>')) {
        [Net.WebUtility]::HtmlDecode($m.Groups[1].Value)
    }
    Confirm-LabnocCells $cells HTML 375 $expected
    foreach ($file in 'report-3.4.docx','report-3.4.pptx','sources.xlsx') {
        $zip = [IO.Compression.ZipFile]::OpenRead("$out\$file")
        try {
            if ($file.EndsWith('.xlsx')) {
                $cells = Read-LabnocCells $zip 'xl/worksheets/sheet1.xml' c
                Confirm-LabnocCells $cells XLSX 216 'F9E33F9E05583BB28BE600D33150C5C61C4F28766EB32D2A03A858FBE1A581C1'
            } else {
                $parts = if ($file.EndsWith('.docx')) { 'word/document.xml' } else {
                    1..18 | ForEach-Object { "ppt/slides/slide$_.xml" }
                }
                $cells = foreach ($part in $parts) { Read-LabnocCells $zip $part tc }
                Confirm-LabnocCells $cells $file 375 $expected
            }
        } finally { $zip.Dispose() }
    }
    $state.result = 'PASS'
} catch {
    $state.error = $_.Exception.Message
    throw
} finally {
    $env:Path = $originalPath
    $state.finished = [DateTime]::UtcNow.ToString('o')
    $state | ConvertTo-Json | Set-Content -LiteralPath "$work\result.json" -Encoding UTF8
}
