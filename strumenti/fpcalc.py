"""Prepara fpcalc.exe (l'impronta di AcoustID) dalla pagina ufficiale di Chromaprint, con cio che chiede la sua licenza.

Il programma e quello ufficiale, non ricompilato. Contiene parti di FFmpeg 8.0: la LGPL chiede di dare anche quei sorgenti, che
finiscono in <uscita>/fpcalc-sorgenti-<versione>.zip, da allegare a ogni release accanto all'installatore; li vanno anche le licenze.
Uso: python fpcalc.py <cartella di lavoro> <cartella di uscita>
"""
import os
import sys
import tarfile
import zipfile

from ffmpeg import fetch

VERSION = "1.6.2"
CHROMA = f"https://github.com/acoustid/chromaprint/releases/download/v{VERSION}/"
BUILD = "https://raw.githubusercontent.com/acoustid/ffmpeg-build/v8.0-1/"          # come Chromaprint compila il suo FFmpeg
PROGRAM = (f"chromaprint-fpcalc-{VERSION}-windows-x86_64.zip", CHROMA, "b74369726676670af3ab0eadff45f960cf969fdf4a87a971ba37eaf8d530e874")
SOURCES = {
    f"chromaprint-{VERSION}.tar.gz": (CHROMA, "d54ada62c16b2db396d3251ec54fc7a58909c163131a1cfcf7fa6407dbc14360"),
    "ffmpeg-8.0.tar.gz": ("https://ffmpeg.org/releases/", "cce1136d38c389e6baaa452d6babc384cb2d3a9406ebe48c36a48f3ee115d8df"),
    "common.sh": (BUILD, "6269e3a06cd0cb9f687aa8a44b023e3e6aa993f8f1f4f728d07dd6d3ad2a258a"),
    "build-windows.sh": (BUILD, "18ccd5db9ce46a18821c6121c88f19a3f995616688f2c87cf29d846e815a40d7"),
}
LICENSES = {
    "chromaprint": (f"chromaprint-{VERSION}.tar.gz", f"chromaprint-{VERSION}/LICENSE.md"), "LGPL-2.1": ("ffmpeg-8.0.tar.gz", "ffmpeg-8.0/COPYING.LGPLv2.1"),
}


def main(work, out):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    exe = os.path.join(work, "fpcalc.exe")
    with zipfile.ZipFile(fetch(work, *PROGRAM)) as z, open(exe, "wb") as f:
        f.write(z.read(next(n for n in z.namelist() if n.endswith("/fpcalc.exe"))))
    for name, where in SOURCES.items():
        fetch(work, name, *where)
    with zipfile.ZipFile(os.path.join(out, f"fpcalc-sorgenti-{VERSION}.zip"), "w", zipfile.ZIP_STORED) as z:
        for name in SOURCES:
            z.write(os.path.join(work, name), ("ffmpeg-build/" if name.endswith(".sh") else "") + name)
    for name, (archive, inside) in LICENSES.items():
        with tarfile.open(os.path.join(work, archive)) as t, open(os.path.join(out, f"fpcalc-{name}.txt"), "wb") as f:
            f.write(t.extractfile(inside).read())
    print(exe)


if __name__ == "__main__":
    main(*map(os.path.abspath, sys.argv[1:3]))
