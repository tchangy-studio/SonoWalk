using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;

namespace SonoWalkRip;

/// <summary>
/// Rip des CD audio (pas de protection) avec cyanrip, outil libre (LGPL) intégré à
/// l'appli : FLAC, titres et pochette depuis MusicBrainz, vérification AccurateRip. Le rip se fait dans un dossier
/// local, puis l'album est déposé sur le NAS (Musique\_À trier\Rips CD\Artiste\Album) : SonoWalk le voit au scan suivant.
/// </summary>
public static class Rip
{
    public const string VersionCyanrip = "0.9.3.1";
    static readonly Regex Avancement = new(@"track (\d+), progress - ([\d.]+)%", RegexOptions.Compiled);
    static readonly Regex NbPistes = new(@"Disc tracks:\s+(\d+)", RegexOptions.Compiled);
    static readonly Regex Decalage = new(@"Drive offset of ([+-]\d+) found", RegexOptions.Compiled);
    static readonly Regex Exacts = new(@"Tracks ripped accurately: (\d+)/(\d+)", RegexOptions.Compiled);
    // 0.2.4 : reprise d'un rip interrompu
    static readonly Regex DiscId = new(@"DiscID:\s+(\S+)", RegexOptions.Compiled);
    static readonly Regex PisteOk = new(@"Track (\d+) ripped and encoded successfully", RegexOptions.Compiled);
    const string FichierDisque = "disque.txt";      // ligne 1 : DiscID MusicBrainz, ligne 2 : nombre de pistes
    const string FichierPistes = "pistes_ok.txt";   // une piste finie par ligne (écrite au fil du rip)

    public static string Local => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SonoWalk Rip");

    /// <summary>Journal du dernier rip (commandes, sortie complète de cyanrip, résultat) : %LOCALAPPDATA%\SonoWalk Rip\journal.txt</summary>
    public static string Journal => Path.Combine(Local, "journal.txt");

    public static void Noter(string texte)
    {
        try { Directory.CreateDirectory(Local); File.AppendAllText(Journal, $"[{DateTime.Now:dd/MM HH:mm:ss}] {texte}{Environment.NewLine}"); } catch { }
    }

    public static void NouveauJournal()
    {
        try
        {   // 0.1.7 : chaque rip garde son journal (l'ancien est archivé à côté, les 20 derniers sont gardés)
            Directory.CreateDirectory(Local);
            if (File.Exists(Journal))
            {
                File.Move(Journal, Path.Combine(Local, $"journal-{File.GetLastWriteTime(Journal):yyyyMMdd-HHmmss}.txt"), true);
                foreach (var vieux in Directory.GetFiles(Local, "journal-*.txt").OrderByDescending(x => x).Skip(20)) File.Delete(vieux);
            }
            File.WriteAllText(Journal, $"SonoWalk Rip {System.Reflection.Assembly.GetEntryAssembly()?.GetName().Version}{Environment.NewLine}");
        }
        catch { }
    }

    /// <summary>Copie du journal à côté des rips (sur le NAS) : lisible depuis le serveur pour le dépannage.</summary>
    public static void PublierJournal(Config config)
    {
        try { if (Directory.Exists(config.SortieMusique)) File.Copy(Journal, Path.Combine(config.SortieMusique, "_journal SonoWalk Rip.txt"), true); } catch { }
    }

    /// <summary>cyanrip.exe, sorti de l'appli à la première utilisation.</summary>
    public static string Outil()
    {
        var chemin = Path.Combine(Local, "outils", $"cyanrip-{VersionCyanrip}.exe");
        if (File.Exists(chemin)) return chemin;
        using var s = typeof(Rip).Assembly.GetManifestResourceStream("cyanrip.exe")
                      ?? throw new Exception("cyanrip absent de cette version de l'appli.");
        Directory.CreateDirectory(Path.GetDirectoryName(chemin));
        var tmp = chemin + ".tmp";
        using (var f = File.Create(tmp)) s.CopyTo(f);
        File.Move(tmp, chemin, true);
        return chemin;
    }

    public class Suivi
    {
        public Action<string> Message;
        public Action<int?> Progression;
        public Action<int, int, double> Piste;           // 0.2.0 : piste, nombre de pistes, % de la piste
        public Action<string, string, string> Album;     // 0.2.0 : artiste, album, identifiant MusicBrainz de l'édition
    }

