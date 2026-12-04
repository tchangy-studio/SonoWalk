using System.Runtime.InteropServices;
using System.Text.Json;

namespace SonoWalkRip;

/// <summary>Réglages (%APPDATA%\SonoWalk Rip\config.json).</summary>
public class Config
{
    /// <summary>Où déposer les albums (partage du NAS, ex. \\NAS\medias\Médiathèque\Musique\_À trier\Rips CD).</summary>
    public string SortieMusique { get; set; } = "";
    public bool RipAuto { get; set; } = true;
    public bool Ejecter { get; set; } = true;
    public bool Demarrage { get; set; } = true;
    /// <summary>Décalage du lecteur en échantillons (trouvé tout seul sur un CD connu d'AccurateRip).</summary>
    public int? Decalage { get; set; } = null;
    /// <summary>Adresse de SonoWalk-Rip.exe sur le serveur SonoWalk : l'appli s'y met à jour seule.</summary>
    public string AdresseMaj { get; set; } = "";

    static string Dossier => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "SonoWalk Rip");
    static string Fichier => Path.Combine(Dossier, "config.json");

    public static Config Charger()
    {
        try { return JsonSerializer.Deserialize<Config>(File.ReadAllText(Fichier)) ?? new Config(); }
        catch { return new Config(); }
    }

    public void Enregistrer()
    {
        Directory.CreateDirectory(Dossier);
        File.WriteAllText(Fichier, JsonSerializer.Serialize(this, new JsonSerializerOptions { WriteIndented = true }));
        try
        {
            using var k = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true);
            if (Demarrage) k?.SetValue("SonoWalk Rip", $"\"{Environment.ProcessPath}\"");
            else k?.DeleteValue("SonoWalk Rip", false);
        }
        catch { }
    }
}

static class Programme
{
    [STAThread]
    static void Main(string[] args)
    {
        MiseAJour.ApresRelance(args);
        using var seul = new Mutex(true, "SonoWalk-Rip", out var premier);
        if (!premier) { MessageBox.Show("SonoWalk Rip est déjà ouvert (icône près de l'horloge).", "SonoWalk Rip"); return; }
        ApplicationConfiguration.Initialize();
        // 0.1.6 : une erreur imprévue laisse une trace dans le journal au lieu de faire disparaître l'appli sans rien dire
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) => Rip.Noter("erreur imprévue (fenêtre) : " + e.Exception);
        AppDomain.CurrentDomain.UnhandledException += (_, e) => Rip.Noter("erreur imprévue (fatale) : " + e.ExceptionObject);
        TaskScheduler.UnobservedTaskException += (_, e) => { Rip.Noter("erreur imprévue (tâche) : " + e.Exception); e.SetObserved(); };
        Application.Run(new Appli());
    }

    public static Icon Icone()
    {
        using var s = typeof(Programme).Assembly.GetManifestResourceStream("sonowalk.ico");
        return s != null ? new Icon(s) : SystemIcons.Application;
    }
}

/// <summary>
/// SonoWalk Rip : une icône près de l'horloge, rien d'autre. Un CD audio inséré → rip FLAC (cyanrip) → album déposé
/// sur le NAS → SonoWalk le voit au scan suivant. Le CD sort tout seul : on enchaîne.
/// </summary>
/// <summary>Renvoie le travail sur le fil de l'interface (celui qui a créé le contrôle).</summary>
sealed class FilInterface : SynchronizationContext
{
    readonly Control c;
    public FilInterface(Control c) => this.c = c;
    public override void Post(SendOrPostCallback d, object state)
    {
        try { if (!c.IsDisposed) c.BeginInvoke(d, state); } catch (InvalidOperationException) { }
    }
    public override void Send(SendOrPostCallback d, object state)
    {
        if (c.InvokeRequired) c.Invoke(d, state); else d(state);
    }
}

public class Appli : ApplicationContext
{
    readonly NotifyIcon icone = new();
    readonly System.Windows.Forms.Timer minuteur = new() { Interval = 3000 };
    readonly ToolStripMenuItem etat = new("Prêt") { Enabled = false };
    readonly SynchronizationContext ui;
    readonly Config config = Config.Charger();
    Dictionary<string, bool> avant;
    bool enCours;
    string dernier = "";
    readonly MiseAJour maj;

