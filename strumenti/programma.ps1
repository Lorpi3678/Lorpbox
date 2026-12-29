# Costruisce il programma in $work\dist\Lorpbox. Lo usano build.ps1 e installatore.ps1, che preparano $root, $work e $py.
New-Item -ItemType Directory -Force -Path "$work\pezzi" | Out-Null
# Non quello di imageio-ffmpeg, che serve solo a chi lavora sul codice: di quello non si possono dare tutti i sorgenti.
$ff = & $py -B "$PSScriptRoot\ffmpeg.py" "$PSScriptRoot\cache\ffmpeg" "$work\pezzi\ffmpeg"
if ($LASTEXITCODE) { throw "ffmpeg non compilato: $ff" }
Copy-Item -LiteralPath $ff -Destination "$work\pezzi\ffmpeg.exe" -Force
# fpcalc (AcoustID): quello ufficiale, con i sorgenti che la sua licenza chiede.
$fp = & $py -B "$PSScriptRoot\fpcalc.py" "$PSScriptRoot\cache\fpcalc" "$work\pezzi\fpcalc"
if ($LASTEXITCODE) { throw "fpcalc non preparato: $fp" }
& $py -B "$PSScriptRoot\icona.py" "$work\pezzi\lorpbox.ico"
& $py -B "$PSScriptRoot\motore.py" "$work\pezzi\motore" "$work\pezzi\motore_moduli.py"
if ($LASTEXITCODE) { throw "Motore dei download non preparato" }
# Nome e versione nelle proprieta di Lorpbox.exe: un programma anonimo insospettisce gli antivirus.
$ver = [regex]::Match([IO.File]::ReadAllText("$root\app\server.py"), '(?m)^VERSION = "([\d.]+)"').Groups[1].Value
$num = (($ver -split '\.') + 0, 0, 0)[0..3] -join ', '
Set-Content -Path "$work\pezzi\versione.txt" -Encoding ASCII -Value @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($num), prodvers=($num)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Lorpbox'), StringStruct('ProductName', 'Lorpbox'), StringStruct('FileDescription', 'Lorpbox'),
      StringStruct('FileVersion', '$ver'), StringStruct('ProductVersion', '$ver'),
      StringStruct('InternalName', 'Lorpbox'), StringStruct('OriginalFilename', 'Lorpbox.exe'), StringStruct('LegalCopyright', 'AGPL-3.0')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ])
"@

& $py -m PyInstaller --noconfirm --clean --onedir --windowed --name Lorpbox --log-level ERROR `
  --icon "$work\pezzi\lorpbox.ico" --version-file "$work\pezzi\versione.txt" --distpath "$work\dist" --workpath "$work\work" --specpath "$work" `
  --paths "$root\app" --paths "$work\pezzi" --hidden-import motore_moduli --add-data "$work\pezzi\motore;motore" --add-data "$root\app\web;web" --add-data "$root\app\basi;basi" --add-binary "$work\pezzi\ffmpeg.exe;." --add-binary "$fp;." `
  --exclude-module tkinter --exclude-module imageio_ffmpeg --exclude-module scipy --exclude-module onnxruntime.quantization --exclude-module onnxruntime.transformers --exclude-module onnxruntime.tools --exclude-module yt_dlp --exclude-module yt_dlp_ejs --exclude-module setuptools --exclude-module PyInstaller `
  "$root\app\main.py"
if ($LASTEXITCODE) { throw "PyInstaller non riuscito ($LASTEXITCODE)" }

# dj-claude (programma a parte) con il suo Node: serve alla scheda Basi. Solo i pezzi per Windows.
function Copy-Basi($dest) {
  $dj = "$PSScriptRoot\dj-claude"
  if (-not (Test-Path "$dj\node_modules\dj-claude")) { "Senza dj-claude: la scheda Basi restera spenta (npm ci in strumenti\dj-claude)."; return }
  robocopy $dj $dest /MIR /R:5 /W:2 /XF *.darwin-* *.linux-* *.win32-arm64-* *.map node.exe /NFL /NDL /NJH /NJS /NP | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "Copia di dj-claude non riuscita: chiudi Lorpbox e riprova" }
  $node = (Get-Command node -ErrorAction SilentlyContinue).Source
  if (-not $node) { $node = "$env:USERPROFILE\scoop\apps\nodejs-lts\current\node.exe" }
  Copy-Item -LiteralPath $node -Destination "$dest\node.exe" -Force
}