    static readonly Regex Trouve = new(@"Found MusicBrainz release:\s*(.+?)\s+-\s+(.+)$", RegexOptions.Compiled);
    static readonly Regex Edition = new(@"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b", RegexOptions.Compiled);

    /// <summary>Lance cyanrip et lit sa sortie (les lignes d'avancement finissent par \r, pas \n).</summary>
    static async Task<(int Code, string Sortie)> Lancer(string exe, IEnumerable<string> args, string dossier, Suivi suivi, Action<Process> demarre)
    {
        var psi = new ProcessStartInfo(exe)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
            WorkingDirectory = dossier, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        foreach (var a in args) psi.ArgumentList.Add(a);
        var tout = new StringBuilder();
        int pistes = 0;
        string edition = Edition1;
        using var p = new Process { StartInfo = psi };
        Noter($"> cyanrip {string.Join(' ', psi.ArgumentList)}   (dossier : {dossier})");
        p.Start();
        demarre?.Invoke(p);
        async Task Lire(StreamReader r)
        {
            var buf = new char[4096];
            var ligne = new StringBuilder();
            int n;
            while ((n = await r.ReadAsync(buf, 0, buf.Length)) > 0)
                for (int i = 0; i < n; i++)
                {
                    var c = buf[i];
                    if (c != '\r' && c != '\n') { ligne.Append(c); continue; }
                    if (ligne.Length == 0) continue;
                    var t = ligne.ToString().Trim(); ligne.Clear();
                    lock (tout) tout.AppendLine(t);
                    var mp = NbPistes.Match(t);
                    if (mp.Success) pistes = int.Parse(mp.Groups[1].Value);
                    var mok = PisteOk.Match(t);
                    if (mok.Success) try { File.AppendAllText(Path.Combine(dossier, FichierPistes), mok.Groups[1].Value + Environment.NewLine); } catch { }
                    var ma = Trouve.Match(t);
                    if (ma.Success) suivi?.Album?.Invoke(ma.Groups[2].Value.Trim(), ma.Groups[1].Value.Trim(), edition);
                    if (edition == null && (t.StartsWith("1 (ID:") || t.Contains("Release ID", StringComparison.OrdinalIgnoreCase)))
                    {
                        var me = Edition.Match(t);
                        if (me.Success) edition = me.Groups[1].Value;
                    }
                    var m = Avancement.Match(t);
                    if (m.Success && double.TryParse(m.Groups[2].Value, System.Globalization.NumberStyles.Float,
                                                     System.Globalization.CultureInfo.InvariantCulture, out var pc))
                    {
                        var piste = int.Parse(m.Groups[1].Value);
                        suivi?.Piste?.Invoke(piste, pistes, pc);
                        suivi?.Progression?.Invoke(pistes > 0 ? (int)Math.Min(99, ((piste - 1) + pc / 100) * 100 / pistes) : null);
                        suivi?.Message?.Invoke(pistes > 0 ? $"Piste {piste}/{pistes}" : $"Piste {piste}");
                    }
                }
        }
        await Task.WhenAll(Lire(p.StandardOutput), Lire(p.StandardError));
        await p.WaitForExitAsync();
        if (edition != null) Edition1 = edition;
        Noter($"code de sortie {p.ExitCode}{Environment.NewLine}{tout}");
        return (p.ExitCode, tout.ToString());
    }

    static bool MusicBrainzEnPanne(string s) =>
        s.Contains("MusicBrainz lookup failed") || s.Contains("Error fetching") || s.Contains("requesting/auth")
        || s.Contains("503") || s.Contains("Service Temporarily Unavailable");

    static string Edition1;   // 1re édition listée par MusicBrainz (gardée d'un lancement de cyanrip au suivant)

    public record Resultat(bool Ok, bool Depose, string Titre, string Message);

