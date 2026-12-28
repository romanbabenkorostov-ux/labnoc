param(
    [Parameter(Mandatory)] [string] $Python,
    [Parameter(Mandatory)] [string] $Stage,
    [Parameter(Mandatory)] [string] $BuildVersion,
    [string] $ISCC = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $out = Join-Path $Stage 'release'
    if (Test-Path $out) { throw "Для нового выпуска выберите отдельный каталог сборки: $Stage" }
    New-Item -ItemType Directory -Force $out | Out-Null
    $app = Join-Path $Stage 'dist\soilcontrol'
    & $Python -m PyInstaller --onedir --windowed --name soilcontrol --noconfirm --paths . --exclude-module tkinter --collect-data pptx --collect-data docx --distpath "$Stage\dist" --workpath "$Stage\work" --specpath $Stage --add-data "${PSScriptRoot}/docs/methods.xlsx:docs" --add-data "${PSScriptRoot}/docs/methods.html:docs" --add-data "${PSScriptRoot}/labnoc/migrations:labnoc/migrations" --add-data "${PSScriptRoot}/labnoc/odses-context.jsonld:labnoc" --add-data "${PSScriptRoot}/labnoc/catalog-designs.json:labnoc" --add-data "${PSScriptRoot}/labnoc/sfedu-terms.json:labnoc" --add-data "${PSScriptRoot}/labnoc/kek-design.json:labnoc" --add-data "${PSScriptRoot}/spec/report-2025-section-2-1.json:spec" --hidden-import sqlalchemy.dialects.sqlite --hidden-import alembic.ddl.sqlite labnoc/desktop.py
    if ($LASTEXITCODE) { throw "Ошибка PyInstaller" }
    & $Python -m checks.prepare_windows_sample "$app\sample"
    if ($LASTEXITCODE) { throw "Ошибка подготовки примера" }
    & $Python -m checks.prepare_windows_catalog "$PSScriptRoot\experiments" "$app\_internal\catalog"
    if ($LASTEXITCODE) { throw "Ошибка сборки полного каталога SQLite/KMZ" }
    & "$PSScriptRoot\build_field.ps1" -Stage $Stage -Python $Python
    Copy-Item -LiteralPath "$Stage\field" -Destination "$app\field" -Recurse
    $education = Join-Path $app 'sample\education'
    foreach ($entry in Get-ChildItem -LiteralPath $app -Recurse -Force) {
        if ($entry.FullName.StartsWith($education + '\') -or
            ($entry.DirectoryName -eq $app -and $entry.Extension -eq '.html')) { continue }
        if ($entry.Name -match '[^\x20-\x7E]') { throw "Недопустимое имя в поставке: $($entry.Name)" }
    }
    & $ISCC "/DBuildVersion=$BuildVersion" "/DAppDir=$app" "/DReleaseDir=$out" labnoc_setup.iss
    if ($LASTEXITCODE) { throw "Ошибка Inno Setup" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($app, "$out\soilcontrol-portable-x64.zip")
    Get-ChildItem $out -File -Include *.zip,*.exe -Recurse | Get-FileHash -Algorithm SHA256 | ForEach-Object {
        "$($_.Hash)  $([IO.Path]::GetFileName($_.Path))"
    } | Out-File "$out\SHA256.txt" -Encoding utf8
} finally { Pop-Location }
