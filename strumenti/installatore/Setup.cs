// Installatore di Lorpbox. Lo stesso sorgente fa due programmi: con il programma dentro installa o aggiorna,
// senza (Disinstalla.exe) lo toglie. Non chiede i diritti di amministratore e non tocca mai musica e dati.
//
// Senza finestra: /silenzioso [/cartella="D:\Lorpbox"] [/icone="cartella dei collegamenti"]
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
        using (var s = Open()) install = s != null;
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
        return !Directory.Exists(folder) || File.Exists(Path.Combine(folder, Exe)) || File.Exists(Path.Combine(folder, "dati", "libreria.db")) || !Directory.EnumerateFileSystemEntries(folder).Any();
    }

    static void CheckClosed(string folder)
    {
        var exe = Path.Combine(folder, Exe);
        if (!File.Exists(exe)) return;
        try { using (File.Open(exe, FileMode.Open, FileAccess.ReadWrite, FileShare.None)) { } }
        catch (IOException) { throw new Exception(Name + T(" è aperto: chiudilo e riprova.", " is open: close it and try again.")); }
    }

    public static string Install(string chosen, string icons, bool desktop, Action<int> progress)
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
            var db = Path.Combine(folder, "dati", "libreria.db");
            if (File.Exists(db)) File.Copy(db, Path.Combine(folder, "dati", "libreria-versione-prima.db"), true);
            Swap(folder, fresh, old);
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
            Wipe(fresh);
            Wipe(old);
        }
        return folder;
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
        // Un programma aperto non si cancella da solo: Windows ci riprova per qualche minuto. `rd` toglie la cartella solo se e vuota.
        var self = "\"" + Path.Combine(folder, Remover) + "\"";
        Process.Start(new ProcessStartInfo("cmd.exe", "/c (for /l %i in (1,1,200) do @if exist " + self + " (ping 127.0.0.1 -n 3 >nul & del " + self + " 2>nul)) & rd \"" + folder + "\"")
        { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
        return empty;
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
            Text = install ? Setup.T("Programma, musica scaricata e dati vengono salvati in questa cartella. Non servono i diritti di amministratore.", "The app, downloaded music and data are saved in this folder. Administrator rights aren't needed.")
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