    public static async Task<Resultat> Ripper(Config config, string lettre, Suivi suivi, Action<Process> demarre)
    {
        var exe = Outil();
        Edition1 = null;
        var dest = Destination(config);
        if (string.IsNullOrWhiteSpace(dest))
            return new(false, false, "CD audio", "Dossier de la musique pas réglé dans l'appli (Paramètres).");
        try { Directory.CreateDirectory(dest); }
        catch (Exception e) { return new(false, false, "CD audio", "Dossier de la musique inaccessible : " + e.Message); }

        // 0.2.4 : identité du disque (DiscID, sans réseau) pour reprendre un rip interrompu de ce même CD
        var info = Path.Combine(Local, "info");
        Directory.CreateDirectory(info);
        suivi.Message?.Invoke("Lecture du CD…");
        var (_, sortieInfo) = await Lancer(exe, new[] { "-d", lettre, "-I", "-N", "-A", "-U", "-B" }, info, null, demarre);
        var idDisque = DiscId.Match(sortieInfo) is { Success: true } mi ? mi.Groups[1].Value : null;
        var totalDisque = NbPistes.Match(sortieInfo) is { Success: true } mt ? int.Parse(mt.Groups[1].Value) : 0;
        string travail = null;
        var faites = new SortedSet<int>();
        if (idDisque != null)
            foreach (var d in Directory.Exists(Path.Combine(Local, "rips")) ? Directory.GetDirectories(Path.Combine(Local, "rips")) : Array.Empty<string>())
                if (LireDisque(d) is { } ld && ld.Id == idDisque) { travail = d; faites = PistesFaites(d); break; }
        var reprise = travail != null && faites.Count > 0 && totalDisque > 0 && faites.Count < totalDisque;
        if (travail == null || !reprise)
        {
            if (travail != null) try { Directory.Delete(travail, true); } catch { }
            travail = Path.Combine(Local, "rips", DateTime.Now.ToString("yyyyMMdd-HHmmss"));
            Directory.CreateDirectory(travail);
            faites.Clear();
            if (idDisque != null) File.WriteAllText(Path.Combine(travail, FichierDisque), $"{idDisque}{Environment.NewLine}{totalDisque}{Environment.NewLine}");
        }
        else
        {   // les pistes finies attendent dans « rip-reprise » ; la piste coupée en cours de route est refaite
            var attente = Path.Combine(travail, "rip-reprise");
            Directory.CreateDirectory(attente);
            foreach (var f in Directory.EnumerateFiles(travail, "*", SearchOption.AllDirectories).ToList())
            {
                if (Path.GetDirectoryName(f) == travail || f.StartsWith(attente + Path.DirectorySeparatorChar)) continue;
                var garder = f.EndsWith(".flac", StringComparison.OrdinalIgnoreCase)
                             && int.TryParse(Path.GetFileNameWithoutExtension(f), out var n) && faites.Contains(n);
                try { if (garder) File.Move(f, Path.Combine(attente, Path.GetFileName(f)), true); else File.Delete(f); } catch { }
            }
            foreach (var d in Directory.GetDirectories(travail))
                if (d != attente) try { Directory.Delete(d, true); } catch { }
            Noter($"reprise du rip de ce CD : {faites.Count}/{totalDisque} pistes déjà faites ({string.Join(",", faites)})");
        }

        // réglage du lecteur (décalage en échantillons) : cherché une fois, sur un CD connu d'AccurateRip
        if (config.Decalage == null)
        {
            suivi.Message?.Invoke("Réglage du lecteur (une seule fois, 1 à 3 min)…");
            var (_, o) = await Lancer(exe, new[] { "-d", lettre, "-f" }, travail, suivi, demarre);
            var m = Decalage.Match(o);
            if (m.Success) { config.Decalage = int.Parse(m.Groups[1].Value); config.Enregistrer(); }
            suivi.Progression?.Invoke(null);
        }
        var dec = (config.Decalage ?? 0).ToString();

        // 0.1.5 : noms neutres côté cyanrip (il échoue sur certains caractères, ex. « … »), l'appli renomme ensuite
        var base_ = new List<string> { "-d", lettre, "-s", dec, "-o", "flac", "-D", "rip", "-F", "{track}", "-L", "rip", "-M", "rip" };
        if (reprise)
        {   // seulement les pistes qui manquent ; le disque a déjà montré qu'il se lisait mal : moins de relectures par
            // passage abîmé (3 au lieu de 10, paranoïa légère), sinon une rayure peut bloquer une piste pendant des heures
            var restent = Enumerable.Range(1, totalDisque).Where(n => !faites.Contains(n)).ToList();
            base_.AddRange(new[] { "-l", string.Join(",", restent), "-r", "3", "-P", "1" });
            suivi.Message?.Invoke($"Reprise à la piste {restent[0]} ({faites.Count} pistes déjà faites)…");
        }
        else suivi.Message?.Invoke("Lecture du CD et recherche de l'album…");
        var (code, sortie) = await Lancer(exe, base_, travail, suivi, demarre);
        // 0.2.1 : MusicBrainz saturé (« Error fetching/requesting/auth », 503) : deux nouveaux essais avant de ripper sans titres
        for (int essai = 1; essai <= 2 && code != 0 && MusicBrainzEnPanne(sortie); essai++)
        {
            suivi.Message?.Invoke($"MusicBrainz ne répond pas, nouvel essai dans 20 s ({essai}/2)…");
            await Task.Delay(20000);
            (code, sortie) = await Lancer(exe, base_, travail, suivi, demarre);
        }
        if (code != 0 && sortie.Contains("Multiple releases found"))
        {   // plusieurs éditions de l'album sur MusicBrainz : la première (titres identiques en pratique)
            suivi.Message?.Invoke("Plusieurs éditions trouvées : première retenue…");
            (code, sortie) = await Lancer(exe, base_.Concat(new[] { "-R", "1" }), travail, suivi, demarre);
        }
        if (code != 0 && (sortie.Contains("Unable to find release info") || MusicBrainzEnPanne(sortie)))
        {   // CD inconnu de MusicBrainz (ou MusicBrainz injoignable) : rip quand même ; le serveur SonoWalk retrouve
            // ensuite l'album d'après la durée des pistes et remet les titres (rattrapage du 06/12/2026)
            suivi.Message?.Invoke("Album inconnu de MusicBrainz : rip sans les titres…");
            (code, sortie) = await Lancer(exe, base_.Concat(new[] { "-N", "-a", $"album=CD du {DateTime.Now:yyyy-MM-dd HH'h'mm}:album_artist=Inconnu" }),
                                          travail, suivi, demarre);
        }

        // 0.2.4 : reprise : les pistes déjà faites rejoignent les nouvelles, un seul album
        var enAttente = Path.Combine(travail, "rip-reprise");
        if (Directory.Exists(enAttente))
        {
            var album = Directory.GetDirectories(travail).FirstOrDefault(d => d != enAttente && Directory.EnumerateFiles(d, "*.flac").Any());
            if (album != null)
            {
                foreach (var f in Directory.GetFiles(enAttente)) try { File.Move(f, Path.Combine(album, Path.GetFileName(f)), false); } catch { }
                try { Directory.Delete(enAttente, true); } catch { }
            }
        }
        // 0.2.4 : rip incomplet (CD éjecté en cours de route…) : rien n'est déposé, on garde les pistes finies
        faites = PistesFaites(travail);
        if (idDisque != null && totalDisque > 0 && faites.Count < totalDisque && Directory.EnumerateFiles(travail, "*.flac", SearchOption.AllDirectories).Any())
        {
            var suivante = Enumerable.Range(1, totalDisque).First(n => !faites.Contains(n));
            Noter($"rip interrompu : {faites.Count}/{totalDisque} pistes gardées pour la reprise");
            return new(false, false, "CD audio",
                $"Rip interrompu : {faites.Count}/{totalDisque} pistes gardées. Remets ce CD : le rip reprendra à la piste {suivante}.");
        }

        // dépôt sur le NAS
        var albums = Directory.GetDirectories(travail)
                              .Where(a => Directory.EnumerateFiles(a, "*.flac").Any()).ToList();
        if (albums.Count == 0)
        {
            var derniere = sortie.Split('\n').Select(l => l.Trim()).LastOrDefault(l => l.Length > 0) ?? "";
            return new(false, false, "CD audio", $"Rien n'a été rippé (code {code}) : {derniere}");
        }
        string titre = "CD audio";
        int nb = 0;
        foreach (var album in albums)
        {
            var (artiste, nom) = Ranger(album);
            titre = $"{artiste} — {nom}";
            nb += Directory.EnumerateFiles(album, "*.flac").Count();
            suivi.Message?.Invoke("Dépôt sur le NAS…");
            var cible = Path.Combine(dest, artiste, nom);
            for (int i = 2; Directory.Exists(cible); i++) cible = Path.Combine(dest, artiste, $"{nom} ({i})");
            Copier(album, cible);
        }
        try { Directory.Delete(travail, true); } catch { }

        var ex = Exacts.Match(sortie);
        var verif = ex.Success ? $", {ex.Groups[1].Value}/{ex.Groups[2].Value} vérifiés AccurateRip" : "";
        var msg = code == 0
            ? $"{nb} titres en FLAC{verif}. SonoWalk le range tout seul (et remplace l'ancienne version s'il y en a une)."
            : $"{nb} titres en FLAC, mais avec des erreurs de lecture (CD rayé ?){verif}. Vérifie l'album dans SonoWalk.";
        return new(code == 0, true, titre, msg);
    }

