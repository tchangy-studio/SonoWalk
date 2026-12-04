using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace SonoWalkRip;

/// <summary>
/// 0.2.0 : la fenêtre de SonoWalk Rip, une page aux couleurs de SonoWalk (interface.html, intégrée à l'exe) affichée
/// par WebView2. Dialogue par messages JSON : la page envoie {action: …}, l'appli renvoie tout son état.
/// Fermer la fenêtre la cache seulement (l'appli reste près de l'horloge).
/// </summary>
public class Fenetre : Form
{
    readonly WebView2 web = new() { Dock = DockStyle.Fill, DefaultBackgroundColor = Color.FromArgb(17, 17, 20) };
    public event Action<JsonElement> Message;
    public event Action Pret;
    bool pret, fermer, demarre;
    string attente;

    public Fenetre()
    {
        Text = "SonoWalk Rip"; Icon = Programme.Icone();
        Width = 1000; Height = 740; MinimumSize = new Size(780, 560);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(17, 17, 20);
        Controls.Add(web);
        Shown += async (_, _) => { if (!demarre) { demarre = true; await Demarrer(); } };
        FormClosing += (_, e) => { if (!fermer && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; Hide(); } };
    }

    public void Fermer() { fermer = true; try { Close(); } catch { } }

    async Task Demarrer()
    {
        try
        {
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Rip.Local, "WebView2"));
            await web.EnsureCoreWebView2Async(env);
            var dossier = Path.Combine(Rip.Local, "interface");
            Directory.CreateDirectory(dossier);
            foreach (var nom in new[] { "interface.html", "orbe.svg" })
            {
                using var s = typeof(Fenetre).Assembly.GetManifestResourceStream(nom);
                if (s == null) continue;
                using var f = File.Create(Path.Combine(dossier, nom));
                s.CopyTo(f);
            }
            var c = web.CoreWebView2;
            c.SetVirtualHostNameToFolderMapping("rip.sonowalk", dossier, CoreWebView2HostResourceAccessKind.Allow);
            c.Settings.AreDevToolsEnabled = false;
            c.Settings.AreDefaultContextMenusEnabled = false;
            c.Settings.IsZoomControlEnabled = false;
            c.Settings.IsStatusBarEnabled = false;
            c.WebMessageReceived += (_, e) =>
            {
                try { using var d = JsonDocument.Parse(e.WebMessageAsJson); Message?.Invoke(d.RootElement.Clone()); } catch { }
            };
            c.NavigationCompleted += (_, _) => { pret = true; Pret?.Invoke(); };
            c.NewWindowRequested += (_, e) => { e.Handled = true; };
            c.Navigate("https://rip.sonowalk/interface.html");
        }
        catch (Exception e)
        {
            Rip.Noter("fenêtre impossible (WebView2) : " + e.Message);
            Controls.Clear();
            Controls.Add(new Label
            {
                Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter, ForeColor = Color.White,
                Text = "La fenêtre de SonoWalk Rip a besoin de « Microsoft Edge WebView2 » (installé avec Edge).\n" +
                       "Le rip des CD fonctionne quand même : l'icône près de l'horloge reste active.\n\n" + e.Message
            });
        }
    }

    /// <summary>Envoie un message JSON à la page (garde le dernier tant que la page n'est pas prête).</summary>
    public void Envoyer(string json)
    {
        attente = json;
        if (!pret || web.CoreWebView2 == null) return;
        try { web.CoreWebView2.PostWebMessageAsJson(json); } catch { }
    }
}
