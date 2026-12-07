using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Serialization;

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
            if (Demarrage) k?.SetValue("SonoWalk Rip", $"\"{Environment.ProcessPath}\" --discret");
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
        if (args.Contains("--desinstaller")) { Installation.Desinstaller(); return; }
        using var seul = new Mutex(true, "SonoWalk-Rip", out var premier);
        if (!premier)
        {   // déjà ouvert : on demande à l'instance en cours de montrer sa fenêtre
            try { using var e = EventWaitHandle.OpenExisting("SonoWalk-Rip-montrer"); e.Set(); }
            catch { MessageBox.Show("SonoWalk Rip est déjà ouvert (icône près de l'horloge).", "SonoWalk Rip"); }
            return;
        }
        // 0.2.0 : installation propre (%LOCALAPPDATA%\Programs\SonoWalk Rip) : copie puis relance depuis là
        if (Installation.Installer(args)) return;
        ApplicationConfiguration.Initialize();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) => Rip.Noter("erreur imprévue (fenêtre) : " + e.Exception);
        AppDomain.CurrentDomain.UnhandledException += (_, e) => Rip.Noter("erreur imprévue (fatale) : " + e.ExceptionObject);
        TaskScheduler.UnobservedTaskException += (_, e) => { Rip.Noter("erreur imprévue (tâche) : " + e.Exception); e.SetObserved(); };
        Application.Run(new Appli(args.Contains("--discret")));
    }

    public static Icon Icone()
    {
        using var s = typeof(Programme).Assembly.GetManifestResourceStream("sonowalk.ico");
        return s != null ? new Icon(s) : SystemIcons.Application;
    }
}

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

/// <summary>Une ligne de l'historique des rips (%LOCALAPPDATA%\SonoWalk Rip\historique.json, 50 gardées).</summary>
public class Entree
{
    public string Quand { get; set; }
    public string Titre { get; set; }
    public bool Ok { get; set; }
    public string Message { get; set; }
    public string Journal { get; set; }
    public bool Range { get; set; }      // le serveur a rangé (et peut-être reconnu) l'album : plus besoin de demander
    public int Essais { get; set; }
}

/// <summary>Ce que la fenêtre affiche (envoyé en entier à chaque changement).</summary>
public class EtatFenetre
{
    public string Version { get; set; }
    public string Cyanrip { get; set; }
    public string Statut { get; set; } = "Prêt";
    public bool Cd { get; set; }
    public string Lecteur { get; set; }
    public bool EnCours { get; set; }
    public EtatRip Rip { get; set; }
    public List<Entree> Historique { get; set; } = new();
    public object Config { get; set; }
    public string Maj { get; set; } = "";
    public bool MajEnCours { get; set; }
    public bool Installee { get; set; }
}

public class EtatRip
{
    public string Artiste { get; set; } = "";
    public string Album { get; set; } = "Lecture du CD…";
    public string Pochette { get; set; }
    public int Pc { get; set; }
    public string Message { get; set; } = "";
    public int Total { get; set; }
    public List<EtatPiste> Pistes { get; set; } = new();
    public bool Fini { get; set; }
    public bool Ok { get; set; }
}

public class EtatPiste
{
    public int N { get; set; }
    public int Pc { get; set; }
    public bool Fini { get; set; }
}

/// <summary>
/// SonoWalk Rip 0.2.0 : une fenêtre aux couleurs de SonoWalk (CD en cours, pistes, historique, journal, paramètres,
/// mises à jour) + l'icône près de l'horloge. Un CD audio inséré → rip FLAC (cyanrip) → album déposé sur le NAS →
/// SonoWalk le range tout seul. Le CD sort tout seul : on enchaîne.
/// </summary>
public class Appli : ApplicationContext
{
    readonly NotifyIcon icone = new();
    readonly System.Windows.Forms.Timer minuteur = new() { Interval = 3000 };
    readonly System.Windows.Forms.Timer suivi = new() { Interval = 60000 };
    readonly SynchronizationContext ui;
    readonly Config config = Config.Charger();
    readonly Fenetre fenetre = new();
    readonly EtatFenetre etat = new();
    readonly MiseAJour maj;
    readonly EventWaitHandle montrer = new(false, EventResetMode.AutoReset, "SonoWalk-Rip-montrer");
    Dictionary<string, bool> avant;
    bool enCours;