    /// <summary>Dossier de dépôt : « _À trier » choisi -> « _À trier\Rips CD », le dossier que SonoWalk range tout seul.</summary>
    public static string Destination(Config config)
    {
        var d = config.SortieMusique;
        if (string.IsNullOrWhiteSpace(d)) return d;
        var nom = Path.GetFileName(d.TrimEnd('\\', '/'));
        return string.Equals(nom, "_À trier", StringComparison.OrdinalIgnoreCase) ? Path.Combine(d, "Rips CD") : d;
    }

    static (string Id, int Total)? LireDisque(string travail)
    {
        try
        {
            var l = File.ReadAllLines(Path.Combine(travail, FichierDisque));
            return (l[0].Trim(), l.Length > 1 && int.TryParse(l[1], out var n) ? n : 0);
        }
        catch { return null; }
    }

    static SortedSet<int> PistesFaites(string travail)
    {
        var s = new SortedSet<int>();
        try { foreach (var l in File.ReadAllLines(Path.Combine(travail, FichierPistes))) if (int.TryParse(l.Trim(), out var n)) s.Add(n); } catch { }
        return s;
    }

    /// <summary>0.2.4 : rip interrompu, gardé pour reprendre quand on remet le même CD.</summary>
    static bool EnAttenteDeReprise(string travail) =>
        LireDisque(travail) is { } ld && ld.Total > 0 && PistesFaites(travail).Count < ld.Total
        && Directory.GetCreationTime(travail) > DateTime.Now.AddDays(-30);

