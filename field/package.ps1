param([Parameter(Mandatory)][string]$Stage,[Parameter(Mandatory)][string]$Python,
      [string]$Slides="$PSScriptRoot\..\docs\LabNOC-Field.pptx")
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Stage){throw 'Use a new staging folder'}
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONOPTIMIZE='0'
& "$PSScriptRoot\..\build_field.ps1" -Stage $Stage -Python $Python
& $Python -B -X utf8 "$PSScriptRoot\package.py" $Stage $Slides
if($LASTEXITCODE){throw 'Public archive review failed'}
Get-FileHash -LiteralPath "$Stage\labnoc-field-2.0.0-x64.zip" | Format-List Hash
