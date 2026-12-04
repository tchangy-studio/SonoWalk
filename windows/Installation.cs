using System.Diagnostics;
using Microsoft.Win32;

namespace SonoWalkRip;

/// <summary>
/// 0.2.0 : installation propre, sans droits administrateur : l'exe se copie dans %LOCALAPPDATA%\Programs\SonoWalk Rip,
/// se relance depuis là, crée son raccourci dans le menu Démarrer et s'inscrit dans « Applications installées »
/// (désinstallation : l'appli, le raccourci et le démarrage avec Windows ; les réglages et l'historique restent).
/// Les copies téléchargées (Téléchargements, « SonoWalk-Rip (3).exe »…) peuvent ensuite être supprimées.
/// </summary>
static class Installation
{
    const string Cle = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\SonoWalkRip";
    public static string Dossier => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "SonoWalk Rip");
    public static string Exe => Path.Combine(Dossier, "SonoWalk-Rip.exe");
    static string Raccourci => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "SonoWalk Rip.lnk");

    public static bool EstInstallee =>
        string.Equals(Path.GetFullPath(Environment.ProcessPath ?? ""), Path.GetFullPath(Exe), StringComparison.OrdinalIgnoreCase);

    /// <summary>Adresse de téléchargement retenue par Windows sur l'exe (marque « venu d'Internet »), avant la copie.</summary>
    public static string Origine
    {
        get
        {
            try
            {
                foreach (var l in File.ReadAllLines(Environment.ProcessPath + ":Zone.Identifier"))
                    if (l.StartsWith("HostUrl=") && l.Contains("/telecharger/")) return l[8..].Trim();
            }
            catch { }
            return null;
        }
    }

    /// <summary>Vrai si l'appli vient de se copier et de se relancer depuis son dossier d'installation (il faut alors quitter).</summary>
    public static bool Installer(string[] args)
    {
        if (EstInstallee) { Inscrire(); return false; }
        if (args.Contains("--sans-installer")) return false;
        try
        {
            var c = Config.Charger();
            if (string.IsNullOrWhiteSpace(c.AdresseMaj) && Origine is string o) { c.AdresseMaj = o; c.Enregistrer(); }
            Directory.CreateDirectory(Dossier);
            File.Copy(Environment.ProcessPath, Exe, true);
            try { File.Delete(Exe + ":Zone.Identifier"); } catch { }   // pas de SmartScreen pour la copie installée
            Process.Start(new ProcessStartInfo(Exe, $"--attendre {Environment.ProcessId}") { UseShellExecute = false });
            return true;
        }
        catch (Exception e)
        {
            Rip.Noter("installation impossible (l'appli tourne depuis son dossier actuel) : " + e.Message);
            return false;
        }
    }

    /// <summary>Raccourci du menu Démarrer et entrée « Applications installées » (refaits à chaque démarrage).</summary>
    static void Inscrire()
    {
        try
        {
            var t = Type.GetTypeFromProgID("WScript.Shell");
            if (t != null)
            {
                dynamic sh = Activator.CreateInstance(t);
                dynamic l = sh.CreateShortcut(Raccourci);
                l.TargetPath = Exe; l.WorkingDirectory = Dossier; l.IconLocation = Exe + ",0";
                l.Description = "Rip des CD audio pour SonoWalk";
                l.Save();
            }
        }
        catch (Exception e) { Rip.Noter("raccourci impossible : " + e.Message); }
        try
        {
            using var k = Registry.CurrentUser.CreateSubKey(Cle);
            k.SetValue("DisplayName", "SonoWalk Rip");
            k.SetValue("DisplayVersion", MiseAJour.Actuelle.ToString(3));
            k.SetValue("Publisher", "Tchangy Studio");
            k.SetValue("DisplayIcon", Exe + ",0");
            k.SetValue("InstallLocation", Dossier);
            k.SetValue("UninstallString", $"\"{Exe}\" --desinstaller");
            k.SetValue("NoModify", 1, RegistryValueKind.DWord);
            k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            try { k.SetValue("EstimatedSize", (int)(new FileInfo(Exe).Length / 1024), RegistryValueKind.DWord); } catch { }
        }
        catch (Exception e) { Rip.Noter("inscription impossible : " + e.Message); }
    }

    public static void Desinstaller()
    {
        if (MessageBox.Show("Désinstaller SonoWalk Rip ?\n\nLes réglages et l'historique des rips sont gardés ; les albums déjà rippés ne bougent pas.",
                            "SonoWalk Rip", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
        foreach (var p in Process.GetProcessesByName("SonoWalk-Rip"))
            if (p.Id != Environment.ProcessId) try { p.Kill(); p.WaitForExit(5000); } catch { }
        try { using var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true); k?.DeleteValue("SonoWalk Rip", false); } catch { }
        try { File.Delete(Raccourci); } catch { }
        try { Registry.CurrentUser.DeleteSubKeyTree(Cle, false); } catch { }
        // le dossier de l'appli est effacé juste après sa fermeture
        Process.Start(new ProcessStartInfo("cmd.exe", $"/c timeout /t 3 /nobreak >nul & rmdir /s /q \"{Dossier}\"")
                      { CreateNoWindow = true, UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden });
        MessageBox.Show("SonoWalk Rip est désinstallé.", "SonoWalk Rip");
    }
}