    public Appli()
    {
        // 0.1.7 : retour garanti sur le fil de l'interface (avant : contexte ordinaire -> menu modifié depuis le pool de threads,
        // l'appli tombait en plein rip). Petit contrôle caché, créé ici, sur le fil de l'interface.
        var fil = new Control(); fil.CreateControl();
        ui = new FilInterface(fil);
        icone.Icon = Programme.Icone(); icone.Text = "SonoWalk Rip"; icone.Visible = true;
        var menu = new ContextMenuStrip();
        menu.Items.Add(etat);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Ripper le CD maintenant", null, (_, _) => { foreach (var l in CdAudio()) Lancer(l); });
        menu.Items.Add("Voir le journal du dernier rip", null, (_, _) => { if (File.Exists(Rip.Journal)) System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("notepad.exe", $"\"{Rip.Journal}\"") { UseShellExecute = true }); });
        menu.Items.Add("Ouvrir le dossier des rips", null, (_, _) =>
        {
            if (Directory.Exists(config.SortieMusique))
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(config.SortieMusique) { UseShellExecute = true });
        });
        menu.Items.Add("Paramètres…", null, (_, _) => Parametres());
        menu.Items.Add("Rechercher une mise à jour", null, async (_, _) => { var r = await maj.Verifier(); MessageBox.Show(r, "SonoWalk Rip", MessageBoxButtons.OK, MessageBoxIcon.Information); });
        menu.Items.Add("Éjecter", null, (_, _) => { foreach (var d in Lecteurs()) Ejecter(d); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Quitter", null, (_, _) => { icone.Visible = false; Application.Exit(); });
        icone.ContextMenuStrip = menu;
        icone.DoubleClick += (_, _) => Parametres();
        minuteur.Tick += (_, _) => Tour();
        minuteur.Start();
        // mise à jour automatique : adresse retrouvée dans la marque de téléchargement de l'exe (HostUrl), modifiable
        if (string.IsNullOrWhiteSpace(config.AdresseMaj) && Origine() is string o) { config.AdresseMaj = o; config.Enregistrer(); }
        maj = new MiseAJour("SonoWalk Rip")
        {
            Manifeste = () => string.IsNullOrWhiteSpace(config.AdresseMaj) ? "" : Path.ChangeExtension(config.AdresseMaj, ".json"),
            Telechargement = () => config.AdresseMaj,
            Travail = () => enCours,
            Quitter = () => ui.Post(_ => { icone.Visible = false; Application.Exit(); }, null),
        };
        maj.Info += m => ui.Post(_ => Bulle("SonoWalk Rip", m), null);
        maj.Demarrer();
        if (!string.IsNullOrWhiteSpace(config.SortieMusique)) Reprendre();
        if (string.IsNullOrWhiteSpace(config.SortieMusique)) ui.Post(_ => Parametres(), null);
        else { config.Enregistrer(); Bulle("SonoWalk Rip", "Prêt : mets un CD audio, il sera rippé pour SonoWalk."); }
    }

    /// <summary>0.1.6 : rips terminés par cyanrip mais jamais déposés (appli fermée ou tombée) : rangés et déposés au démarrage.</summary>
    async void Reprendre()
    {
        enCours = true;
        try
        {
            var r = await Task.Run(() => Rip.Reprendre(config));
            if (r != null) { dernier = "✅ " + r; Rip.PublierJournal(config); MessageBox.Show($"Rip retrouvé et déposé sur le NAS :\n{r}", "SonoWalk Rip", MessageBoxButtons.OK, MessageBoxIcon.Information); }
        }
        catch (Exception e) { Rip.Noter("reprise impossible : " + e); }
        finally { enCours = false; }
    }

    static string Origine()
    {
        try
        {
            foreach (var l in File.ReadAllLines(Environment.ProcessPath + ":Zone.Identifier"))
                if (l.StartsWith("HostUrl=") && l.Contains("/telecharger/")) return l[8..].Trim();
        }
        catch { }
        return null;
    }

    static IEnumerable<string> Lecteurs() =>
        DriveInfo.GetDrives().Where(d => d.DriveType == DriveType.CDRom).Select(d => d.Name.Substring(0, 2).ToUpperInvariant());

    static bool EstCdAudio(string lettre)
    {
        try
        {
            return SonoWalkRip.CdAudio.EstMusique(new DriveInfo(lettre));   // y compris les CD « enrichis » (CD-Extra)
        }
        catch { return false; }
    }

    static List<string> CdAudio() => Lecteurs().Where(EstCdAudio).ToList();

    void Tour()
    {
        if (enCours) return;   // 0.1.6 : on ne touche pas au lecteur pendant que cyanrip le lit (l'appli tombait en plein rip)
        var maintenant = Lecteurs().ToDictionary(l => l, EstCdAudio);
        if (avant != null && config.RipAuto)
            foreach (var (l, audio) in maintenant)
                if (audio && !(avant.TryGetValue(l, out var a) && a)) Lancer(l);
        avant = maintenant;
        if (!enCours) Etat((maintenant.Values.Any(v => v) ? "CD audio prêt" : "Prêt — en attente d'un CD audio") + (dernier != "" ? " | dernier rip : " + dernier : ""));
    }

    void Etat(string t)
    {
        etat.Text = t.Length > 70 ? t[..70] + "…" : t;
        var i = "SonoWalk Rip — " + t;
        icone.Text = i.Length > 63 ? i[..63] : i;
    }

    void Bulle(string titre, string texte) => icone.ShowBalloonTip(6000, titre, texte, ToolTipIcon.Info);

    async void Lancer(string lettre)
    {
        if (enCours) return;
        if (string.IsNullOrWhiteSpace(config.SortieMusique)) { Parametres(); if (string.IsNullOrWhiteSpace(config.SortieMusique)) return; }
        enCours = true;
        Etat("Rip en cours…");
        Bulle("Rip lancé", $"CD audio du lecteur {lettre} → FLAC pour SonoWalk.");
        string message = "", titre = "CD audio";
        int? pc = null;
        var suivi = new Rip.Suivi
        {
            Message = m => { message = m; ui.Post(_ => Etat($"Rip{(pc != null ? $" {pc} %" : "")} — {message}"), null); },
            Progression = p => pc = p
        };
        try
        {
            Rip.NouveauJournal();
            Rip.Noter($"rip du lecteur {lettre} vers {config.SortieMusique}");
            var r = await Task.Run(() => Rip.Ripper(config, lettre, suivi, null));
            titre = r.Titre;
            Rip.Noter($"résultat : {(r.Ok ? "ok" : "ERREUR")} — {r.Message}");
            dernier = r.Ok ? "✅ " + r.Titre : "⚠️ erreur : " + r.Message;
            Bulle(r.Ok ? "✅ Rip terminé" : "⚠️ Rip en erreur", $"{r.Titre} : {r.Message}");
            if (r.Depose && config.Ejecter) Ejecter(lettre);
        }
        catch (Exception e) { Rip.Noter("exception : " + e); dernier = "⚠️ " + e.Message; Bulle("⚠️ Rip impossible", e.Message); }
        finally
        {
            enCours = false;
            Rip.PublierJournal(config);
            Etat("Dernier rip : " + dernier);
        }
    }

    [DllImport("winmm.dll", CharSet = CharSet.Unicode)]
    static extern int mciSendString(string commande, System.Text.StringBuilder retour, int taille, IntPtr fenetre);

    static void Ejecter(string lettre)
    {
        try
        {
            mciSendString($"open {lettre} type cdaudio alias swlecteur", null, 0, IntPtr.Zero);
            mciSendString("set swlecteur door open", null, 0, IntPtr.Zero);
            mciSendString("close swlecteur", null, 0, IntPtr.Zero);
        }
        catch { }
    }

    bool ouvert;
    void Parametres()
    {
        if (ouvert) return;
        ouvert = true;
        try { using var f = new Parametres(config); f.ShowDialog(); }
        finally { ouvert = false; }
    }
}

