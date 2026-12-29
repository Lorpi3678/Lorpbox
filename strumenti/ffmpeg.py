"""Compila il ffmpeg di Lorpbox dai sorgenti ufficiali: solo i componenti di FFmpeg piu LAME (MP3), Rubber Band (tempo) e zlib.

La GPL chiede di dare i sorgenti di cio che si distribuisce: con quattro archivi si puo fare davvero. Finiscono, con questo file,
in <uscita>/ffmpeg-sorgenti-<versione>.zip, da allegare a ogni release accanto all'installatore; li vanno anche le licenze.
Uso: python ffmpeg.py <cartella di lavoro> <cartella di uscita>
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

VERSION = "9.0.2"
SOURCES = {
    f"ffmpeg-{VERSION}.tar.xz": ("https://ffmpeg.org/releases/", "8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e"),
    "lame-3.100.tar.gz": ("https://downloads.sourceforge.net/project/lame/lame/3.100/", "ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e"),
    "rubberband-4.0.0.tar.bz2": ("https://breakfastquay.com/files/releases/", "af050313ee63bc18b35b2e064e5dce05b276aaf6d1aa2b8a82ced1fe2f8028e9"),
    "zlib-1.3.1.tar.xz": ("https://github.com/madler/zlib/releases/download/v1.3.1/", "38ef96b8dfe510d42707d9c781877914792541133e1870841463bfa73f883e32"),
}
# Servono solo a compilare: non finiscono nel programma.
TOOLS = {
    "w64devkit-x64-2.12.1.7z.exe": ("https://github.com/skeeto/w64devkit/releases/download/v2.12.1/", "4b83a2d99084cd47a63d7845cfcf6cb21423a2b941ef59f7b17d152d82e3333a"),
    "nasm-2.16.03-win64.zip": ("https://www.nasm.us/pub/nasm/releasebuilds/2.16.03/win64/", "3ee4782247bcb874378d02f7eab4e294a84d3d15f3f6ee2de2f47a46aa7226e6"),
}
OPTIONS = """--enable-gpl --enable-version3 --disable-autodetect --enable-zlib --enable-schannel --enable-libmp3lame --enable-librubberband
--disable-doc --disable-debug --disable-ffplay --disable-ffprobe --disable-outdevs --disable-indevs --enable-indev=lavfi
--disable-encoders --enable-encoder=libmp3lame,aac,alac,flac,mjpeg,png,pcm_*""".split()


# Le licenze di cio che finisce dentro ffmpeg.exe, prese dagli stessi archivi.
LICENSES = {
    "lame": ("lame-3.100.tar.gz", "lame-3.100/COPYING"), "zlib": ("zlib-1.3.1.tar.xz", "zlib-1.3.1/LICENSE"),
    "rubberband": ("rubberband-4.0.0.tar.bz2", "rubberband-4.0.0/COPYING"),
    "rubberband-kissfft": ("rubberband-4.0.0.tar.bz2", "rubberband-4.0.0/src/ext/kissfft/COPYING"),
    "rubberband-speex": ("rubberband-4.0.0.tar.bz2", "rubberband-4.0.0/src/ext/speex/COPYING"),
}


def fetch(folder, name, base, sha):
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        req = urllib.request.Request(base + name, headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=120) as r, open(path + ".parte", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(path + ".parte", path)
    with open(path, "rb") as f:
        found = hashlib.file_digest(f, "sha256").hexdigest()
    if found != sha:
        os.remove(path)
        raise SystemExit(f"{name}: impronta diversa da quella attesa ({found})")
    return path


def build(work, exe):
    kit, src = os.path.join(work, "w64devkit"), os.path.join(work, "sorgenti")
    if not os.path.isdir(kit):
        subprocess.run([os.path.join(work, "w64devkit-x64-2.12.1.7z.exe"), "-y", "-o" + work], check=True, stdout=subprocess.DEVNULL)
        with zipfile.ZipFile(os.path.join(work, "nasm-2.16.03-win64.zip")) as z, open(os.path.join(kit, "bin", "nasm.exe"), "wb") as f:
            f.write(z.read("nasm-2.16.03/nasm.exe"))
    shutil.rmtree(src, ignore_errors=True)
    for name in SOURCES:
        with tarfile.open(os.path.join(work, name)) as t:
            t.extractall(src, filter="data")
    # Percorsi relativi: FFmpeg non accetta spazi, e cosi nel programma non restano i nomi delle cartelle di chi compila.
    env = {**os.environ, "PATH": os.path.join(kit, "bin") + os.pathsep + os.path.join(os.environ["SystemRoot"], "System32"),
           "TMPDIR": "../tmp", "PKG_CONFIG_PATH": "../dep/lib/pkgconfig", "SOURCE_DATE_EPOCH": "0"}
    for d in ("tmp", "dep/include/lame", "dep/include/rubberband", "dep/lib/pkgconfig"):
        os.makedirs(os.path.join(src, d))
    jobs = f"-j{os.cpu_count()}"

    def sh(folder, command, **more):
        p = subprocess.run([os.path.join(kit, "bin", "sh.exe"), "-c", command], cwd=os.path.join(src, folder), env={**env, **more},
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        if p.returncode:
            raise SystemExit(f"{folder}: compilazione non riuscita\n{p.stdout[-3000:]}")

    # Il configure di LAME e del 2017 e in questa shell non trova i programmi da solo; il suo libtool non accetta spazi, quindi si compila a mano.
    tools = {"PATH_SEPARATOR": ";", "CC": "gcc", "AWK": "awk", "GREP": "grep", "EGREP": "grep -E", "FGREP": "grep -F", "SED": "sed", "AR": "ar", "RANLIB": "ranlib",
             "NM": "nm", "LD": "ld", "STRIP": "strip", "OBJDUMP": "objdump", "DLLTOOL": "dlltool", "INSTALL": "install -c", "MKDIR_P": "mkdir -p"}
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(lambda x: sh(x[0], x[1], **x[2]), [
            ("zlib-1.3.1", "gcc -O2 -c adler32.c crc32.c deflate.c infback.c inffast.c inflate.c inftrees.c trees.c zutil.c compress.c uncompr.c"
                           " && ar rcs ../dep/lib/libz.a *.o && cp zlib.h zconf.h ../dep/include/", {}),
            ("rubberband-4.0.0", "g++ -O3 -DNDEBUG -c single/RubberBandSingle.cpp -o rb.o && ar rcs ../dep/lib/librubberband.a rb.o"
                                 " && cp rubberband/*.h ../dep/include/rubberband/", {}),
            ("lame-3.100", "./configure --build=x86_64-w64-mingw32 --host=x86_64-w64-mingw32 --disable-shared --disable-frontend --disable-decoder --disable-gtktest"
                           " && gcc -O3 -DNDEBUG -DHAVE_CONFIG_H -I. -Iinclude -Ilibmp3lame -c libmp3lame/*.c libmp3lame/vector/xmm_quantize_sub.c"
                           " && ar rcs ../dep/lib/libmp3lame.a *.o && cp include/lame.h ../dep/include/lame/", tools)]))
    with open(os.path.join(src, "dep/lib/pkgconfig/rubberband.pc"), "w", newline="\n") as f:
        f.write("Name: rubberband\nDescription: Rubber Band\nVersion: 4.0.0\nLibs: -L../dep/lib -lrubberband -lstdc++\nCflags: -I../dep/include\n")
    sh(f"ffmpeg-{VERSION}", "./configure --target-os=mingw64 --arch=x86_64 --extra-cflags=-I../dep/include --extra-ldflags='-static -L../dep/lib -Wl,--no-insert-timestamp' "
       + " ".join(f"'{o}'" for o in OPTIONS) + f" && make {jobs} ffmpeg.exe")
    os.replace(os.path.join(src, f"ffmpeg-{VERSION}", "ffmpeg.exe"), exe)
    shutil.copyfile(os.path.join(kit, "COPYING.MinGW-w64-runtime.txt"), os.path.join(work, "mingw-w64.txt"))
    shutil.rmtree(src, ignore_errors=True)


def main(work, out):
    os.makedirs(work, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    exe, stamp = os.path.join(work, "ffmpeg.exe"), os.path.join(work, "ffmpeg.fatto")
    with open(__file__, "rb") as f:
        script = f.read().replace(b"\r\n", b"\n")
    recipe = hashlib.sha256(script).hexdigest()
    for name, where in SOURCES.items():
        fetch(work, name, *where)
    done = os.path.isfile(exe) and os.path.isfile(stamp) and open(stamp).read() == recipe
    if not done:
        for name, where in TOOLS.items():
            fetch(work, name, *where)
        build(work, exe)
        with open(stamp, "w") as f:
            f.write(recipe)
    with zipfile.ZipFile(os.path.join(out, f"ffmpeg-sorgenti-{VERSION}.zip"), "w", zipfile.ZIP_STORED) as z:
        for name in SOURCES:
            z.write(os.path.join(work, name), name)
        z.writestr("ffmpeg.py", script)
    for name, (archive, inside) in LICENSES.items():
        with tarfile.open(os.path.join(work, archive)) as t, open(os.path.join(out, f"ffmpeg-{name}.txt"), "wb") as f:
            f.write(t.extractfile(inside).read())
    shutil.copyfile(os.path.join(work, "mingw-w64.txt"), os.path.join(out, "ffmpeg-mingw-w64.txt"))
    print(exe)


if __name__ == "__main__":
    main(*map(os.path.abspath, sys.argv[1:3]))
