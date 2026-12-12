param([Parameter(Mandatory)][string]$Application, [Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $Work) { throw "Для проверки нужен новый рабочий каталог" }
Copy-Item -LiteralPath (Join-Path $Application 'Пример') -Destination $Work -Recurse
$exe = Join-Path $Application 'ПочваКонтроль.exe'
foreach ($mode in '--verify-package','--verify-restart') {
    $p = Start-Process -FilePath $exe -ArgumentList "$mode `"$Work`"" -WindowStyle Hidden -PassThru
    if (-not $p.WaitForExit(90000)) { $p.Kill(); throw "Превышено время проверки $mode" }
    if ($p.ExitCode -ne 0) { throw "Ошибка $mode, код процесса $($p.ExitCode)" }
}
foreach ($name in 'проверка.json','перезапуск.json','Карточка.html','Выборка.xlsx') {
    Get-Item -LiteralPath (Join-Path $Work $name) | Select-Object Name,Length
}
