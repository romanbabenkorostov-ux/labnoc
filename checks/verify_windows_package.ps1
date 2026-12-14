param([Parameter(Mandatory)][string]$Application, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Work) { throw "Для проверки нужен новый рабочий каталог" }
Copy-Item -LiteralPath (Join-Path $Application 'sample') -Destination $Work -Recurse
$exe = Join-Path $Application 'soilcontrol.exe'
foreach ($mode in '--verify-package','--verify-restart') {
    $p = Start-Process -FilePath $exe -ArgumentList "$mode `"$Work`"" -WindowStyle Hidden -PassThru
    if (-not $p.WaitForExit(90000)) { $p.Kill(); throw "Превышено время проверки $mode" }
    if ($p.ExitCode -ne 0) { throw "Ошибка $mode, код процесса $($p.ExitCode)" }
}
$cards = @(Get-ChildItem -LiteralPath $Work -File -Filter '*.html' | Where-Object Name -ne 'methods.html')
if ($cards.Count -ne 1 -or $cards[0].BaseName -notmatch '^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$') {
    throw 'Expected one exported UUIDv7 HTML card'
}
foreach ($name in 'check.json','restart.json',$cards[0].Name,'selection.xlsx') {
    Get-Item -LiteralPath (Join-Path $Work $name) | Select-Object Name,Length
}