    static string FichierHistorique => Path.Combine(Rip.Local, "historique.json");
    static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase, DefaultIgnoreCondition = JsonIgnoreCondition.Never };

    public Appli(bool discret)
    {
        var fil = new Control(); fil.CreateControl();
        ui = new FilInterface(fil);
        etat.Version = MiseAJour.Actuelle.ToString(3);
        etat.Cyanrip = Rip.VersionCyanrip;
        etat.Installee = Installation.EstInstallee;
        try { etat.Historique = JsonSerializer.Deserialize<List<Entree>>(File.ReadAllText(FichierHistorique)) ?? new(); } catch { }

        icone.Icon = Programme.Icone(); icone.Text = "SonoWalk Rip"; icone.Visible = true;
        var menu = new ContextMenuStrip();
        menu.Items.Add("Ouvrir SonoWalk Rip", null, (_, _) => Montrer());
        menu.Items.Add("Ripper le CD maintenant", null, (_, _) => { foreach (var l in CdAudio()) Lancer(l); });
        menu.Items.Add("Éjecter", null, (_, _) => { foreach (var d in Lecteurs()) Ejecter(d); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Quitter", null, (_, _) => Quitter());
        icone.ContextMenuStrip = menu;
        icone.MouseClick += (_, e) => { if (e.Button == MouseButtons.Left) Montrer(); };
        fenetre.Message += m => ui.Post(_ => Recu(m), null);
        fenetre.Pret += () => ui.Post(_ => Publier(), null);

        // une 2e ouverture (raccourci, menu Démarrer) montre la fenêtre de l'instance en cours
        ThreadPool.RegisterWaitForSingleObject(montrer, (_, _) => ui.Post(_ => Montrer(), null), null, -1, false);

        minuteur.Tick += (_, _) => Tour();
        minuteur.Start();
        suivi.Tick += (_, _) => SuivreRangement();
        suivi.Start();
        if (string.IsNullOrWhiteSpace(config.AdresseMaj) && Installation.Origine is string o) config.AdresseMaj = o;
        maj = new MiseAJour("SonoWalk Rip")
        {
            Manifeste = () => string.IsNullOrWhiteSpace(config.AdresseMaj) ? "" : Path.ChangeExtension(config.AdresseMaj, ".json"),
            Telechargement = () => config.AdresseMaj,
            Travail = () => enCours,
            Quitter = () => ui.Post(_ => Quitter(), null),
        };
        maj.Info += m => ui.Post(_ => { etat.Maj = m; Publier(); }, null);
        maj.Demarrer();
        if (!string.IsNullOrWhiteSpace(config.SortieMusique)) { config.Enregistrer(); Reprendre(); }
        if (!discret || string.IsNullOrWhiteSpace(config.SortieMusique)) ui.Post(_ => Montrer(), null);
    }

    void Montrer()
    {
        if (!fenetre.Visible) fenetre.Show();
        if (fenetre.WindowState == FormWindowState.Minimized) fenetre.WindowState = FormWindowState.Normal;
        fenetre.Activate();
        Publier();
    }

    void Quitter()
    {
        icone.Visible = false;
        fenetre.Fermer();
        Application.Exit();
    }

    /// <summary>Envoie tout l'état à la fenêtre (fil de l'interface).</summary>
    void Publier()
    {
        etat.EnCours = enCours;
        etat.Config = new
        {
            sortie = config.SortieMusique, depot = Rip.Destination(config), auto = config.RipAuto, ejecter = config.Ejecter,
            demarrage = config.Demarrage, adresse = config.AdresseMaj, decalage = config.Decalage
        };
        fenetre.Envoyer(JsonSerializer.Serialize(etat, Json));
        var t = "SonoWalk Rip — " + etat.Statut;
        icone.Text = t.Length > 63 ? t[..63] : t;
    }

    /// <summary>Ce que demande la fenêtre (boutons).</summary>
    async void Recu(JsonElement m)
    {
        var action = m.TryGetProperty("action", out var a) ? a.GetString() : "";
        switch (action)
        {
            case "pret": Publier(); break;
            case "ripper": foreach (var l in CdAudio()) Lancer(l); break;
            case "ejecter": foreach (var d in Lecteurs()) Ejecter(d); break;
            case "dossier":
                var d2 = Rip.Destination(config);
                if (Directory.Exists(d2)) System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(d2) { UseShellExecute = true });
                break;
            case "journal":
                var nom = m.TryGetProperty("fichier", out var f) ? f.GetString() : null;
                var chemin = string.IsNullOrEmpty(nom) ? Rip.Journal : Path.Combine(Rip.Local, "journaux", Path.GetFileName(nom));
                string texte;
                try { texte = File.ReadAllText(chemin); } catch { texte = "(journal introuvable)"; }
                fenetre.Envoyer(JsonSerializer.Serialize(new { journal = texte, fichier = nom ?? "" }, Json));
                break;
            case "choisir": Choisir(); break;
            case "reglages":
                try
                {
                    var s = m.GetProperty("sortie").GetString()?.Trim() ?? "";
                    if (s.Length > 0) Directory.CreateDirectory(s);
                    config.SortieMusique = s;
                    config.RipAuto = m.GetProperty("auto").GetBoolean();
                    config.Ejecter = m.GetProperty("ejecter").GetBoolean();
                    config.Demarrage = m.GetProperty("demarrage").GetBoolean();
                    config.AdresseMaj = m.GetProperty("adresse").GetString()?.Trim() ?? "";
                    config.Enregistrer();
                    etat.Statut = "Paramètres enregistrés";
                }
                catch (Exception e) { etat.Statut = "Dossier inaccessible : " + e.Message; }
                Publier();
                break;
            case "maj":
                if (etat.MajEnCours) break;
                etat.MajEnCours = true; etat.Maj = "Recherche d'une mise à jour…"; Publier();
                var r = await maj.Verifier();
                etat.MajEnCours = false; etat.Maj = r; Publier();
                break;
        }
    }

    void Choisir()
    {
        var depart = config.SortieMusique;
        var proprio = new Proprietaire(fenetre.Handle);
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
            if (choix != null) ui.Post(_ => { config.SortieMusique = choix; config.Enregistrer(); Publier(); }, null);
        });
        t.SetApartmentState(ApartmentState.STA);
        t.IsBackground = true;
        t.Start();
    }

    /// <summary>Rips terminés par cyanrip mais jamais déposés (appli fermée ou tombée) : rangés et déposés au démarrage.</summary>
    async void Reprendre()
    {
        enCours = true;
        try
        {
            var r = await Task.Run(() => Rip.Reprendre(config));
            if (r != null)
            {
                Rip.PublierJournal(config);
                Historiser(new Entree { Quand = DateTime.Now.ToString("dd/MM HH:mm"), Titre = r, Ok = true, Message = "Rip retrouvé au démarrage et déposé sur le NAS." });
                etat.Statut = "Rip retrouvé et déposé : " + r;
                Montrer();
            }
        }
        catch (Exception e) { Rip.Noter("reprise impossible : " + e); }
        finally { enCours = false; Publier(); }
    }

    /// <summary>
    /// Toutes les minutes : le serveur dit ce qu'il a fait de chaque rip récent (/api/rips/etat). Un CD « Inconnu »
    /// reconnu ensuite prend son vrai nom dans l'historique (07/12). On arrête de demander au bout d'une heure.
    /// </summary>
    async void SuivreRangement()
    {
        var attente = etat.Historique.Where(e => e.Ok && !e.Range && e.Essais < 60 && e.Titre != null && e.Titre.Contains(" — ")).Take(10).ToList();
        if (attente.Count == 0 || string.IsNullOrWhiteSpace(config.AdresseMaj)) return;
        string json;
        try { var u = new Uri(config.AdresseMaj); json = await maj.Lire($"{u.Scheme}://{u.Authority}/api/rips/etat"); }
        catch { return; }
        var change = false;
        try
        {
            using var d = JsonDocument.Parse(json);
            foreach (var e in attente)
            {
                e.Essais++; change = true;
                var cle = e.Titre[(e.Titre.IndexOf(" — ") + 3)..];
                if (!d.RootElement.TryGetProperty(cle, out var r)) continue;
                e.Titre = r.GetProperty("titre").GetString() ?? e.Titre;
                e.Message = "Rangé par SonoWalk : " + r.GetProperty("message").GetString();
                e.Range = true;
                Rip.Noter("rangement : " + e.Titre);
            }
        }
        catch { return; }
        if (!change) return;
        try { File.WriteAllText(FichierHistorique, JsonSerializer.Serialize(etat.Historique)); } catch { }
        Publier();
    }

    void Historiser(Entree e)
    {
        try
        {
            var dossier = Path.Combine(Rip.Local, "journaux");
            Directory.CreateDirectory(dossier);
            var nom = $"rip-{DateTime.Now:yyyyMMdd-HHmmss}.txt";
            if (File.Exists(Rip.Journal)) File.Copy(Rip.Journal, Path.Combine(dossier, nom), true);
            e.Journal = nom;
        }
        catch { }
        etat.Historique.Insert(0, e);
        if (etat.Historique.Count > 50) etat.Historique.RemoveRange(50, etat.Historique.Count - 50);
        try { File.WriteAllText(FichierHistorique, JsonSerializer.Serialize(etat.Historique)); } catch { }
    }

    static IEnumerable<string> Lecteurs() =>
        DriveInfo.GetDrives().Where(d => d.DriveType == DriveType.CDRom).Select(d => d.Name.Substring(0, 2).ToUpperInvariant());

    static bool EstCdAudio(string lettre)
    {
        try { return SonoWalkRip.CdAudio.EstMusique(new DriveInfo(lettre)); }
        catch { return false; }
    }

    static List<string> CdAudio() => Lecteurs().Where(EstCdAudio).ToList();

    void Tour()
    {
        if (enCours) return;   // on ne touche pas au lecteur pendant que cyanrip le lit
        var maintenant = Lecteurs().ToDictionary(l => l, EstCdAudio);
        if (avant != null && config.RipAuto)
            foreach (var (l, audio) in maintenant)
                if (audio && !(avant.TryGetValue(l, out var a) && a)) { Lancer(l); return; }
        avant = maintenant;
        var cd = maintenant.FirstOrDefault(x => x.Value);
        var statut = cd.Key != null ? $"CD audio prêt dans {cd.Key}" : string.IsNullOrWhiteSpace(config.SortieMusique) ? "Choisis le dossier musique (Paramètres)" : "Prêt — mets un CD audio";
        if (statut != etat.Statut || etat.Cd != (cd.Key != null))
        {
            if (!etat.Statut.StartsWith("Rip retrouvé") || cd.Key != null) etat.Statut = statut;
            etat.Cd = cd.Key != null; etat.Lecteur = cd.Key;
            Publier();
        }
    }

    async void Lancer(string lettre)
    {
        if (enCours) return;
        if (string.IsNullOrWhiteSpace(config.SortieMusique)) { etat.Statut = "Choisis d'abord le dossier musique (Paramètres)"; Montrer(); return; }
        enCours = true;
        etat.Rip = new EtatRip();
        etat.Statut = $"Rip en cours ({lettre})";
        etat.Lecteur = lettre;
        Montrer();
        var suivi = new Rip.Suivi
        {
            Message = m => ui.Post(_ => { etat.Rip.Message = m; Publier(); }, null),
            Progression = p => ui.Post(_ => { if (p is int v) etat.Rip.Pc = v; }, null),
            Piste = (n, total, pc) => ui.Post(_ =>
            {
                var r = etat.Rip;
                if (total > 0 && r.Pistes.Count != total) { r.Total = total; r.Pistes = Enumerable.Range(1, total).Select(i => new EtatPiste { N = i }).ToList(); }
                foreach (var p in r.Pistes) { if (p.N < n) { p.Fini = true; p.Pc = 100; } else if (p.N == n) p.Pc = (int)pc; }
                Publier();
            }, null),
            Album = (artiste, album, id) => ui.Post(_ =>
            {
                if (!string.IsNullOrEmpty(artiste)) etat.Rip.Artiste = artiste;
                if (!string.IsNullOrEmpty(album)) etat.Rip.Album = album;
                if (!string.IsNullOrEmpty(id)) etat.Rip.Pochette = $"https://coverartarchive.org/release/{id}/front-250";
                Publier();
            }, null),
        };
        Entree entree;
        try
        {
            Rip.NouveauJournal();
            Rip.Noter($"rip du lecteur {lettre} vers {Rip.Destination(config)}");
            var r = await Task.Run(() => Rip.Ripper(config, lettre, suivi, null));
            Rip.Noter($"résultat : {(r.Ok ? "ok" : "ERREUR")} — {r.Message}");
            entree = new Entree { Quand = DateTime.Now.ToString("dd/MM HH:mm"), Titre = r.Titre, Ok = r.Ok, Message = r.Message };
            etat.Rip.Fini = true; etat.Rip.Ok = r.Ok; etat.Rip.Message = r.Message; etat.Rip.Pc = r.Depose ? 100 : etat.Rip.Pc;
            if (r.Depose) foreach (var p in etat.Rip.Pistes) { p.Fini = true; p.Pc = 100; }
            etat.Statut = r.Ok ? "Rip terminé ✓" : "Rip en erreur";
            if (r.Depose && config.Ejecter) Ejecter(lettre);
        }
        catch (Exception e)
        {
            Rip.Noter("exception : " + e);
            entree = new Entree { Quand = DateTime.Now.ToString("dd/MM HH:mm"), Titre = "CD audio", Ok = false, Message = e.Message };
            etat.Rip.Fini = true; etat.Rip.Ok = false; etat.Rip.Message = e.Message; etat.Statut = "Rip impossible";
        }
        enCours = false;
        Rip.PublierJournal(config);
        Historiser(entree);
        avant = null;   // le CD suivant sera vu comme « nouveau »
        Montrer();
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
}

/// <summary>Fenêtre propriétaire pour une boîte de dialogue ouverte depuis un autre fil.</summary>
class Proprietaire : IWin32Window
{
    public Proprietaire(IntPtr h) { Handle = h; }
    public IntPtr Handle { get; }
}