    /// <summary>Reprise au démarrage : dépose les rips restés en local (FLAC présents), retire les dossiers vides.</summary>
    public static string Reprendre(Config config)
    {
        var racine = Path.Combine(Local, "rips");
        if (!Directory.Exists(racine)) return null;
        var dest = Destination(config);
        string fait = null;
        foreach (var travail in Directory.GetDirectories(racine))
        {
            if (EnAttenteDeReprise(travail)) continue;     // 0.2.4 : attend que le même CD revienne
            var albums = Directory.GetDirectories(travail).Where(a => Directory.EnumerateFiles(a, "*.flac").Any()).ToList();
            if (albums.Count == 0)
            {
                if (!Directory.EnumerateFiles(travail, "*.flac", SearchOption.AllDirectories).Any())
                    try { Directory.Delete(travail, true); } catch { }
                continue;
            }
            NouveauJournal();
            Noter($"reprise d'un rip resté en local : {travail}");
            Directory.CreateDirectory(dest);
            foreach (var album in albums)
            {
                var (artiste, nom) = Ranger(album);
                var cible = Path.Combine(dest, artiste, nom);
                for (int i = 2; Directory.Exists(cible); i++) cible = Path.Combine(dest, artiste, $"{nom} ({i})");
                Copier(album, cible);
                Noter($"déposé : {cible}");
                fait = $"{artiste} — {nom}";
            }
            try { Directory.Delete(travail, true); } catch { }
        }
        return fait;
    }

