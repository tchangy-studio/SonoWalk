using System.Runtime.InteropServices;
using System.Text;

namespace SonoWalkRip;

/// <summary>
/// Reconnaît un CD de musique, y compris un CD « enrichi » (CD-Extra : pistes audio + une partie données que
/// Windows affiche à la place des TrackNN.cda). On interroge la table des pistes par MCI (sans droits administrateur).
/// Résultat gardé par disque (nom + taille) pour ne pas réinterroger le lecteur à chaque tour.
/// </summary>
public static class CdAudio
{
    [DllImport("winmm.dll", CharSet = CharSet.Unicode)]
    static extern int mciSendString(string commande, StringBuilder retour, int taille, IntPtr fenetre);

    static readonly Dictionary<string, bool> cache = new();

    public static bool EstMusique(DriveInfo d)
    {
        try
        {
            if (!d.IsReady) return false;
            if (Directory.EnumerateFiles(d.RootDirectory.FullName, "*.cda").Any()) return true;
            if (!string.Equals(d.DriveFormat, "CDFS", StringComparison.OrdinalIgnoreCase)) return false;   // DVD/Blu-ray : UDF
            var cle = $"{d.Name}|{d.VolumeLabel}|{d.TotalSize}";
            lock (cache)
                if (cache.TryGetValue(cle, out var connu)) return connu;
            var oui = PistesAudio(d.Name.Substring(0, 2));
            lock (cache) cache[cle] = oui;
            return oui;
        }
        catch { return false; }
    }

    static bool PistesAudio(string lettre)
    {
        var alias = "cdtoc" + lettre[0];
        var r = new StringBuilder(128);
        if (mciSendString($"open {lettre} type cdaudio alias {alias} shareable", null, 0, IntPtr.Zero) != 0) return false;
        try
        {
            if (mciSendString($"status {alias} number of tracks", r, r.Capacity, IntPtr.Zero) != 0) return false;
            if (!int.TryParse(r.ToString().Trim(), out var n)) return false;
            for (int i = 1; i <= n; i++)
            {
                r.Clear();
                if (mciSendString($"status {alias} type track {i}", r, r.Capacity, IntPtr.Zero) == 0 &&
                    r.ToString().Trim().Equals("audio", StringComparison.OrdinalIgnoreCase))
                    return true;
            }
            return false;
        }
        finally { mciSendString($"close {alias}", null, 0, IntPtr.Zero); }
    }
}
