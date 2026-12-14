param([Parameter(Mandatory)][string]$Stage,[Parameter(Mandatory)][string]$Python)
$ErrorActionPreference='Stop'
$field=Join-Path $Stage 'field'
New-Item -ItemType Directory -Path $field | Out-Null
$exe=Join-Path $field 'FieldLab.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /platform:x64 /optimize+ /debug- /codepage:65001 /r:System.Web.Extensions.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll "/out:$exe" "$PSScriptRoot\field\FieldLab.cs"
if ($LASTEXITCODE) {throw 'Compilation failed'}
Copy-Item -LiteralPath "$PSScriptRoot\field\start.html" -Destination $field
foreach($mode in '--seed','--verify'){
    $dest=if($mode -eq '--seed'){$field}else{Join-Path $Stage 'field-test'}
    & $Python -c "import subprocess,sys;subprocess.run(sys.argv[1:],timeout=60,check=True)" $exe $mode $dest
    if($LASTEXITCODE){throw "$mode failed"}
}
$assembly=[Reflection.Assembly]::ReflectionOnlyLoad([IO.File]::ReadAllBytes($exe))
if($assembly.GetManifestResourceNames().Count){throw "Unexpected resource"}
foreach($ref in $assembly.GetReferencedAssemblies()){
    if($ref.Name -notin 'mscorlib','System','System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions','System.Xml','System.Xml.Linq','System.IO.Compression','System.IO.Compression.FileSystem'){throw $ref.Name}
}
& $Python -B -X utf8 "$PSScriptRoot\checks\audit_field.py" $field
if($LASTEXITCODE){throw 'Field audit failed'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($field,"$Stage\labnoc-public-x64.zip")
