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
/// 18/12 (audit) : chaque version est signée par Tchangy Studio (ECDSA P-256, clé gardée hors du dépôt) ; l'appli refuse
/// un exe dont la signature ne correspond pas à la clé publique ci-dessous, même servi en http ou par un serveur piégé.
/// </summary>
public sealed class MiseAJour
{
    const string ClePublique = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEuqqjVH9KYw/UlaeCLUnDj+qjvunWmiHHaiDWHInnnWgWASWf1yqWn/5GW7sbIEZaBKbNNHqAhvhTMUE2gUv8LQ==";

    static bool SigneParTchangyStudio(string fichier, string signature)
    {
        if (string.IsNullOrWhiteSpace(signature)) return false;
        try
        {
            using var ec = ECDsa.Create();
            ec.ImportSubjectPublicKeyInfo(Convert.FromBase64String(ClePublique), out _);
            return ec.VerifyData(File.ReadAllBytes(fichier), Convert.FromBase64String(signature), HashAlgorithmName.SHA256,
                DSASignatureFormat.Rfc3279DerSequence);
        }
        catch { return false; }
    }

    readonly HttpClient http;
    readonly string nom;
    System.Threading.Timer minuteur;
    int occupe;

    public Func<string> Manifeste;          // adresse du manifeste (vide = pas de mise à jour)
    public Func<string> Telechargement;     // adresse de l'exe
    public Func<bool> Travail;              // vrai tant qu'un rip / une copie tourne
    public Func<string> ArgumentsRelance = () => "";
    public Action Quitter;                  // ferme l'appli proprement (fil de l'interface)
    public event Action<string> Info;

    public MiseAJour(string nomAppli)
    {
        nom = nomAppli;
        http = new HttpClient(new HttpClientHandler { ServerCertificateCustomValidationCallback = CertificatMaison })
               { Timeout = TimeSpan.FromMinutes(15) };
    }

    /// <summary>
    /// Certificat « maison » : les serveurs *.home ont un certificat signé par l'autorité locale de Caddy, inconnue de Windows.
    /// Confiance au premier contact, limitée au réseau local : la racine vue la première fois est retenue
    /// (%APPDATA%\<appli>\autorites.txt), puis seule elle est acceptée. Nom faux ou certificat expiré : refusés.
    /// </summary>
    bool CertificatMaison(HttpRequestMessage req, System.Security.Cryptography.X509Certificates.X509Certificate2 cert,
                          System.Security.Cryptography.X509Certificates.X509Chain chaine, System.Net.Security.SslPolicyErrors erreurs)
    {
        if (erreurs == System.Net.Security.SslPolicyErrors.None) return true;
        if (erreurs != System.Net.Security.SslPolicyErrors.RemoteCertificateChainErrors || cert == null || chaine == null) return false;
        if (!ServeurLocal(req?.RequestUri?.Host)) return false;
        var racine = chaine.ChainElements[^1].Certificate;
        using var c = new System.Security.Cryptography.X509Certificates.X509Chain();
        c.ChainPolicy.TrustMode = System.Security.Cryptography.X509Certificates.X509ChainTrustMode.CustomRootTrust;
        c.ChainPolicy.CustomTrustStore.Add(racine);
        c.ChainPolicy.RevocationMode = System.Security.Cryptography.X509Certificates.X509RevocationMode.NoCheck;
        foreach (var e in chaine.ChainElements) c.ChainPolicy.ExtraStore.Add(e.Certificate);
        if (!c.Build(cert)) return false;                       // expiré, mal signé… : refusé
        var fichier = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), nom, "autorites.txt");
        var connues = File.Exists(fichier) ? File.ReadAllLines(fichier).Where(l => l.Trim().Length > 0).ToList() : new List<string>();
        if (connues.Contains(racine.Thumbprint)) return true;
        if (connues.Count > 0) return false;                     // une autre autorité que celle de la maison : refusée
        try { Directory.CreateDirectory(Path.GetDirectoryName(fichier)); File.WriteAllText(fichier, racine.Thumbprint + Environment.NewLine); } catch { }
        return true;
    }

    static bool ServeurLocal(string hote)
    {
        if (string.IsNullOrEmpty(hote)) return false;
        var h = hote.ToLowerInvariant();
        if (h.EndsWith(".home") || h.EndsWith(".lan") || h.EndsWith(".local") || h.EndsWith(".internal")) return true;
        try
        {
            var ips = System.Net.IPAddress.TryParse(h, out var ip) ? new[] { ip } : System.Net.Dns.GetHostAddresses(h);
            return ips.Length > 0 && ips.All(a =>
            {
                var b = a.MapToIPv4().GetAddressBytes();
                return b[0] == 10 || b[0] == 127 || (b[0] == 192 && b[1] == 168) || (b[0] == 172 && b[1] >= 16 && b[1] <= 31);
            });
        }
        catch { return false; }
    }


    /// <summary>Petite lecture sur le serveur de la maison (même confiance au certificat que les mises à jour).</summary>
    public async Task<string> Lire(string url)
    {
        using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(20));
        return await http.GetStringAsync(url, cts.Token);
    }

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
            var signature = doc.RootElement.TryGetProperty("signature", out var sg) ? sg.GetString() : "";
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
            if (!SigneParTchangyStudio(neuf, signature))
            {
                File.Delete(neuf);
                return "Mise à jour refusée : elle n'est pas signée par Tchangy Studio.";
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
