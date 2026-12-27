"""Prepara il motore dei download (yt-dlp) per il programma: i pacchetti ufficiali cosi come sono, e i moduli di Python che usano.

Resta fuori dall'eseguibile: cosi "Aggiorna il motore" lo cambia senza rifare Lorpbox.
Uso: python motore.py <cartella dei pacchetti> <file dei moduli>
"""
import ast
import glob
import importlib.metadata as meta
import os
import subprocess
import sys
import zipfile

out, modules = sys.argv[1:]
version = meta.version("yt-dlp")
folder = os.path.join(out, version)
os.makedirs(folder, exist_ok=True)
subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary=:all:", "-d", folder,
                f"yt-dlp=={version}", f"yt-dlp-ejs=={meta.version('yt-dlp-ejs')}"], check=True)
# Quelli che non usa oggi ma che una versione nuova potrebbe chiedere.
need = {"bz2", "csv", "decimal", "fractions", "gzip", "html", "lzma", "numbers", "queue", "select", "selectors", "statistics", "webbrowser", "concurrent.futures.thread"}
for wheel in glob.glob(os.path.join(folder, "*.whl")):
    with zipfile.ZipFile(wheel) as z:
        for name in z.namelist():
            if name.endswith(".py"):
                for n in ast.walk(ast.parse(z.read(name))):
                    if isinstance(n, ast.Import):
                        need |= {a.name for a in n.names}
                    elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
                        need.add(n.module)
with open(modules, "w", encoding="utf-8") as f:
    f.writelines(f"import {m}\n" for m in sorted(need) if m.split(".")[0] in sys.stdlib_module_names)
