"""Avvio dell'app. Tutti i dati restano nella cartella del programma."""
import argparse
import os
import sys
import threading
import time
import webbrowser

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
    ap.add_argument("--dati", default=os.path.join(HOME, "dati"))
    ap.add_argument("--porta", type=int, default=0)
    ap.add_argument("--solo-server", action="store_true", help="senza finestra, per le prove")
    ap.add_argument("--prova", help="apre la finestra, scrive l'esito in questo file e chiude")
    args = ap.parse_args()

    if not only_one(args.dati):
        if getattr(sys, "frozen", False):
            import discover
            discover.bring_front(os.path.basename(sys.executable))
        return

    # Anche i file temporanei restano qui, non nel disco di sistema.
    tmp = os.path.join(args.dati, "temporanei")
    os.makedirs(tmp, exist_ok=True)
    os.environ["TMP"] = os.environ["TEMP"] = tmp

    from server import App, make_server
    app = App(args.dati, HOME)
    if not args.prova:
        app.keep_tidy()
        app.resume()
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
        window = webview.create_window(NAME, url, width=1380, height=860, min_size=(400, 480),
                                       background_color="#0f0e14" if dark(app.settings["theme"]) else "#e9ebf3")

        def pick():
            found = window.create_file_dialog(webview.FileDialog.FOLDER)
            return found[0] if found else None
        app.pick_folder = pick

        def pick_file():
            found = window.create_file_dialog(webview.FileDialog.OPEN, directory=app.download_root, file_types=(
                lang.say("Musica") + " (*.mp3;*.m4a;*.wav;*.flac;*.aif;*.aiff;*.ogg;*.opus)",))
            return found[0] if found else None
        app.pick_file = pick_file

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
        webview.start(probe, storage_path=os.path.join(args.dati, "finestra"), private_mode=False)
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
        os._exit(0)


if __name__ == "__main__":
    main()