    /// <summary>0.1.5 : lit les étiquettes des FLAC, renomme les pistes « 01 - Titre.flac » et renvoie (artiste, album) nettoyés.</summary>
    static (string, string) Ranger(string album)
    {
        string artiste = null, nom = null;
        foreach (var f in Directory.GetFiles(album, "*.flac").OrderBy(x => x))
        {
            var t = Etiquettes(f);
            artiste ??= t.GetValueOrDefault("ALBUMARTIST") ?? t.GetValueOrDefault("ALBUM ARTIST") ?? t.GetValueOrDefault("ARTIST");
            nom ??= t.GetValueOrDefault("ALBUM");
            var num = int.TryParse((t.GetValueOrDefault("TRACKNUMBER") ?? Path.GetFileNameWithoutExtension(f)).Split('/')[0], out var n) ? n : 0;
            var titre = t.GetValueOrDefault("TITLE");
            var nouveau = Path.Combine(album, Propre($"{num:00}" + (string.IsNullOrWhiteSpace(titre) ? "" : " - " + titre), "piste") + ".flac");
            if (!string.Equals(nouveau, f, StringComparison.OrdinalIgnoreCase) && !File.Exists(nouveau)) File.Move(f, nouveau);
        }
        artiste = Propre(artiste, "Inconnu"); nom = Propre(nom, $"CD du {DateTime.Now:yyyy-MM-dd}");
        foreach (var f in Directory.GetFiles(album, "rip.*"))
        {   // journal gardé sous le nom de l'album ; la feuille CUE citait les anciens noms de fichiers : retirée
            if (f.EndsWith(".cue", StringComparison.OrdinalIgnoreCase)) { File.Delete(f); continue; }
            var d = Path.Combine(album, nom + Path.GetExtension(f));
            if (!File.Exists(d)) File.Move(f, d);
        }
        return (artiste, nom);
    }

    /// <summary>Nom utilisable comme dossier/fichier Windows (caractères interdits remplacés, pas de point ni d'espace final).</summary>
    static string Propre(string texte, string defaut)
    {
        if (string.IsNullOrWhiteSpace(texte)) return defaut;
        var interdits = Path.GetInvalidFileNameChars();
        var r = new string(texte.Select(c => interdits.Contains(c) ? ' ' : c).ToArray());
        r = System.Text.RegularExpressions.Regex.Replace(r, @"\s+", " ").Trim().TrimEnd('.', ' ');
        if (r.Length > 120) r = r[..120].TrimEnd('.', ' ');
        return r.Length == 0 ? defaut : r;
    }

    /// <summary>Étiquettes Vorbis d'un FLAC (bloc VORBIS_COMMENT), clés en majuscules.</summary>
    static Dictionary<string, string> Etiquettes(string fichier)
    {
        var res = new Dictionary<string, string>();
        try
        {
            using var br = new BinaryReader(File.OpenRead(fichier));
            if (Encoding.ASCII.GetString(br.ReadBytes(4)) != "fLaC") return res;
            bool dernier = false;
            while (!dernier)
            {
                var h = br.ReadBytes(4); dernier = (h[0] & 0x80) != 0; int type = h[0] & 0x7F, lg = (h[1] << 16) | (h[2] << 8) | h[3];
                if (type != 4) { br.BaseStream.Seek(lg, SeekOrigin.Current); continue; }
                var vendeur = br.ReadInt32(); br.ReadBytes(vendeur);
                var nb = br.ReadInt32();
                for (int i = 0; i < nb; i++)
                {
                    var l = br.ReadInt32(); var c = Encoding.UTF8.GetString(br.ReadBytes(l)); var e = c.IndexOf('=');
                    if (e > 0) res.TryAdd(c[..e].ToUpperInvariant(), c[(e + 1)..]);
                }
                break;
            }
        }
        catch { }
        return res;
    }

    static void Copier(string source, string cible)
    {
        Directory.CreateDirectory(cible);
        foreach (var f in Directory.GetFiles(source))
        {
            if (f.EndsWith(".bin", StringComparison.OrdinalIgnoreCase)) continue;   // partie données d'un CD enrichi
            var d = Path.Combine(cible, Path.GetFileName(f));
            File.Copy(f, d + ".partiel", true);
            File.Move(d + ".partiel", d, true);
        }
        foreach (var d in Directory.GetDirectories(source)) Copier(d, Path.Combine(cible, Path.GetFileName(d)));
    }
}
