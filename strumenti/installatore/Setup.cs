// Installatore di Lorpbox. Lo stesso sorgente fa due programmi: con il programma dentro installa o aggiorna,
// senza (Disinstalla.exe) lo toglie. Non chiede i diritti di amministratore e non tocca mai musica e dati.
//
// Senza finestra: /silenzioso [/cartella="D:\Lorpbox"] [/icone="cartella dei collegamenti"]
// Dall'app: /aggiorna /cartella= /attendi=<processo> /dati=<copia dei dati per la prova> /esito=<file>. Aspetta che Lorpbox si chiuda,
// prova la versione nuova, la mette al posto della vecchia e riapre. Se qualcosa non va resta quella di prima, con il motivo nell'esito.
// Lingua: italiano se Windows e in italiano, altrimenti inglese; /lingua=it|en la impone.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Lorpbox")]
[assembly: AssemblyProduct("Lorpbox")]

static class Setup
{
    public const string Name = "Lorpbox";
    const string Exe = Name + ".exe", Remover = "Disinstalla.exe", Payload = "programma.zip";
    const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\" + Name;
    // Solo questi nomi sono del programma: tutto il resto della cartella e di chi lo usa.
    static readonly string[] Parts = { "_internal", "dj-claude", "Licenze", Exe, Remover };

    static bool italian;
    public static string T(string it, string en) { return italian ? it : en; }

    static Stream Open() { return Assembly.GetExecutingAssembly().GetManifestResourceStream(Payload); }

