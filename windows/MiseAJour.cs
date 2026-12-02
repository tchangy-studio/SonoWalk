using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;

namespace SonoWalkRip;

/// <summary>
/// Mise à jour automatique depuis le serveur de la maison : toutes les 3 h (et 30 s après le démarrage), l'appli lit
/// le manifeste { "version": "x.y.z", "sha256": "…" } posé à côté de l'exe sur le serveur. Si une version plus récente
/// existe : téléchargement, contrôle de l'empreinte, puis, dès que l'appli n'a plus rien en cours (rip, copie),
/// remplacement de l'exe et redémarrage. L'exe en cours peut être renommé sous Windows : il devient « …exe.ancien »,
/// effacé au démarrage suivant. La copie locale n'a pas la marque « téléchargé d'Internet » : pas de SmartScreen.
/// </summary>
public sealed class MiseAJour
{
    readonly HttpClient http = new() { Timeout = TimeSpan.FromMinutes(15) };
    readonly string nom;
    System.Threading.Timer minuteur;
    int occupe;

    public Func<string> Manifeste;          // adresse du manifeste (vide = pas de mise à jour)
    public Func<string> Telechargement;     // adresse de l'exe
    public Func<bool> Travail;              // vrai tant qu'un rip / une copie tourne
    public Func<string> ArgumentsRelance = () => "";
    public Action Quitter;                  // ferme l'appli proprement (fil de l'interface)
    public event Action<string> Info;

    public MiseAJour(string nomAppli) { nom = nomAppli; }

    public static Version Actuelle => Assembly.GetEntryAssembly()?.GetName().Version ?? new Version(0, 0);

    public void Demarrer() => minuteur = new System.Threading.Timer(async _ => await Verifier(), null, TimeSpan.FromSeconds(30), TimeSpan.FromHours(3));

    public async Task<string> Verifier()
    {
        if (Interlocked.Exchange(ref occupe, 1) == 1) return "Vérification déjà en cours.";
        try
        {
            var adresse = Manifeste?.Invoke();
            if (string.IsNullOrWhiteSpace(adresse)) return "Pas d'adresse de mise à jour.";
            using var doc = JsonDocument.Parse(await http.GetStringAsync(adresse));
            var v = Version.Parse(doc.RootElement.GetProperty("version").GetString());
            var empreinte = doc.RootElement.GetProperty("sha256").GetString();
            if (v <= Actuelle) return $"À jour ({Actuelle.ToString(3)}).";
            var dossier = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), nom, "maj");
            Directory.CreateDirectory(dossier);
            var neuf = Path.Combine(dossier, $"{nom}-{v.ToString(3)}.exe");
            if (!File.Exists(neuf) || Sha256(neuf) != empreinte)
            {
                var tmp = neuf + ".tmp";
                await using (var s = await http.GetStreamAsync(Telechargement()))
                await using (var f = File.Create(tmp))
                    await s.CopyToAsync(f);
                if (Sha256(tmp) != empreinte) { File.Delete(tmp); return "Téléchargement abîmé, nouvel essai plus tard."; }
                File.Move(tmp, neuf, true);
            }
            while (Travail != null && Travail()) await Task.Delay(TimeSpan.FromSeconds(30));
            Appliquer(neuf, v);
            return $"Mise à jour {v.ToString(3)} installée.";
        }
        catch (Exception e) { return "Mise à jour impossible : " + e.Message; }
        finally { Interlocked.Exchange(ref occupe, 0); }
    }

    static string Sha256(string fichier)
    {
        using var f = File.OpenRead(fichier);
        return Convert.ToHexString(SHA256.HashData(f)).ToLowerInvariant();
    }

    void Appliquer(string neuf, Version v)
    {
        var exe = Environment.ProcessPath;
        var ancien = exe + ".ancien";
        try { File.Delete(ancien); } catch { }
        File.Move(exe, ancien);
        try { File.Copy(neuf, exe); }
        catch { File.Move(ancien, exe); throw; }
        Process.Start(new ProcessStartInfo(exe, $"--attendre {Environment.ProcessId} {ArgumentsRelance()}".Trim()) { UseShellExecute = false });
        Info?.Invoke($"Mise à jour {v.ToString(3)} installée : redémarrage.");
        Quitter?.Invoke();
    }

    /// <summary>À appeler au tout début de Main : attend la fin de l'ancienne instance et range ses restes.</summary>
    public static void ApresRelance(string[] args)
    {
        var i = Array.IndexOf(args, "--attendre");
        if (i >= 0 && i + 1 < args.Length && int.TryParse(args[i + 1], out var pid))
            try { Process.GetProcessById(pid).WaitForExit(20000); } catch { }
        try { var ancien = Environment.ProcessPath + ".ancien"; if (File.Exists(ancien)) File.Delete(ancien); } catch { }
    }
}
