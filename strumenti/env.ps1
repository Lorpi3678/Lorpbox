# Tiene dentro questa cartella tutto cio che gli strumenti scrivono (cache, temporanei, bytecode).
$r = $PSScriptRoot
$env:TMP = "$r\tmp"; $env:TEMP = "$r\tmp"
$env:PIP_CACHE_DIR = "$r\cache\pip"
$env:npm_config_cache = "$r\cache\npm"
$env:PYTHONPYCACHEPREFIX = "$r\cache\pycache"
$env:PYINSTALLER_CONFIG_DIR = "$r\cache\pyinstaller"
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:PYTHONUTF8 = '1'
$env:LORPBOX_DATA = "$r\tmp\dati"      # chi prova dal codice non scrive in %APPDATA% ne accanto al codice
$py = "$r\venv\Scripts\python.exe"