    [STAThread]
    static int Main(string[] args)
    {
        bool install, quiet = args.Contains("/silenzioso");
        var lang = (Option(args, "/lingua=") ?? CultureInfo.CurrentUICulture.TwoLetterISOLanguageName).ToLowerInvariant();
        italian = lang == "it";
        var emptied = Option(args, "/ultimo=");
        if (emptied != null) { Last(emptied); return 0; }
        using (var s = Open()) install = s != null;
        if (install && args.Contains("/aggiorna"))
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (quiet) return Update(args, null) ? 0 : 1;
            var window = new Updating(args);
            Application.Run(window);
            return window.Good ? 0 : 1;
        }
        if (quiet)
        {
            try
            {
                if (install) Install(Option(args, "/cartella=") ?? DefaultFolder(), Option(args, "/icone="), true, null);
                else Remove(Own());
                return 0;
            }
            catch (Exception e) { Console.Error.WriteLine(e.Message); return 1; }
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Window(install));
        return 0;
    }

    static string Option(string[] args, string name)
    {
        var found = args.FirstOrDefault(a => a.StartsWith(name, StringComparison.OrdinalIgnoreCase));
        return found == null ? null : found.Substring(name.Length).Trim('"');
    }

    public static string Own() { return Path.GetDirectoryName(Path.GetFullPath(Application.ExecutablePath)); }

    /// <summary>Dov'e gia installato, altrimenti nella cartella dell'utente: si vede, ed e scrivibile senza permessi.</summary>
    public static string DefaultFolder()
    {
        using (var k = Registry.CurrentUser.OpenSubKey(Key))
        {
            var before = k == null ? null : k.GetValue("InstallLocation") as string;
            if (!string.IsNullOrEmpty(before) && File.Exists(Path.Combine(before, Exe))) return before;
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), Name);
    }

    /// <summary>Una cartella che contiene altro non si usa: il programma va in una sottocartella tutta sua.</summary>
    public static string Target(string folder)
    {
        if (string.IsNullOrWhiteSpace(folder) || !Path.IsPathRooted(folder)) throw new Exception(T("Scegli una cartella, per esempio D:\\", "Choose a folder, for example D:\\") + Name + ".");
        folder = Path.GetFullPath(folder.Trim());
        if (Free(folder)) return folder.TrimEnd('\\');
        folder = Path.Combine(folder, Name);
        if (Free(folder)) return folder;
        throw new Exception(T("La cartella contiene già altri file: scegline una vuota.", "That folder already contains other files: choose an empty one."));
    }

    static bool Free(string folder)
    {
        if (Path.GetPathRoot(folder) == folder) return false;
        return !Directory.Exists(folder) || File.Exists(Path.Combine(folder, Exe)) || Databases(folder).Any() || !Directory.EnumerateFileSystemEntries(folder).Any();
    }

    /// <summary>I dati di chi li tiene accanto al programma: la versione 1.0 li metteva in "dati".</summary>
    static IEnumerable<string> Databases(string folder)
    {
        return new[] { "dati", "Dati", "Data" }.Distinct(StringComparer.OrdinalIgnoreCase).SelectMany(d => new[] { "library.db", "libreria.db" }.Select(f => Path.Combine(folder, d, f))).Where(File.Exists);
    }

    /// <summary>Aggiornamento chiesto dall'app. Riapre sempre Lorpbox: la versione nuova, o quella di prima se qualcosa e andato storto.</summary>
    public static bool Update(string[] args, Action<int> progress)
    {
        string folder = Option(args, "/cartella="), result = Option(args, "/esito="), text = "ok";
        try
        {
            if (folder == null || !File.Exists(Path.Combine(folder, Exe))) throw new Exception(Name + T(" non è in questa cartella.", " isn't in this folder."));
            int id;
            if (int.TryParse(Option(args, "/attendi="), out id)) WaitFor(id);
            Install(folder, null, false, progress, fresh => Try(fresh, Option(args, "/dati=")), true);
        }
        catch (Exception e) { text = e.Message; }
        if (result != null) try { File.WriteAllText(result, text); } catch (Exception) { }
        try { if (folder != null) Start(folder); } catch (Exception) { }
        return text == "ok";
    }

    static void WaitFor(int id)
    {
        try { using (var p = Process.GetProcessById(id)) p.WaitForExit(60000); }
        catch (ArgumentException) { }       // gia chiuso
    }

    /// <summary>La versione nuova si deve aprire e leggere una copia dei dati, prima di prendere il posto dell'altra.</summary>
    static void Try(string fresh, string data)
    {
        if (data == null) return;
        var report = Path.Combine(data, "prova.txt");
        Wipe(report);
        using (var p = Process.Start(new ProcessStartInfo(Path.Combine(fresh, Exe), "--prova \"" + report + "\" --dati \"" + data + "\"") { WorkingDirectory = data, UseShellExecute = false }))
            if (!p.WaitForExit(120000))
            {
                try { p.Kill(); p.WaitForExit(5000); } catch (Exception) { }
            }
        var text = File.Exists(report) ? File.ReadAllText(report) : "";
        if (!Regex.IsMatch(text, @"^\d+ generi, \d+ righe, motore \d"))
            throw new Exception(T("La versione nuova non si apre su questo PC: resta quella di prima.", "The new version doesn't open on this PC: the previous one was kept."));
    }

    static void CheckClosed(string folder)
    {
        var exe = Path.Combine(folder, Exe);
        if (!File.Exists(exe)) return;
        try { using (File.Open(exe, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { } }
        catch (IOException) { throw new Exception(Name + T(" è aperto: chiudilo e riprova.", " is open: close it and try again.")); }
    }

    /// <summary>`update`: collegamenti e registrazione in Windows restano come li ha l'utente, cambia solo la versione scritta.</summary>
    public static string Install(string chosen, string icons, bool desktop, Action<int> progress, Action<string> check = null, bool update = false)
    {
        var folder = Target(chosen);
        CheckClosed(folder);
        Directory.CreateDirectory(folder);
        string fresh = Path.Combine(folder, ".nuovo"), old = Path.Combine(folder, ".vecchio");
        Wipe(fresh);
        Wipe(old);
        try
        {
            long size = Unpack(fresh, progress);
            foreach (var db in Databases(folder).ToList()) File.Copy(db, Path.Combine(Path.GetDirectoryName(db), Path.GetFileName(db) == "library.db" ? "library-previous.db" : "libreria-versione-prima.db"), true);
            if (check != null) check(fresh);
            // Antivirus e processi che si stanno chiudendo tengono i file ancora per qualche secondo.
            for (int left = update ? 15 : 0; ; left--)
                try { Swap(folder, fresh, old); break; }
                catch (Exception) { if (left == 0) throw; Thread.Sleep(1000); }
            if (update)
            {
                try { Registered(folder, size); } catch (Exception) { }      // il programma nuovo c'e gia: qui cambia solo l'elenco di Windows
                return folder;
            }
            var links = Links(folder, icons, desktop);
            using (var k = Registry.CurrentUser.CreateSubKey(Key))
            {
                // Le icone create la volta prima restano in elenco: disinstallando si tolgono anche quelle.
                links = links.Union((k.GetValue("Collegamenti") as string[] ?? new string[0]).Where(File.Exists), StringComparer.OrdinalIgnoreCase).ToList();
                k.SetValue("DisplayName", Name);
                k.SetValue("DisplayVersion", Build.Version);
                k.SetValue("Publisher", Name);
                k.SetValue("DisplayIcon", Path.Combine(folder, Exe));
                k.SetValue("InstallLocation", folder);
                k.SetValue("UninstallString", "\"" + Path.Combine(folder, Remover) + "\"");
                k.SetValue("QuietUninstallString", "\"" + Path.Combine(folder, Remover) + "\" /silenzioso");
                k.SetValue("EstimatedSize", (int)(size / 1024), RegistryValueKind.DWord);
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                k.SetValue("Collegamenti", links.ToArray(), RegistryValueKind.MultiString);
            }
        }
        finally
        {
            // Un avanzo ancora in uso non e un'installazione fallita: lo toglie la prossima.
            foreach (var rest in new[] { fresh, old }) try { Wipe(rest); } catch (Exception) { }
        }
        return folder;
    }

    static void Registered(string folder, long size)
    {
        using (var k = Registry.CurrentUser.OpenSubKey(Key, true))
        {
            if (k == null || !string.Equals(k.GetValue("InstallLocation") as string, folder, StringComparison.OrdinalIgnoreCase)) return;
            k.SetValue("DisplayVersion", Build.Version);
            k.SetValue("EstimatedSize", (int)(size / 1024), RegistryValueKind.DWord);
        }
    }

    static long Unpack(string to, Action<int> progress)
    {
        using (var s = Open())
        using (var zip = new ZipArchive(s, ZipArchiveMode.Read))
        {
            long all = zip.Entries.Sum(e => e.Length), done = 0;
            if (new DriveInfo(Path.GetPathRoot(to)).AvailableFreeSpace < all + (100L << 20))
                throw new Exception(T("Spazio su disco insufficiente: richiesti ", "Not enough disk space: ") + ((all >> 20) + 100) + T(" MB.", " MB needed."));
            foreach (var e in zip.Entries)
            {
                var path = Path.Combine(to, e.FullName.Replace('/', '\\'));
                if (e.FullName.EndsWith("/")) { Directory.CreateDirectory(path); continue; }
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                e.ExtractToFile(path, true);
                done += e.Length;
                if (progress != null) progress((int)(done * 100 / all));
            }
            return all;
        }
    }

    /// <summary>Il programma vecchio si mette da parte: se qualcosa va storto torna al suo posto.</summary>
    static void Swap(string folder, string fresh, string old)
    {
        Directory.CreateDirectory(old);
        var undo = new Stack<Action>();
        try
        {
            foreach (var part in Parts)
            {
                string here = Path.Combine(folder, part), aside = Path.Combine(old, part), next = Path.Combine(fresh, part);
                if (Exists(here)) { Directory.Move(here, aside); undo.Push(() => Directory.Move(aside, here)); }
                if (Exists(next)) { Directory.Move(next, here); undo.Push(() => Directory.Move(here, next)); }
            }
        }
        catch (Exception e)
        {
            while (undo.Count > 0) undo.Pop()();
            throw new Exception(T("Impossibile sostituire i file: nessuna modifica effettuata. Chiudi ", "Couldn't replace the files: nothing was changed. Close ") + Name + T(" e riprova.\n", " and try again.\n") + e.Message);
        }
    }

    static bool Exists(string path) { return File.Exists(path) || Directory.Exists(path); }

    static void Wipe(string path)
    {
        if (Directory.Exists(path)) Directory.Delete(path, true);
        else if (File.Exists(path)) File.Delete(path);
    }

    static List<string> Links(string folder, string icons, bool desktop)
    {
        var places = new List<string>();
        if (icons != null) { Directory.CreateDirectory(icons); places.Add(Path.GetFullPath(icons)); }
        else
        {
            places.Add(Environment.GetFolderPath(Environment.SpecialFolder.Programs));
            if (desktop) places.Add(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
        }
        var made = new List<string>();
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        foreach (var place in places)
        {
            var path = Path.Combine(place, Name + ".lnk");
            dynamic link = shell.CreateShortcut(path);
            link.TargetPath = Path.Combine(folder, Exe);
            link.WorkingDirectory = folder;
            link.Save();
            made.Add(path);
        }
        return made;
    }

    /// <summary>Toglie solo il programma. Ritorna false se nella cartella resta qualcosa dell'utente.</summary>
    public static bool Remove(string folder)
    {
        if (!Directory.Exists(Path.Combine(folder, "_internal"))) throw new Exception(Name + T(" non è in questa cartella.", " isn't in this folder."));
        CheckClosed(folder);
        // `_internal` per ultima: dice che il programma c'e, e se ci si ferma a meta si puo riprovare.
        foreach (var part in Parts.OrderBy(p => p == "_internal")) if (part != Remover) Wipe(Path.Combine(folder, part));
        using (var k = Registry.CurrentUser.OpenSubKey(Key))
            if (k != null && string.Equals(k.GetValue("InstallLocation") as string, folder, StringComparison.OrdinalIgnoreCase))
            {
                foreach (var link in k.GetValue("Collegamenti") as string[] ?? new string[0])
                    if (link.EndsWith("\\" + Name + ".lnk", StringComparison.OrdinalIgnoreCase)) Wipe(link);
                Registry.CurrentUser.DeleteSubKeyTree(Key, false);
            }
        bool empty = Directory.EnumerateFileSystemEntries(folder).All(p => Path.GetFileName(p).Equals(Remover, StringComparison.OrdinalIgnoreCase));
        // Un programma aperto non si cancella da solo: lo fa una sua copia fuori dalla cartella, appena questo si chiude.
        try
        {
            var copy = Path.Combine(Path.GetTempPath(), Name + "-" + Remover);
            File.Copy(Path.Combine(folder, Remover), copy, true);
            Process.Start(new ProcessStartInfo(copy, "/ultimo=\"" + folder + "\"") { UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
        }
        catch (Exception) { return false; }     // il programma e gia tolto: resta solo Disinstalla.exe
        return empty;
    }

    /// <summary>Toglie Disinstalla.exe, riprovando per qualche minuto finche e aperto, e la cartella solo se e vuota.</summary>
    static void Last(string folder)
    {
        var self = Path.Combine(folder, Remover);
        for (int i = 0; i < 600 && File.Exists(self); i++)
            try { File.Delete(self); }
            catch (Exception) { System.Threading.Thread.Sleep(1000); }
        try { Directory.Delete(folder); } catch (Exception) { }
    }

    public static bool HasWebView()
    {
        const string id = @"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        foreach (var path in new[] { @"HKEY_LOCAL_MACHINE\SOFTWARE\WOW6432Node\" + id, @"HKEY_LOCAL_MACHINE\SOFTWARE\" + id, @"HKEY_CURRENT_USER\Software\" + id })
        {
            var v = Registry.GetValue(path, "pv", null) as string;
            if (!string.IsNullOrEmpty(v) && v != "0.0.0.0") return true;
        }
        return false;
    }

    public static void Start(string folder)
    {
        Process.Start(new ProcessStartInfo(Path.Combine(folder, Exe)) { WorkingDirectory = folder });
    }
}

/// <summary>La finestrella che si vede mentre Lorpbox e chiuso.</summary>
class Updating : Form
{
    public bool Good;
    bool done;

    public Updating(string[] args)
    {
        Text = Setup.Name;
        Font = new Font("Segoe UI", 9.75f);
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(380, 92);
        BackColor = Color.White;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
        var bar = new ProgressBar { Left = 24, Top = 56, Width = 332, Height = 8 };
        Controls.Add(new Label { Left = 24, Top = 20, Width = 332, Height = 24, Text = Setup.T("Aggiornamento alla versione ", "Updating to version ") + Build.Version + "…" });
        Controls.Add(bar);
        FormClosing += (s, e) => e.Cancel = !done;
        Shown += async delegate
        {
            int last = -1;
            // Finita la copia resta da provare la versione nuova: la barra scorre senza una misura.
            IProgress<int> progress = new Progress<int>(v => { if (v >= 100) bar.Style = ProgressBarStyle.Marquee; else bar.Value = v; });
            Good = await Task.Run(() => Setup.Update(args, v => { if (v != last) progress.Report(last = v); }));
            done = true;
            Close();
        };
    }
}

class Window : Form
{
    readonly bool install;
    readonly TextBox folder = new TextBox { Left = 24, Top = 112, Width = 372 };
    readonly Button browse = new Button { Left = 404, Top = 110, Width = 92, Height = 28, Text = Setup.T("Sfoglia…", "Browse…") };
    readonly CheckBox desktop = new CheckBox { Left = 24, Top = 150, Width = 300, Height = 24, Text = Setup.T("Icona sul desktop", "Desktop shortcut"), Checked = true };
    readonly ProgressBar bar = new ProgressBar { Left = 24, Top = 192, Width = 472, Height = 8, Visible = false };
    readonly Label note = new Label { Left = 24, Top = 208, Width = 330, Height = 64 };
    readonly LinkLabel web = new LinkLabel { Left = 24, Top = 256, Width = 330, Height = 22, Text = Setup.T("Scarica WebView2 dal sito di Microsoft", "Download WebView2 from Microsoft"), Visible = false };
    readonly Button go = new Button { Left = 364, Top = 240, Width = 132, Height = 36 };
    bool busy, done;
    string result;

    public Window(bool install)
    {
        this.install = install;
        Text = (install ? Setup.T("Installa ", "Install ") : Setup.T("Disinstalla ", "Uninstall ")) + Setup.Name;
        Font = new Font("Segoe UI", 9.75f);
        AutoScaleDimensions = new SizeF(96, 96);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(520, 296);
        BackColor = Color.White;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }

        var title = new Label { Left = 22, Top = 20, Width = 470, Height = 34, Font = new Font("Segoe UI Semibold", 16f), Text = Setup.Name + " " + Build.Version };
        var text = new Label
        {
            Left = 24, Top = 60, Width = 472, Height = 44,
            Text = install ? Setup.T("Qui va solo il programma: le cartelle per musica e dati si scelgono al primo avvio. Non servono i diritti di amministratore.", "Only the app goes here: you choose the folders for music and data on first run. Administrator rights aren't needed.")
                           : Setup.T("Rimuove il programma. Musica, scalette e dati vengono conservati in:", "Removes the app. Music, sets and data are kept in:")
        };
        folder.Text = install ? Setup.DefaultFolder() : Setup.Own();
        folder.ReadOnly = !install;
        browse.Visible = desktop.Visible = install;
        go.Text = install ? Setup.T("Installa", "Install") : Setup.T("Disinstalla", "Uninstall");
        Controls.AddRange(new Control[] { title, text, folder, browse, desktop, bar, note, web, go });
        AcceptButton = go;

        browse.Click += delegate
        {
            using (var d = new FolderBrowserDialog { Description = Setup.T("Cartella di installazione di ", "Installation folder for ") + Setup.Name, SelectedPath = folder.Text })
                if (d.ShowDialog(this) == DialogResult.OK)
                    try { folder.Text = Setup.Target(d.SelectedPath); note.Text = ""; } catch (Exception e) { note.Text = e.Message; }
        };
        web.LinkClicked += delegate { Process.Start("https://go.microsoft.com/fwlink/p/?LinkId=2124703"); };
        go.Click += Go;
        FormClosing += (s, e) => e.Cancel = busy;       // a meta non si chiude: resterebbe un programma incompleto
        if (install && !Setup.HasWebView()) NeedWeb();
    }

    void NeedWeb()
    {
        note.Text = Setup.T("Manca WebView2, componente di Windows richiesto dall'app: installalo prima di aprire ", "WebView2, a Windows component the app needs, is missing: install it before opening ") + Setup.Name + ".";
        web.Visible = true;
    }

    async void Go(object sender, EventArgs e)
    {
        if (done)
        {
            if (install) Setup.Start(result);
            Close();
            return;
        }
        busy = true;
        go.Enabled = browse.Enabled = folder.Enabled = desktop.Enabled = web.Visible = false;
        bar.Visible = install;
        note.Text = install ? Setup.T("Copia dei file…", "Copying files…") : Setup.T("Rimozione del programma…", "Removing the app…");
        string where = folder.Text;
        bool icon = desktop.Checked, empty = false;
        IProgress<int> progress = new Progress<int>(v => bar.Value = Math.Min(100, v));
        int last = -1;
        try
        {
            if (install) result = await Task.Run(() => Setup.Install(where, null, icon, v => { if (v != last) progress.Report(last = v); }));
            else empty = await Task.Run(() => Setup.Remove(where));
            done = true;
            go.Text = install ? Setup.T("Apri ", "Open ") + Setup.Name : Setup.T("Chiudi", "Close");
            note.Text = install ? Setup.T("Installazione completata in ", "Installed in ") + result : empty ? Setup.T("Disinstallazione completata.", "Uninstalled.") : Setup.T("Disinstallazione completata. Musica, scalette e dati sono ancora nella cartella: eliminala a mano se non servono più.", "Uninstalled. Music, sets and data are still in the folder: delete it yourself if you no longer need them.");
            if (install && !Setup.HasWebView()) NeedWeb();
        }
        catch (Exception error)
        {
            note.Text = error.Message;
            bar.Visible = false;
            browse.Enabled = folder.Enabled = desktop.Enabled = true;
        }
        busy = false;
        go.Enabled = true;
    }
}