public class Parametres : Form
{
    public Parametres(Config c)
    {
        Text = "SonoWalk Rip — Paramètres"; Icon = Programme.Icone();
        Width = 620; Height = 520; FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false; StartPosition = FormStartPosition.CenterScreen;
        var p = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(14), ColumnCount = 3 };
        p.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 130));
        p.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        p.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 100));
        Controls.Add(p);
        int ligne = 0;
        void Ligne(Control x) { p.Controls.Add(x, 0, ligne); p.SetColumnSpan(x, 3); ligne++; }
        Label Aide(string t) { var l = new Label { Text = t, AutoSize = true, MaximumSize = new Size(570, 0), ForeColor = Color.DimGray, Margin = new Padding(0, 4, 0, 8) }; Ligne(l); return l; }

        Ligne(new Label { Text = "Rip des CD audio pour SonoWalk", AutoSize = true, Font = new Font(Font.FontFamily, 11, FontStyle.Bold) });
        Aide("Mets un CD audio : il est rippé en FLAC (titres et pochette MusicBrainz, vérification AccurateRip) avec cyanrip, " +
             "outil libre intégré, puis déposé dans le dossier ci-dessous (Artiste\\Album). SonoWalk le voit au scan suivant (15 min). " +
             "Le CD sort tout seul : on enchaîne.");
        p.Controls.Add(new Label { Text = "Dossier musique", AutoSize = true, Anchor = AnchorStyles.Left }, 0, ligne);
        var sortie = new TextBox { Text = c.SortieMusique, Dock = DockStyle.Fill }; p.Controls.Add(sortie, 1, ligne);
        var choisir = new Button { Text = "Choisir…", Dock = DockStyle.Fill }; p.Controls.Add(choisir, 2, ligne); ligne++;
        // La fenêtre « Choisir un dossier » de Windows peut mettre longtemps à s'ouvrir (lecteurs réseau, NAS occupé) :
        // elle tourne sur son propre fil, la fenêtre des Paramètres reste utilisable et on peut aussi coller le chemin.
        choisir.Click += (_, _) =>
        {
            choisir.Enabled = false; choisir.Text = "Ouverture…";
            var depart = sortie.Text.Trim();
            var proprio = new Proprietaire(Handle);
            var t = new Thread(() =>
            {
                string choix = null;
                try
                {
                    using var o = new FolderBrowserDialog { Description = "Dossier où déposer les albums rippés", UseDescriptionForTitle = true, ShowNewFolderButton = true };
                    try { if (depart.Length > 0 && Directory.Exists(depart)) o.InitialDirectory = depart; } catch { }
                    if (o.ShowDialog(proprio) == DialogResult.OK) choix = o.SelectedPath;
                }
                catch { }
                BeginInvoke(() => { if (choix != null) sortie.Text = choix; choisir.Text = "Choisir…"; choisir.Enabled = true; });
            });
            t.SetApartmentState(ApartmentState.STA);
            t.IsBackground = true;
            t.Start();
        };
        Aide("Choisis ou colle le chemin du dossier musique de SonoWalk (sur le NAS, par exemple …\\Musique\\_À trier\\Rips CD). " +
             "Le dossier est créé s'il manque.");
        var auto = new CheckBox { Text = "Ripper automatiquement dès qu'un CD audio est inséré", Checked = c.RipAuto, AutoSize = true }; Ligne(auto);
        var ejecter = new CheckBox { Text = "Éjecter le CD à la fin", Checked = c.Ejecter, AutoSize = true }; Ligne(ejecter);
        var demarrage = new CheckBox { Text = "Lancer SonoWalk Rip au démarrage de Windows", Checked = c.Demarrage, AutoSize = true }; Ligne(demarrage);
        p.Controls.Add(new Label { Text = "Mises à jour", AutoSize = true, Anchor = AnchorStyles.Left }, 0, ligne);
        var adrMaj = new TextBox { Text = c.AdresseMaj, Dock = DockStyle.Fill }; p.Controls.Add(adrMaj, 1, ligne); p.SetColumnSpan(adrMaj, 2); ligne++;
        Aide("Adresse de SonoWalk-Rip.exe sur ton serveur SonoWalk (remplie toute seule au premier lancement) : l'appli s'y met à jour seule, jamais pendant un rip.");
        Aide(c.Decalage is int dec ? $"Réglage du lecteur : {dec:+0;-0;0} échantillons (trouvé automatiquement)."
                                   : "Réglage du lecteur : trouvé tout seul au premier CD connu d'AccurateRip (1 à 3 min de plus, une fois).");
        Aide($"SonoWalk Rip {Application.ProductVersion} — Tchangy Studio — cyanrip {Rip.VersionCyanrip} (LGPL)");
        var ok = new Button { Text = "Enregistrer", DialogResult = DialogResult.OK, Width = 110 };
        p.Controls.Add(ok, 2, ligne);
        AcceptButton = ok;
        ok.Click += (_, _) =>
        {
            var s = sortie.Text.Trim();
            if (s.Length > 0) { try { Directory.CreateDirectory(s); } catch (Exception e) { MessageBox.Show("Dossier inaccessible : " + e.Message, "SonoWalk Rip"); DialogResult = DialogResult.None; return; } }
            c.AdresseMaj = adrMaj.Text.Trim();
            c.SortieMusique = s; c.RipAuto = auto.Checked; c.Ejecter = ejecter.Checked; c.Demarrage = demarrage.Checked;
            c.Enregistrer();
        };
    }
}

/// <summary>Fenêtre propriétaire pour une boîte de dialogue ouverte depuis un autre fil.</summary>
class Proprietaire : IWin32Window
{
    public Proprietaire(IntPtr h) { Handle = h; }
    public IntPtr Handle { get; }
}
