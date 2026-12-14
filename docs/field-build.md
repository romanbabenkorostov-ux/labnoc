# Восстановление и сборка двух поставок

Скачайте [закрытый выпуск](https://github.com/romanbabenkorostov-ux/labnoc/releases/tag/windows-2026.12.14.20). Сравните Get-FileHash с SHA256.txt. Закройте приложение. Сохраните SQLite и одноимённый KMZ рядом друг с другом, workspace.json и самостоятельные файлы полевых опытов. Распакуйте ZIP полностью в новую папку либо запустите установщик. Откройте прежнюю SQLite через «Данные» → «Открыть базу…». Сверьте карточку и иллюстрацию после перезапуска. В полевом модуле используйте «Открыть».

## Сборка

Windows x64, Windows PowerShell, .NET Framework 4.8 с csc.exe, winsqlite3, Python 3.12. Основная сборка требует Inno Setup 6, HTML Help Workshop, каталог experiments, local/ОборудованиеЮФУ.xlsx и материалы истории. Храните эти исходные материалы отдельно от Git.

```powershell
$python = 'D:/labnoc-build-step6/venv/Scripts/python.exe'
& $python -m pip install -r docs/windows-build.txt
./build_windows.ps1 -Python $python -Stage D:/build/new-main -BuildVersion 2026.12.14.20
./checks/verify_windows_package.ps1 -Application D:/build/new-main/dist/soilcontrol -Work D:/build/new-test
```

Выберите новые пути. Основной сценарий включает build_field.ps1. Для отдельной полевой сборки выполните `./build_field.ps1 -Stage D:/build/new-field -Python $python`. Для этого режима достаточно стандартной библиотеки Python и системных компонентов Windows. Проверяются создание и открытие опыта, два прибора, XLSX, JSON, HTML и защита демо. Для проверок профилей дополнительно установите rdflib==7.6.0 в тестовое окружение.

## Граница публикации

Из Stage наружу разрешён только labnoc-public-x64.zip. Основные EXE, ZIP из release, dist, work, журналы и данные проверок остаются закрытыми. Обе SQLite создаются заново. Компилируется только field/FieldLab.cs без PDB, исходных файлов и внутренних ресурсов. Проверяются системные ссылки, список файлов, строки EXE, базы, состав XLSX и HTML. На компьютере используется [SQLite Windows](https://learn.microsoft.com/en-us/windows/apps/develop/data-access/sqlite-data-access) и [установленный .NET Framework](https://learn.microsoft.com/en-us/dotnet/framework/install/versions-and-dependencies). Эти компоненты, зависимости основной программы и инструменты сборки в публичный ZIP не копируются. Разрешение владельца на выпуск относится к готовой программе.

Сборка воспроизводит состав. Случайные UUID демопримера и время создания архивов меняют хеш между сборками. Перед публикацией сравните каждый файл ZIP с прошедшим проверку каталогом field и проверьте SHA-256 фактически загруженных активов.
