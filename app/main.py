"""Avvio dell'app. I dati stanno accanto al programma se ci sono gia, altrimenti dove dice folders.data_dir."""
import argparse
import os
import subprocess
import sys
import threading
import time
import webbrowser

import folders
import lang

NAME = "Lorpbox"
HOME = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__)))


def discover_downloads():
    import discover
    return discover.downloads_folder()


def only_one(data):
    """Una sola finestra per volta sugli stessi dati: due insieme si cancellerebbero la coda a vicenda."""
    import ctypes
    import hashlib
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    name = hashlib.sha1(os.path.normcase(os.path.abspath(data)).encode()).hexdigest()[:16]
    kernel.CreateMutexW(None, False, "Lorpbox-" + name)      # Windows lo toglie da solo quando il programma si chiude
    return ctypes.get_last_error() != 183


def dark(theme):
    """La finestra parte gia del colore giusto, senza un lampo chiaro o scuro."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            system = not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    except OSError:
        system = False
    return {"light": False, "dark": True}.get(theme, system)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dati", help="cartella dei dati; se non e quella del programma vale come copia di prova")
    ap.add_argument("--porta", type=int, default=0)
    ap.add_argument("--solo-server", action="store_true", help="senza finestra, per le prove")
    ap.add_argument("--prova", help="apre la finestra, scrive l'esito in questo file e chiude")
    args = ap.parse_args()
    real = None if args.dati else True
    args.dati = args.dati or folders.data_dir(HOME)

    if not only_one(args.dati):
        if getattr(sys, "frozen", False):
            import discover
            discover.bring_front(os.path.basename(sys.executable))
        return

    # Anche i file temporanei restano qui, non nel disco di sistema.
    tmp = folders.inner(args.dati, "temp")
    os.makedirs(tmp, exist_ok=True)
    os.environ["TMP"] = os.environ["TEMP"] = tmp

    from server import LABEL, App, make_server
    app = App(args.dati, HOME, real, folders.base(HOME, getattr(sys, "frozen", False)))
    if not args.prova:
        app.keep_tidy()
        app.resume()
        app.updater.start()
    server = make_server(app, args.porta)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if args.solo_server:
        print(url, flush=True)
        server.serve_forever()
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        import webview
        from webview.platforms import winforms
        if winforms.renderer == "mshtml":                    # senza WebView2 userebbe Internet Explorer, che non sa aprire l'interfaccia
            raise RuntimeError(lang.say("WebView2 non installato"))
        window = webview.create_window(f"{NAME} {LABEL}", url, width=1380, height=860, min_size=(400, 480),
                                       background_color="#0f0e14" if dark(app.settings["theme"]) else "#e9ebf3")

        def pick():
            found = window.create_file_dialog(webview.FileDialog.FOLDER)
            return found[0] if found else None
        app.pick_folder = pick

        from webview.dom import _dnd_state
        _dnd_state["num_listeners"] = 1                      # senza nessuno in ascolto pywebview butta i percorsi

        def dropped(count):
            """I percorsi di cio che hai appena trascinato: la pagina ne vede solo i nomi. Arrivano un attimo dopo la sua richiesta."""
            for _ in range(40):
                if len(_dnd_state["paths"]) >= count:
                    break
                time.sleep(0.05)
            found, _dnd_state["paths"] = _dnd_state["paths"], []
            return [path for _, path in found]
        app.dropped = dropped

        def pick_file():
            found = window.create_file_dialog(webview.FileDialog.OPEN, directory=discover_downloads(), file_types=(
                lang.say("Musica") + " (*.mp3;*.m4a;*.wav;*.flac;*.aif;*.aiff;*.ogg;*.opus)",))
            return found[0] if found else None
        app.pick_file = pick_file

        def pick_library():
            found = window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Rekordbox, Traktor (*.xml;*.nml)",))
            return found[0] if found else None
        app.pick_library = pick_library

        def pick_media():
            import convert
            kinds = ";".join("*" + e for e in sorted(convert.VIDEO | convert.EXTS))
            return window.create_file_dialog(webview.FileDialog.OPEN, directory=discover_downloads(), allow_multiple=True,
                                             file_types=(f"{lang.say('Video e musica')} ({kinds})",))
        app.pick_media = pick_media

        before = {"full": False, "size": None}
        window.events.maximized += lambda: before.update(full=True)
        window.events.restored += lambda: before.update(full=False)

        def on_top(on):
            """Si cambia nel filo della finestra: da un altro, mentre l'app lavora, si blocca tutto il programma."""
            from System import Func, Type
            window.native.Invoke(Func[Type](lambda: setattr(window, "on_top", on)))

        def live(on):
            """Finestra piccola e in primo piano; all'uscita torna com'era."""
            if on and not before["size"]:
                full = before["full"]
                if full:
                    window.restore()
                    time.sleep(0.2)
                before["size"] = (window.width, window.height, full)
                window.resize(440, 760)
                on_top(True)
            elif not on and before["size"]:
                width, height, full = before["size"]
                before["size"] = None
                on_top(False)
                window.resize(width, height)
                if full:
                    window.maximize()
        app.live_window = live

        def relaunch():
            """Dopo il primo avvio con i dati in un'altra cartella: riparte da li."""
            subprocess.Popen([sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)], close_fds=True)
            window.destroy()
        app.relaunch = relaunch
        app.updater.quit = window.destroy

        def probe():
            if not args.prova:
                return
            result = "nessuna risposta"
            for _ in range(60):
                time.sleep(0.5)
                result = window.evaluate_js("document.querySelectorAll('#genres button').length + ' generi, ' + "
                                            "document.querySelectorAll('#lib tbody tr').length + ' righe'")
                if result and not str(result).startswith("0 "):
                    break
            size = "innerWidth + 'x' + innerHeight"
            sizes = [window.evaluate_js(size)]
            for on in (True, False):
                live(on)
                time.sleep(1.2)
                sizes.append(f"{window.evaluate_js(size)} in primo piano {window.on_top}")
            window.maximize()
            time.sleep(1.2)
            sizes.append("schermo intero " + window.evaluate_js(size))
            for on in (True, False):
                live(on)
                time.sleep(1.2)
                sizes.append(window.evaluate_js(size))
            with open(args.prova, "w", encoding="utf-8") as f:
                f.write(f"{result}, motore {app.grabber.engine.version()}\nfinestra, live, ritorno: {' | '.join(map(str, sizes))}")
            window.destroy()
        webview.start(probe, storage_path=folders.inner(args.dati, "window"), private_mode=False)
    except Exception as e:
        if args.prova:
            with open(args.prova, "w", encoding="utf-8") as f:
                f.write(f"finestra non disponibile: {type(e).__name__}: {e}")
            return
        # Su PC senza WebView2 l'app funziona comunque nel browser.
        webbrowser.open(url)
        while True:
            time.sleep(3600)
    app.lib.stop.set()
    # Si lascia finire uno scambio o una scrittura, poi si esce subito: un'analisi a meta terrebbe il programma aperto senza finestra.
    if app.swap_lock.acquire(timeout=5) and app.lib.lock.acquire(timeout=5):
        try:
            app.lib.forget()                                 # le cartelle trascinate; se non riesce, lo rifa la prossima apertura
        finally:
            os._exit(0)


if __name__ == "__main__":
    main()
