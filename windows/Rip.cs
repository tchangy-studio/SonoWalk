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

    static string Local => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SonoWalk Rip");

    /// <summary>Journal du dernier rip (commandes, sortie complète de cyanrip, résultat) : %LOCALAPPDATA%\SonoWalk Rip\journal.txt</summary>
    public static string Journal => Path.Combine(Local, "journal.txt");

    public static void Noter(string texte)
    {
        try { Directory.CreateDirectory(Local); File.AppendAllText(Journal, $"[{DateTime.Now:dd/MM HH:mm:ss}] {texte}{Environment.NewLine}"); } catch { }
    }

    public static void NouveauJournal()
    {
        try { Directory.CreateDirectory(Local); File.WriteAllText(Journal, $"SonoWalk Rip {System.Reflection.Assembly.GetEntryAssembly()?.GetName().Version}{Environment.NewLine}"); } catch { }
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
    }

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
                    var m = Avancement.Match(t);
                    if (m.Success && double.TryParse(m.Groups[2].Value, System.Globalization.NumberStyles.Float,
                                                     System.Globalization.CultureInfo.InvariantCulture, out var pc))
                    {
                        var piste = int.Parse(m.Groups[1].Value);
                        suivi.Progression?.Invoke(pistes > 0 ? (int)Math.Min(99, ((piste - 1) + pc / 100) * 100 / pistes) : null);
                        suivi.Message?.Invoke(pistes > 0 ? $"Piste {piste}/{pistes}" : $"Piste {piste}");
                    }
                }
        }
        await Task.WhenAll(Lire(p.StandardOutput), Lire(p.StandardError));
        await p.WaitForExitAsync();
        Noter($"code de sortie {p.ExitCode}{Environment.NewLine}{tout}");
        return (p.ExitCode, tout.ToString());
    }

    public record Resultat(bool Ok, bool Depose, string Titre, string Message);

    public static async Task<Resultat> Ripper(Config config, string lettre, Suivi suivi, Action<Process> demarre)
    {
        var exe = Outil();
        var dest = config.SortieMusique;
        if (string.IsNullOrWhiteSpace(dest))
            return new(false, false, "CD audio", "Dossier de la musique pas réglé dans l'appli (Paramètres).");
        try { Directory.CreateDirectory(dest); }
        catch (Exception e) { return new(false, false, "CD audio", "Dossier de la musique inaccessible : " + e.Message); }

        var travail = Path.Combine(Local, "rips", DateTime.Now.ToString("yyyyMMdd-HHmmss"));
        Directory.CreateDirectory(travail);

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

        var base_ = new List<string> { "-d", lettre, "-s", dec, "-o", "flac", "-D", "{album_artist}/{album}" };
        suivi.Message?.Invoke("Lecture du CD et recherche de l'album…");
        var (code, sortie) = await Lancer(exe, base_, travail, suivi, demarre);
        if (code != 0 && sortie.Contains("Multiple releases found"))
        {   // plusieurs éditions de l'album sur MusicBrainz : la première (titres identiques en pratique)
            suivi.Message?.Invoke("Plusieurs éditions trouvées : première retenue…");
            (code, sortie) = await Lancer(exe, base_.Concat(new[] { "-R", "1" }), travail, suivi, demarre);
        }
        if (code != 0 && (sortie.Contains("Unable to find release info") || sortie.Contains("MusicBrainz lookup failed")))
        {   // CD inconnu de MusicBrainz (ou MusicBrainz injoignable) : rip quand même, étiquettes à corriger ensuite
            suivi.Message?.Invoke("Album inconnu de MusicBrainz : rip sans les titres…");
            (code, sortie) = await Lancer(exe, base_.Concat(new[] { "-N", "-a", $"album=CD du {DateTime.Now:yyyy-MM-dd HH'h'mm}:album_artist=Inconnu" }),
                                          travail, suivi, demarre);
        }

        // dépôt sur le NAS
        var albums = Directory.GetDirectories(travail).SelectMany(Directory.GetDirectories)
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
            var artiste = Path.GetFileName(Path.GetDirectoryName(album));
            var nom = Path.GetFileName(album);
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
