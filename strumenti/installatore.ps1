# Crea l'installatore per Windows in "uscita". Servono Python 3.13 e Node; il resto se lo prepara da solo.
# Il compilatore e quello di .NET Framework, gia dentro Windows: niente altro da installare.
param([string]$Versione, [string]$Python)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
$root = Split-Path $PSScriptRoot
$work = "$PSScriptRoot\build"
$usc = "$root\uscita"
$scritta = [regex]::Match([IO.File]::ReadAllText("$root\app\server.py"), '(?m)^VERSION = "([\d.]+)"').Groups[1].Value
if (-not $Versione) { $Versione = $scritta }
elseif ([IO.File]::ReadAllText("$root\app\server.py") -match '(?m)^BETA = True') { throw "La $Versione e ancora beta: metti BETA = False in app\server.py prima di pubblicarla" }
if ($Versione -ne $scritta) { throw "Versione $Versione, ma app\server.py dice $scritta" }
New-Item -ItemType Directory -Force -Path $env:TMP, $usc | Out-Null
if ($Python) { $py = $Python }
elseif (-not (Test-Path $py)) {
  python -m venv "$PSScriptRoot\venv"
  & $py -m pip install --quiet -r "$PSScriptRoot\requirements.txt"
  if ($LASTEXITCODE) { throw "Pacchetti di Python non installati" }
}
if (-not (Test-Path "$PSScriptRoot\dj-claude\node_modules\dj-claude")) {
  Push-Location "$PSScriptRoot\dj-claude"
  npm.cmd ci --no-audit --no-fund
  $bad = $LASTEXITCODE
  Pop-Location
  if ($bad) { throw "dj-claude non installato" }
}

. "$PSScriptRoot\programma.ps1"
$app = "$work\dist\Lorpbox"
Copy-Basi "$app\dj-claude"
# Gli elenchi di pip riportano le cartelle del computer che costruisce: non servono e non devono uscire.
Get-ChildItem -LiteralPath "$app\_internal" -Recurse -File | Where-Object Name -in RECORD, direct_url.json | Remove-Item -Force   # non -Include: con -LiteralPath Windows PowerShell 5.1 lo ignora e cancella tutto
if (-not (Test-Path "$app\_internal\ffmpeg.exe")) { throw "Programma incompleto: manca _internal" }

# I testi delle licenze di cio che finisce dentro l'installatore.
$lic = "$app\Licenze"
New-Item -ItemType Directory -Force -Path $lic | Out-Null
Copy-Item -LiteralPath "$root\LICENSE", "$root\LICENZE-DI-TERZI.md" -Destination $lic
Copy-Item -Path "$PSScriptRoot\licenze\*.txt" -Destination $lic      # quelli che i pacchetti di pip non portano con se
Copy-Item -Path "$work\pezzi\ffmpeg\*.txt", "$work\pezzi\fpcalc\*.txt" -Destination $lic
Add-Content -LiteralPath "$lic\ffmpeg.txt" -Encoding ASCII -Value "", "SHA-256 of ffmpeg.exe", "  $((Get-FileHash -LiteralPath "$app\_internal\ffmpeg.exe" -Algorithm SHA256).Hash)"
$pyLic = Join-Path (& $py -c "import sys; print(sys.base_prefix)") 'LICENSE.txt'
Copy-Item -LiteralPath $pyLic -Destination "$lic\python.txt"
$site = & $py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
foreach ($d in Get-ChildItem -LiteralPath $site -Directory -Filter *.dist-info) {
  $texts = Get-ChildItem -LiteralPath $d.FullName -Recurse -File | Where-Object Name -match '^(LICEN[CS]E|COPYING|NOTICE)'
  $n = 0
  foreach ($t in $texts) { $n++; Copy-Item -LiteralPath $t.FullName -Destination "$lic\$($d.Name -replace '\.dist-info$')$(if ($n -gt 1) { "-$n" }).txt" }
}
Copy-Item -LiteralPath "$site\onnxruntime\LICENSE" -Destination "$lic\onnxruntime.txt"
Copy-Item -LiteralPath "$site\onnxruntime\ThirdPartyNotices.txt" -Destination "$lic\onnxruntime-ThirdPartyNotices.txt"
$nodeLic = Join-Path (Split-Path (Get-Command node).Source) 'LICENSE'
Copy-Item -LiteralPath $nodeLic -Destination "$lic\node.txt"

$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$src = "$PSScriptRoot\installatore"
Set-Content -Path "$work\versione.cs" -Encoding ASCII -Value @"
[assembly: System.Reflection.AssemblyVersion("$Versione.0")]
static class Build { public const string Version = "$Versione"; }
"@
function Compile($out, $extra) {
  & $csc /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 "/win32icon:$work\pezzi\lorpbox.ico" "/win32manifest:$src\Setup.manifest" `
    /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:Microsoft.CSharp.dll "/out:$out" @extra "$src\Setup.cs" "$work\versione.cs"
  if ($LASTEXITCODE) { throw "Installatore non compilato" }
}
Compile "$app\Disinstalla.exe" @()
& $py -B -c "import shutil,sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" "$work\programma" $app
if ($LASTEXITCODE) { throw "Archivio non creato" }
$setup = "$usc\Lorpbox-Setup-$Versione.exe"
Compile $setup @("/resource:$work\programma.zip,programma.zip")
Copy-Item -Path "$work\pezzi\ffmpeg\ffmpeg-sorgenti-*.zip", "$work\pezzi\fpcalc\fpcalc-sorgenti-*.zip" -Destination $usc      # la GPL e la LGPL li vogliono accanto all'installatore
Remove-Item -LiteralPath $work -Recurse -Force
"Pronto: $setup, $([math]::Round((Get-Item $setup).Length / 1MB)) MB"
exit 0
