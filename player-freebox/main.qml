// SonoWalk sur le Freebox Player — récepteur, à l'image du lecteur SonoWalk (27/11/2026).
// L'appli ne choisit pas la musique : elle joue ce que SonoWalk lui envoie (bouton « Diffuser » du téléphone) et sort
// le son sur les enceintes du Player. Elle reprend la fenêtre du lecteur (barre de titre, écran LCD, spectre, boutons,
// file d'attente) et le skin du profil qui diffuse : Rétro 99, Chrome liquide ou Platine 2005.
// Ordres : attente longue sur /api/recepteur/attente ; comptes rendus : /api/recepteur/etat.
// Télécommande, côté lecteur : OK = pause / reprise, gauche / droite = titre précédent / suivant, haut / bas = volume.
// Panneau de droite (28/11/2026) : File, Biblio, Radios, Chercher, Profil. « Retour » passe du lecteur au panneau et
// remonte dans les listes ; gauche / droite changent d'onglet, ou font défiler une liste de 10 en 10 ; OK choisit.
// Au lancement sans diffusion : écran « qui écoute ? » (code des adultes aux chiffres, dessins des enfants = 1 à 9).
import QtQuick 2.5
import QtMultimedia 5.0
import fbx.application 1.0

Application {
    id: appli

    // Adresse du serveur SonoWalk (03/12, pour la publication) : saisie à la télécommande au premier lancement et gardée
    // par le Player (réglages de l'appli). Cas particulier : quand l'appli est servie par un relais SonoWalk (serveur sur
    // un réseau que le bac à sable du Player ne joint pas, voir docs/freebox-player.md), on passe par ce relais.
    // Identifiant de l'appareil (03/12, pour le Free Store) : tiré au hasard au premier lancement et gardé, pour que deux
    // Players (deux maisons, ou deux pièces) ne se marchent pas dessus. Il commence par « freebox- » : le serveur s'en sert
    // pour réveiller le Player par Home Assistant. Le relais de la maison garde son nom fixe « freebox-salon ».
    Settings { id: reglages; property string serveur: ""; property string ident: "" }
    property string serveur: ""
    property bool parRelais: /^http:\/\/[^\/]+:8765\//.test(String(Qt.resolvedUrl("main.qml")))
    property string ident: "freebox-salon"          // remplacé au démarrage, voir identAppareil()
    property string nomAppareil: parRelais ? "Freebox Player (salon)" : "Freebox Player (" + ident.slice(-4).toUpperCase() + ")"
    function identAppareil() {
        if (!/^freebox-[0-9a-f]{8}$/.test(reglages.ident)) {
            var h = "";
            for (var i = 0; i < 8; i++) h += Math.floor(Math.random() * 16).toString(16);
            reglages.ident = "freebox-" + h;
        }
        return reglages.ident;
    }

    property real u: height / 720          // tout est dessiné pour 720 lignes, puis mis à l'échelle
    property int n: 0                      // numéro du titre en cours, donné par le serveur
    property string titre: ""
    property string artiste: ""
    property string album: ""
    property string pochette: ""
    property var file: []                  // extrait de la file d'attente : [{t: titre, a: artiste, r: rang}]
    property int rang: 0
    property int total: 0
    property string partition: ""         // vrai spectre du titre, analysé par le serveur : chiffres 0-9, 24 par image
    property int imagesParSeconde: 10
    property string cleSpectre: ""
    property real posVue: 0                // dernière position annoncée par le lecteur (ms)…
    property real posVueA: 0               // … et l'heure à laquelle on l'a vue
    onPosChanged: { posVue = pos; posVueA = Date.now(); }
    property real vol: 0.7                 // volume de l'appli : l'affichage suit cette valeur, pas celle que le lecteur veut bien annoncer
    property bool volVu: false             // 05/12 : barre VOL montrée 3 s à chaque changement, puis effacée
    onVolChanged: { volVu = true; minuterieVol.restart(); }
    Timer { id: minuterieVol; interval: 3000; onTriggered: appli.volVu = false }
    property real debut: 0                 // secondes déjà passées quand le flux a commencé (flux égalisé repris en cours de titre)
    property real dureeConnue: 0           // durée du titre donnée par le serveur (un flux égalisé n'annonce pas la sienne)
    property string eqNom: ""              // préréglage d'égaliseur appliqué par le serveur, vide si aucun
    // Le Player ne remet pas toujours son compteur à zéro quand on lui donne un nouveau flux (vu le 28/11 : 181 s de reprise
    // + 183 s de l'ancien flux = 364 s affichées pour un titre de 4 min 45). On ne compte que ce qui a passé depuis.
    property real posZero: 0
    property real vitesse: 1               // 20/12 : slowed (0,85) / nightcore (1,25), faits par le serveur : 1 s de flux = vitesse s de titre
    property real pos: debut * 1000 + Math.max(0, lecteur.position - posZero) * vitesse
    property real dur: dureeConnue > 0 ? dureeConnue * 1000 : lecteur.duration
    property bool relie: false
    property bool fini: false
    property string erreur: ""
    property var enAttente: null
    property bool enLecture: lecteur.playbackState === MediaPlayer.PlayingState
    property bool charge: titre !== ""
    property var niveaux: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]

    // ---- skins : mêmes teintes que les skins du lecteur web (skins/*/skin.css)
    property var skins: ({
        "retro-99": { nom: "Rétro 99", page1: "#1B1C22", page2: "#0B0B0E",
            fond1: "#2A2B33", fond2: "#2A2B33", clair: "#5C5E6B", sombre: "#121318", rayon: 6, titre: "#F2C14E",
            lcd1: "#050806", lcd2: "#050806", lcdTexte: "#3BFF6B", lcdRayon: 0,
            bas: "#3BFF6B", milieu: "#F2C14E", haut: "#FF5C3A",
            bFond: "#C9C6D6", bTexte: "#17161A", bRond: false, bBord: "#E8E6EF", bPrincipal: "#C9C6D6",
            fileFond: "#050806", fileTexte: "#3BFF6B", actif: "#1F3FA8", actifTexte: "#FFFFFF" },
        "chrome-liquide": { nom: "Chrome liquide", page1: "#0C1626", page2: "#03060C",
            fond1: "#EEF2F7", fond2: "#6A7484", clair: "#FDFEFF", sombre: "#3E4654", rayon: 30, titre: "#1E2530",
            lcd1: "#163A63", lcd2: "#050C18", lcdTexte: "#7FD6FF", lcdRayon: 26,
            bas: "#1C6FD1", milieu: "#7FD6FF", haut: "#FFFFFF",
            bFond: "#C3CBD6", bTexte: "#1E2530", bRond: true, bBord: "#3E4654", bPrincipal: "#3FA6F0",
            fileFond: "#0A1A2F", fileTexte: "#9FD9FF", actif: "#2C86DE", actifTexte: "#FFFFFF" },
        "platine": { nom: "Platine 2005", page1: "#9AA1AC", page2: "#5E6570",
            fond1: "#F4F5F7", fond2: "#C8CCD3", clair: "#FFFFFF", sombre: "#8A9099", rayon: 14, titre: "#3A4250",
            lcd1: "#E3E8D6", lcd2: "#D3DAC2", lcdTexte: "#26303A", lcdRayon: 8,
            bas: "#3A4F66", milieu: "#3A4F66", haut: "#1E6FD9",
            bFond: "#E3E6EB", bTexte: "#2B3440", bRond: true, bBord: "#8A9099", bPrincipal: "#E3E6EB",
            fileFond: "#FFFFFF", fileTexte: "#26303A", actif: "#4F8FE0", actifTexte: "#FFFFFF" },
        "poche-lcd": { nom: "LCD de poche", page1: "#4A4954", page2: "#2E2D33", fond1: "#D9D6CF", fond2: "#C4C0B7", clair: "#F2F0EA", sombre: "#8F8B82", rayon: 12, titre: "#2E3A8C", lcd1: "#9BBC0F", lcd2: "#8BAC0F", lcdTexte: "#0F380F", lcdRayon: 4, bas: "#306230", milieu: "#306230", haut: "#0F380F", bFond: "#A8305A", bTexte: "#F3E9EE", bRond: true, bBord: "#5E1430", bPrincipal: "#A8305A", fileFond: "#9BBC0F", fileTexte: "#0F380F", actif: "#306230", actifTexte: "#9BBC0F" },
        "autoradio": { nom: "Autoradio 2002", page1: "#1B1C1F", page2: "#050506", fond1: "#3E4146", fond2: "#1B1C1F", clair: "#6E7278", sombre: "#0A0A0B", rayon: 4, titre: "#E6E8EB", lcd1: "#030603", lcd2: "#020402", lcdTexte: "#39FF4A", lcdRayon: 3, bas: "#39FF4A", milieu: "#39FF4A", haut: "#FF2E2E", bFond: "#44474C", bTexte: "#D8DADD", bRond: false, bBord: "#0A0A0B", bPrincipal: "#44474C", fileFond: "#020402", fileTexte: "#39FF4A", actif: "#145A1B", actifTexte: "#B8FFBE" },
        "minidisc": { nom: "MiniDisc bleu", page1: "#1E4F88", page2: "#0B2341", fond1: "#3F7FC0", fond2: "#1E4F88", clair: "#7FB2E6", sombre: "#133A66", rayon: 16, titre: "#E8F1FB", lcd1: "#C9CDB8", lcd2: "#B5BAA3", lcdTexte: "#2D3324", lcdRayon: 10, bas: "#4A5340", milieu: "#4A5340", haut: "#1E4F88", bFond: "#D6D9DD", bTexte: "#2A3340", bRond: true, bBord: "#6F7781", bPrincipal: "#D6D9DD", fileFond: "#C9CDB8", fileTexte: "#2D3324", actif: "#2A64A6", actifTexte: "#FFFFFF" },
        "champagne": { nom: "Hi-fi champagne", page1: "#5A4A28", page2: "#2A2112", fond1: "#F3E7C9", fond2: "#CDB987", clair: "#FFF8E6", sombre: "#9C8656", rayon: 6, titre: "#4A3A1C", lcd1: "#F7DFA0", lcd2: "#EBC873", lcdTexte: "#3B2A0A", lcdRayon: 4, bas: "#6B4E14", milieu: "#6B4E14", haut: "#C0392B", bFond: "#2E2E2E", bTexte: "#F3E7C9", bRond: true, bBord: "#CDB987", bPrincipal: "#2E2E2E", fileFond: "#F7EBD0", fileTexte: "#3B2A0A", actif: "#6B4E14", actifTexte: "#F7DFA0" },
        "k7": { nom: "K7", page1: "#2A2A2E", page2: "#0E0E10", fond1: "#3C3C42", fond2: "#26262A", clair: "#5A5A62", sombre: "#101012", rayon: 10, titre: "#F1E3C3", lcd1: "#F1E3C3", lcd2: "#E5D5B0", lcdTexte: "#2A1E10", lcdRayon: 8, bas: "#E8742A", milieu: "#D23B2A", haut: "#2A1E10", bFond: "#D9D6CF", bTexte: "#2B2B2E", bRond: false, bBord: "#6D7078", bPrincipal: "#FF8A3D", fileFond: "#F1E3C3", fileTexte: "#2A1E10", actif: "#D9561B", actifTexte: "#FFFFFF" }
    })
    // couleur d'accent de chaque skin en mode nuit (sur fond sombre)
    property var accentsNuit: ({ "retro-99": "#3BFF6B", "chrome-liquide": "#7FD6FF", "platine": "#8EC5FF", "poche-lcd": "#B6D53C",
                                 "autoradio": "#39FF4A", "minidisc": "#9CC8F5", "champagne": "#F2C77A", "k7": "#FF9A4D" })
    property string skinId: "retro-99"
    // Télé (03/12) : sombre par défaut, pour ne pas éblouir le salon le soir ; les skins clairs restent en option (onglet Profil)
    property bool nuit: true
    property var sk: nuit ? versNuit(skins[skinId] || skins["retro-99"], accentsNuit[skinId] || "#8EC5FF") : (skins[skinId] || skins["retro-99"])
    function clarte(c) {                       // luminosité 0 à 1 d'une couleur "#RRGGBB"
        var r = parseInt(c.substr(1, 2), 16), g = parseInt(c.substr(3, 2), 16), b = parseInt(c.substr(5, 2), 16);
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
    }
    // version sombre d'un skin : ce qui est clair (boîtier, écran, liste) passe en sombre, l'accent du skin reste
    function versNuit(s, acc) {
        var n = {}, k;
        for (k in s) n[k] = s[k];
        n.page1 = "#101014"; n.page2 = "#020203";
        if (clarte(s.fond1) > 0.42) {
            n.fond1 = "#2A2B31"; n.fond2 = "#17181C"; n.clair = "#44464E"; n.sombre = "#050506"; n.titre = "#E8E9EC";
            n.bFond = "#383A41"; n.bTexte = "#E8E9EC"; n.bBord = "#5A5D66"; n.bPrincipal = acc;
        }
        if (clarte(s.lcd1) > 0.42) {
            n.lcd1 = "#11161A"; n.lcd2 = "#080B0D"; n.lcdTexte = acc;
            n.bas = acc; n.milieu = acc; n.haut = "#FFFFFF";
        }
        if (clarte(s.fileFond) > 0.42) { n.fileFond = "#0E1114"; n.fileTexte = "#E8E9EC"; }
        if (clarte(n.actif) > 0.55 || clarte(n.actif) < 0.12) n.actif = acc;
        n.actifTexte = clarte(n.actif) > 0.55 ? "#0B0B0E" : "#FFFFFF";
        return n;
    }

    // polices des skins (libres, licence OFL), embarquées avec l'appli : dossier polices/
    FontLoader { id: pRetro; source: "polices/vt323.ttf" }
    FontLoader { id: pChrome; source: "polices/orbitron.ttf" }
    FontLoader { id: pMono; source: "polices/sharetech.ttf" }
    FontLoader { id: pExo; source: "polices/exo2.ttf" }
    property bool pixel: skinId === "retro-99" || skinId === "poche-lcd"
    property string pTitre: (skinId === "chrome-liquide" || skinId === "autoradio") ? pChrome.name
                          : ((skinId === "platine" || skinId === "minidisc" || skinId === "champagne" || skinId === "k7") ? pExo.name : pRetro.name)
    property string pLcd: pixel ? pRetro.name : pMono.name
    property real kp: pixel ? 1.25 : 1.0      // la police pixel (VT323) est petite à corps égal

    function deuxChiffres(v) { return (v < 10 ? "0" : "") + v; }
    function chiffres(ms) {              // "mmss" du temps écoulé
        var s = Math.max(0, Math.floor(ms / 1000));
        return deuxChiffres(Math.min(99, Math.floor(s / 60))) + deuxChiffres(s % 60);
    }
    function duree(ms) {
        if (!(ms > 0)) return "0:00";
        var s = Math.floor(ms / 1000);
        return Math.floor(s / 60) + ":" + deuxChiffres(s % 60);
    }

    // ---- navigation à la télécommande : profil, onglets, listes (28/11/2026). JavaScript à l'ancienne (ES5) :
    // le Qt du Player est ancien (pas de let, de fonctions fléchées ni de gabarits de texte).
    property string session: ""            // session du profil : paramètre « s » des adresses /api/recepteur/…
    property string profilNom: ""
    property string profilCouleur: ""
    property string zone: "lecteur"        // où agit la télécommande : lecteur, onglets, liste, clavier, profils, code
    property int onglet: 1                 // 0 file, 1 biblio, 2 radios, 3 chercher, 4 profil
    property var nomsOnglets: ["FILE", "BIBLIO", "RADIOS", "CHERCHER", "PROFIL"]
    property var piles: [[], [], [], [], []]   // pages ouvertes, par onglet : {titre, lignes, sel}
    property var page: null
    property int sel: 0
    property string message: ""
    property bool chargement: false
    property string saisie: ""
    property int toucheSel: 0
    // clavier régulier (03/12) : 6 colonnes identiques (lettres puis chiffres), et une dernière rangée de 3 grandes touches
    property int colsClavier: 6
    property var touches: ["A","B","C","D","E","F","G","H","I","J","K","L","M","N","O","P","Q","R","S","T","U","V","W","X",
                           "Y","Z","0","1","2","3","4","5","6","7","8","9","ESPACE","EFFACER","TOUT EFFACER"]
    // mise en veille de l'affichage (03/12) : sans touche pendant 45 s alors que la musique joue, vue plein écran épurée
    property bool veille: false
    property var resultats: []
    property var profils: []
    property int profilSel: 0
    property var profilChoisi: null
    property string codeSaisi: ""
    property int codeSel: 0
    property string codeErreur: ""
    property var dessins: [["cœur", "#ef4444"], ["étoile", "#facc15"], ["soleil", "#fb923c"], ["lune", "#eab308"], ["nuage", "#60a5fa"],
                           ["fleur", "#f472b6"], ["sapin", "#22c55e"], ["poisson", "#2dd4bf"], ["maison", "#f87171"]]
    property var lignesFile: {
        var l = [];
        for (var i = 0; i < file.length; i++)
            l.push({ texte: file[i].t, sous: file[i].a, type: "fileTitre", rang: file[i].r, numero: file[i].r + "." });
        return l;
    }
    property var lignesVues: onglet === 0 ? lignesFile : (onglet === 3 ? resultats : (page ? page.lignes : []))
    property bool panneau: zone === "onglets" || zone === "liste" || zone === "clavier" || zone === "choix"

    function adr(u) { return (u || "").replace(/^http:\/\/[^\/]+/, serveur); }

    function requete(methode, chemin, corps, rappel) {
        var x = new XMLHttpRequest();
        x.onreadystatechange = function () {
            if (x.readyState !== 4) return;
            var d = {};
            try { d = JSON.parse(x.responseText || "{}"); } catch (e) { d = {}; }
            rappel(x.status, d);
        };
        x.open(methode, serveur + chemin);
        if (corps) { x.setRequestHeader("Content-Type", "application/json"); x.send(JSON.stringify(corps)); }
        else x.send();
    }
    function enS(chemin) { return chemin + (chemin.indexOf("?") < 0 ? "?" : "&") + "s=" + encodeURIComponent(session); }

    function montrer(p) { page = p; sel = p ? (p.sel || 0) : 0; }
    function ouvrirPage(p) {
        var pile = piles[onglet];
        if (page && pile.length) pile[pile.length - 1].sel = sel;
        pile.push(p);
        montrer(p);
        zone = "liste";
    }
    // une page dont les lignes arrivent du serveur
    function chargerPage(titre, chemin, transformer) {
        var p = { titre: titre, lignes: [], sel: 0 };
        ouvrirPage(p);
        chargement = true; message = "";
        requete("GET", enS(chemin), null, function (statut, d) {
            chargement = false;
            if (statut === 401) { message = "Session terminée : choisis ton profil."; ouvrirProfils(); return; }
            if (statut !== 200) { message = d.detail || ("Le serveur ne répond pas (" + statut + ")."); return; }
            p.lignes = transformer(d);
            if (page === p) montrer(p);
            if (!p.lignes.length) message = "Rien ici.";
        });
    }
    function retourPanneau() {
        var pile = piles[onglet];
        if (onglet !== 0 && onglet !== 3 && pile.length > 1) { pile.pop(); montrer(pile[pile.length - 1]); message = ""; }
        else zone = "onglets";
    }
    function changerOnglet(i) {
        onglet = (i + nomsOnglets.length) % nomsOnglets.length;
        message = "";
        var pile = piles[onglet];
        if (onglet === 1 && !pile.length) pile.push(racineBiblio());
        if (onglet === 2 && !pile.length && session !== "") { zone = "onglets"; chargerRadios(); zone = "onglets"; return; }
        if (onglet === 0) { sel = Math.max(0, rang - 1 - (file.length ? file[0].r - 1 : 0)); return; }
        if (onglet === 3) { sel = 0; return; }
        if (onglet === 4) { piles[4] = [pageProfil()]; pile = piles[4]; }
        montrer(pile.length ? pile[pile.length - 1] : null);
    }
    // onglet Profil : changer de profil, et le thème de la télé (sombre par défaut)
    function pageProfil() {
        return { titre: "Profil", sel: 0, lignes: [
            { texte: "Changer de profil", sous: profilNom !== "" ? "Profil actuel : " + profilNom : "Qui écoute ?", type: "profils" },
            { texte: "Thème de la télé : " + (nuit ? "sombre" : "skin d'origine"), sous: nuit ? "OK pour reprendre les couleurs claires du skin" : "OK pour repasser en sombre", type: "theme" },
            { texte: "Adresse du serveur SonoWalk", sous: parRelais ? "Par le relais de la Freebox" : serveur.replace(/^http:\/\//, ""), type: "adresse" }] };
    }
    function entrer() {
        if (onglet === 4) { piles[4] = [pageProfil()]; montrer(piles[4][0]); zone = "liste"; return; }
        if (session === "" && onglet !== 0) { demanderQui(ouvrirProfils); return; }
        if (onglet === 3) { zone = "clavier"; return; }
        if (onglet === 2 && !piles[2].length) { chargerRadios(); return; }
        if (lignesVues.length) zone = "liste";
    }
    function racineBiblio() {
        return { titre: "Bibliothèque", sel: 0, lignes: [
            { texte: "Artistes", sous: "de A à Z", type: "menu", vers: "artistes" },
            { texte: "Albums", sous: "de A à Z", type: "menu", vers: "albums" },
            { texte: "Playlists", sous: "enregistrées", type: "menu", vers: "playlists" }] };
    }
    function chargerRadios() {
        chargerPage("Radios", "/api/recepteur/radios", function (d) {
            var l = [], i;
            for (i = 0; i < d.favoris.length; i++) l.push(ligneRadio(d.favoris[i], "Favorite"));
            for (i = 0; i < d.stations.length; i++) l.push(ligneRadio(d.stations[i], ""));
            return l;
        });
    }
    function ligneRadio(x, plus) {
        return { texte: x.nom, sous: plus ? (plus + (x.genre ? " · " + x.genre : "")) : (x.genre || ""), type: "radio", id: x.id,
                 image: x.logo === false ? "" : serveur + "/api/recepteur/radio-logo/" + x.id };
    }
    function ligneAlbum(a) {
        return { texte: a.nom, sous: [a.artiste, a.annee].filter(function (v) { return v; }).join(" · "), type: "album", id: a.id, image: adr(a.image) };
    }
    function ligneTitre(t, file, i) {
        return { texte: t.title, sous: (t.artist || "") + (t.album ? " · " + t.album : ""), type: "titre", file: file, index: i, image: adr(t.image || "") };
    }
    function activer(l) {
        if (!l) return;
        message = "";
        if (l.type === "menu" && l.vers === "artistes") {
            chargerPage("Artistes", "/api/recepteur/biblio/artistes", function (d) {
                return d.artistes.map(function (a) { return { texte: a.nom, sous: a.n + (a.n > 1 ? " albums" : " album"), type: "artiste", id: a.id }; });
            });
        } else if (l.type === "menu" && l.vers === "albums") {
            chargerPage("Albums de A à Z", "/api/recepteur/biblio/albums?n=500&debut=0", function (d) {
                var lignes = d.albums.map(ligneAlbum);
                if (d.albums.length === 500) lignes.push({ texte: "Albums suivants…", type: "suite", debut: 500 });
                return lignes;
            });
        } else if (l.type === "menu" && l.vers === "playlists") {
            chargerPage("Playlists", "/api/recepteur/biblio/playlists", function (d) {
                return d.playlists.map(function (x) { return { texte: x.nom, sous: x.n + (x.n > 1 ? " titres" : " titre"), type: "playlist", id: x.id, image: adr(x.image) }; });
            });
        } else if (l.type === "playlist") {
            chargerPage(l.texte, "/api/recepteur/biblio/playlist?id=" + encodeURIComponent(l.id), function (d) {
                var lignes = [], t = d.titres || [], i;
                if (t.length) lignes.push({ texte: "Toute la playlist", sous: t.length + (t.length > 1 ? " titres" : " titre"), type: "ajout", titres: t, file: t, index: 0 });
                for (i = 0; i < t.length; i++)
                    lignes.push({ texte: t[i].title, sous: t[i].artist || "", type: "ajout", titres: [t[i]], file: t, index: i, image: adr(t[i].image || ""),
                                  duree: t[i].duration ? duree(t[i].duration * 1000) : "" });
                return lignes;
            });
        } else if (l.type === "suite") {
            chargerPage("Albums (suite)", "/api/recepteur/biblio/albums?n=500&debut=" + l.debut, function (d) {
                var lignes = d.albums.map(ligneAlbum);
                if (d.albums.length === 500) lignes.push({ texte: "Albums suivants…", type: "suite", debut: l.debut + 500 });
                return lignes;
            });
        } else if (l.type === "artiste") {
            chargerPage(l.texte, "/api/recepteur/biblio/artiste?id=" + encodeURIComponent(l.id), function (d) {
                var lignes = d.albums.map(ligneAlbum), titres = d.titres || [], i;
                if (titres.length) {
                    lignes.push({ texte: "Tous les titres", sous: titres.length + (titres.length > 1 ? " titres" : " titre"), type: "ajout", titres: titres });
                    for (i = 0; i < titres.length; i++)
                        lignes.push({ texte: titres[i].title, sous: titres[i].album || "", type: "ajout", titres: [titres[i]], file: titres, index: i, image: adr(titres[i].image || ""),
                                      duree: titres[i].duration ? duree(titres[i].duration * 1000) : "" });
                }
                return lignes;
            });
        } else if (l.type === "album") {
            chargerPage(l.texte, "/api/recepteur/biblio/album?id=" + encodeURIComponent(l.id), function (d) {
                var lignes = [{ texte: "Tout l'album", sous: d.titres.length + " titres", type: "ajout", titres: d.titres, image: adr(d.image) }];
                for (var i = 0; i < d.titres.length; i++) {
                    var t = d.titres[i];
                    lignes.push({ texte: (t.track ? t.track + ". " : "") + t.title, sous: t.artist || "", type: "ajout", titres: [t], file: d.titres, index: i,
                                  duree: t.duration ? duree(t.duration * 1000) : "" });
                }
                return lignes;
            });
        } else if (l.type === "titre") {
            message = "Lancement…";
            requete("POST", "/api/recepteur/jouer", { s: session, id: ident, file: l.file, index: l.index }, function (statut, d) {
                message = statut === 200 ? "Lecture lancée" : (d.detail || "Lancement impossible.");
            });
        } else if (l.type === "ajout") {
            choixLigne = l; choixSel = 0; zoneAvantChoix = zone; zone = "choix";
        } else if (l.type === "profils") {
            ouvrirProfils();
        } else if (l.type === "adresse") {
            if (!parRelais) ouvrirAdresse(); else message = "Adresse fixée par le relais de la Freebox.";
        } else if (l.type === "theme") {
            nuit = !nuit;
            var s = sel; piles[4] = [pageProfil()]; montrer(piles[4][0]); sel = s;
        } else activerSuite(l);
    }
    // ---- OK sur un titre ou un album : lire maintenant, lire ensuite, ou ajouter à la fin (demande de Tchangy Studio, 28/11)
    property var choixLigne: null
    property int choixSel: 0
    property string zoneAvantChoix: "liste"
    property var choixTextes: ["▶   Lire maintenant", "⤵   Lire ensuite", "+   Ajouter à la fin de la file", "Annuler"]
    function choisir(i) {
        var l = choixLigne;
        zone = zoneAvantChoix;
        if (!l || i === 3) return;
        message = "…";
        if (i === 0) {
            // lire maintenant : la file est remplacée (l'album ou la liste d'où vient le titre, à partir de lui)
            requete("POST", "/api/recepteur/jouer", { s: session, id: ident, file: l.file || l.titres, index: l.file ? l.index : 0 }, function (statut, d) {
                message = statut === 200 ? "Lecture : " + (l.titres.length > 1 ? l.titres.length + " titres" : "« " + l.titres[0].title + " »")
                                         : (d.detail || "Lancement impossible.");
            });
            return;
        }
        requete("POST", "/api/recepteur/ajouter", { s: session, id: ident, titres: l.titres, ensuite: i === 1, jouer: i === 0 }, function (statut, d) {
            if (statut !== 200) { message = d.detail || "Impossible pour l'instant."; return; }
            var quoi = l.titres.length > 1 ? l.titres.length + " titres" : "« " + l.titres[0].title + " »";
            message = !d.ajoute || i === 0 ? "Lecture : " + quoi : (i === 1 ? quoi + " après le titre en cours" : quoi + " ajouté" + (l.titres.length > 1 ? "s" : "") + " à la fin");
        });
    }
    function activerSuite(l) {
        if (l.type === "radio") {
            message = "Lancement de la radio…";
            requete("POST", "/api/recepteur/radio", { s: session, id: ident, station: l.id }, function (statut, d) {
                message = statut === 200 ? "Radio lancée" : (d.detail || "Cette radio ne répond pas.");
            });
        } else if (l.type === "fileTitre") {
            requete("POST", "/api/recepteur/commande", { s: session, action: "index", valeur: l.rang - 1 }, function (statut, d) {
                message = statut === 200 ? "" : (d.detail || "Impossible pour l'instant.");
            });
        }
    }

    // ---- recherche : clavier à l'écran (ou touches chiffrées), résultats sous le clavier
    function taper(t) {
        if (t === "EFFACER") saisie = saisie.slice(0, -1);
        else if (t === "TOUT EFFACER") saisie = "";
        else if (t === "ESPACE") { if (saisie !== "" && saisie.charAt(saisie.length - 1) !== " ") saisie += " "; }
        else saisie += t.toLowerCase();
        attenteRecherche.restart();
    }
    Timer { id: attenteRecherche; interval: 700; onTriggered: appli.chercher() }
    function chercher() {
        var q = saisie.trim();
        if (q.length < 2) { resultats = []; message = q.length ? "Encore une lettre…" : ""; return; }
        chargement = true;
        requete("GET", enS("/api/recepteur/recherche?q=" + encodeURIComponent(q)), null, function (statut, d) {
            chargement = false;
            if (q !== appli.saisie.trim()) return;            // on a tapé autre chose entre-temps
            if (statut !== 200) { message = d.detail || "Recherche impossible."; return; }
            var l = [], i;
            for (i = 0; i < d.artistes.length; i++) l.push({ texte: d.artistes[i].nom, sous: "Artiste", type: "artiste", id: d.artistes[i].id });
            for (i = 0; i < d.albums.length; i++) { var a = ligneAlbum(d.albums[i]); a.sous = "Album · " + a.sous; l.push(a); }
            for (i = 0; i < d.titres.length; i++) { var lt = ligneTitre(d.titres[i], [d.titres[i]], 0); lt.type = "ajout"; lt.titres = [d.titres[i]]; l.push(lt); }
            for (i = 0; i < d.radios.length; i++) l.push(ligneRadio(d.radios[i], "Radio"));
            resultats = l;
            message = l.length ? "" : "Rien trouvé.";
        });
    }

    // ---- adresse du serveur (premier lancement, ou onglet Profil)
    property string adresseSaisie: ""
    property int adresseSel: 0
    property string adresseErreur: ""
    property bool adresseEssai: false
    property string zoneAvantAdresse: "onglets"
    property var touchesAdresse: ["1", "2", "3", "EFFACER", "4", "5", "6", ".", "7", "8", "9", ":", "TOUT EFFACER", "0", "ANNULER", "VALIDER"]
    function ouvrirAdresse() {
        zoneAvantAdresse = zone === "adresse" ? "onglets" : zone;
        adresseSaisie = serveur.replace(/^http:\/\//, ""); adresseSel = 0; adresseErreur = ""; zone = "adresse";
    }
    function toucheAdresse(t) {
        adresseErreur = "";
        if (t === "EFFACER") adresseSaisie = adresseSaisie.slice(0, -1);
        else if (t === "TOUT EFFACER") adresseSaisie = "";
        else if (t === "ANNULER") { if (serveur !== "") zone = zoneAvantAdresse; }
        else if (t === "VALIDER") essayerAdresse();
        else if (adresseSaisie.length < 40) adresseSaisie += t;
    }
    // on essaie l'adresse avant de la garder : il faut qu'un SonoWalk y réponde
    function essayerAdresse() {
        var a = adresseSaisie.trim();
        if (a === "") { adresseErreur = "Tape l'adresse du serveur, par exemple 192.168.1.20:8090"; return; }
        if (a.indexOf(":") < 0) a += ":8090";              // port habituel de SonoWalk
        var url = "http://" + a.replace(/^http:\/\//, "").replace(/\/+$/, "");
        adresseEssai = true;
        var x = new XMLHttpRequest();
        var fini = false;
        delaiAdresse.rappel = function () { if (fini) return; fini = true; x.abort(); adresseEssai = false; adresseErreur = "Aucune réponse de " + a + ". Vérifie l'adresse et que le serveur est allumé."; };
        delaiAdresse.restart();
        x.onreadystatechange = function () {
            if (x.readyState !== 4 || fini) return;
            fini = true; delaiAdresse.stop(); adresseEssai = false;
            var d = null;
            try { d = JSON.parse(x.responseText || "null"); } catch (e) { d = null; }
            if (x.status === 200 && d && d.profils) {
                reglages.serveur = url;
                appli.changerServeur(url);
                appli.ouvrirProfils();
            } else adresseErreur = x.status ? "Ce n'est pas un serveur SonoWalk (réponse " + x.status + ")." : "Pas de réponse de " + a + ".";
        };
        x.open("GET", url + "/api/recepteur/profils");
        x.send();
    }
    Timer { id: delaiAdresse; interval: 6000; property var rappel: null; onTriggered: if (rappel) rappel() }
    function changerServeur(url) {
        var ancien = enAttente;
        enAttente = null;
        if (ancien) ancien.abort();
        serveur = url;
        session = ""; profilNom = ""; piles = [[], [], [], [], []]; resultats = [];
        console.log("[sonowalk] serveur : " + url);
        attendre();
    }

    // ---- « qui écoute ? »
    function ouvrirProfils() {
        zone = "profils"; codeErreur = "";
        requete("GET", "/api/recepteur/profils", null, function (statut, d) {
            if (statut === 200) { profils = d.profils; profilSel = Math.max(0, Math.min(profilSel, profils.length - 1)); codeErreur = ""; }
            else { codeErreur = "Le serveur ne répond pas, nouvel essai…"; reessaiProfils.restart(); }
        });
    }
    function choisirProfil(p) {
        profilChoisi = p; codeSaisi = ""; codeSel = 0; codeErreur = "";
        if (p.code === "aucun") seConnecter({ profil: p.id });
        else zone = "code";
    }
    function chiffreCode(c) {                   // c : 0 à 9
        var p = profilChoisi;
        if (!p) return;
        if (p.code === "images") {
            if (c < 1 || codeSaisi.length >= 3) return;
            codeSaisi += String(c);
            if (codeSaisi.length === 3) seConnecter({ profil: p.id, code_image: codeSaisi.split("").map(function (x) { return parseInt(x, 10) - 1; }) });
        } else {
            if (codeSaisi.length >= 4) return;
            codeSaisi += String(c);
            if (codeSaisi.length === 4) seConnecter({ profil: p.id, pin: codeSaisi });
        }
    }
    function seConnecter(corps) {
        codeErreur = "";
        requete("POST", "/api/recepteur/connexion", corps, function (statut, d) {
            if (statut === 200) {
                appli.prendreProfil(d.profil);
                if (d.skin && skins[d.skin]) skinId = d.skin;
                piles = [[], [], [], [], []]; resultats = []; saisie = "";
                changerOnglet(1); zone = "onglets";
            } else {
                codeSaisi = "";
                codeErreur = d.detail || "Code refusé.";
                if (zone !== "code") zone = "profils";
            }
        });
    }
    function demanderQui(sinon) {
        requete("GET", "/api/recepteur/qui?id=" + encodeURIComponent(ident), null, function (statut, d) {
            if (statut === 200 && d.profil && d.profil.s) appli.prendreProfil(d.profil);
            else if (sinon) sinon();
        });
    }
    function prendreProfil(p) {
        if (!p || !p.s) return;
        if (p.s !== session) { piles = [[], [], [], [], []]; resultats = []; if (onglet !== 0) changerOnglet(onglet); }
        session = p.s; profilNom = p.nom || ""; profilCouleur = p.couleur || "";
    }
    Timer { id: reessaiProfils; interval: 3000; onTriggered: if (appli.zone === "profils" && !appli.profils.length) appli.ouvrirProfils() }
    // lancée sans diffusion (ou relancée) : sans profil au bout de 4 s, on demande qui écoute
    Timer { id: attenteProfil; interval: 4000; onTriggered: if (appli.session === "") appli.demanderQui(function () { if (appli.zone === "lecteur" && !appli.charge) appli.ouvrirProfils(); }) }

    // ---- ordres du serveur
    function attendre() {
        if (serveur === "") return;
        var x = new XMLHttpRequest();
        enAttente = x;
        x.onreadystatechange = function () {
            if (x.readyState !== 4 || x !== appli.enAttente) return;
            if (x.status === 200) {
                appli.relie = true;
                try {
                    var c = JSON.parse(x.responseText).commandes || [];
                    for (var i = 0; i < c.length; i++) appli.executer(c[i]);
                } catch (e) { console.log("[sonowalk] réponse illisible : " + e); }
                appli.attendre();
            } else {
                appli.relie = false;
                relance.restart();
            }
        };
        x.open("GET", serveur + "/api/recepteur/attente?id=" + encodeURIComponent(ident) + "&nom=" + encodeURIComponent(nomAppareil));
        x.send();
        garde.restart();
    }

    function executer(c) {
        console.log("[sonowalk] ordre : " + c.action + (c.titre ? " « " + c.titre + " »" : ""));
        if (c.action === "lire") {
            n = c.n; titre = c.titre || "Sans titre"; artiste = c.artiste || ""; album = c.album || "";
            pochette = (c.pochette || "").replace(/^http:\/\/[^\/]+/, serveur);
            if (c.skin && skins[c.skin]) skinId = c.skin;
            if (c.profil) prendreProfil(c.profil); else if (session === "") demanderQui(null);
            if (zone === "profils" || zone === "code") zone = "lecteur";
            file = c.file || []; rang = c.rang || 0; total = c.total || 0;
            debut = c.debut || 0; dureeConnue = c.duree || 0; eqNom = c.eq || ""; vitesse = c.vitesse || 1;
            if ((c.spectre || "") !== cleSpectre) { partition = ""; cleSpectre = c.spectre || ""; essaisSpectre = 0; if (cleSpectre !== "") demanderSpectre(); }
            fini = false; erreur = "";
            lecteur.stop();
            posZero = lecteur.position;
            lecteur.source = c.url;
            lecteur.play();
        } else if (c.action === "pause") lecteur.pause();
        else if (c.action === "lecture") lecteur.play();
        else if (c.action === "stop") { lecteur.stop(); titre = ""; artiste = ""; album = ""; pochette = ""; file = []; rang = 0; total = 0; }
        else if (c.action === "volume") { vol = Math.max(0, Math.min(1, c.valeur)); }
        else if (c.action === "file") { file = c.file || []; rang = c.rang || 0; total = c.total || 0; }   // titre ajouté : le son continue
        else if (c.action === "eq") { eqNom = c.nom || ""; }
        else if (c.action === "skin") { if (c.skin && skins[c.skin]) skinId = c.skin; }   // skin changé sur le téléphone      // réglage changé à chaud par le serveur : seul l'affichage suit
        else if (c.action === "aller") lecteur.seek(Math.max(0, c.valeur - debut) * 1000);
        rendreCompte("");
    }

    // La partition du spectre arrive un instant après le début du titre (le serveur l'analyse) : on la redemande au besoin.
    property int essaisSpectre: 0
    function demanderSpectre() {
        var cle = cleSpectre, x = new XMLHttpRequest();
        x.onreadystatechange = function () {
            if (x.readyState !== 4 || cle !== appli.cleSpectre) return;
            if (x.status === 200) {
                try { var d = JSON.parse(x.responseText); appli.imagesParSeconde = d.ips || 10; appli.partition = d.niveaux || ""; }
                catch (e) { console.log("[sonowalk] spectre illisible : " + e); }
            } else if (x.status === 202 && appli.essaisSpectre < 20) { appli.essaisSpectre += 1; attenteSpectre.restart(); }
        };
        x.open("GET", serveur + "/api/recepteur/spectre/" + cle);
        x.send();
    }
    Timer { id: attenteSpectre; interval: 1500; onTriggered: appli.demanderSpectre() }

    function rendreCompte(touche) {
        if (serveur === "") return;
        var x = new XMLHttpRequest();
        x.open("POST", serveur + "/api/recepteur/etat");
        x.setRequestHeader("Content-Type", "application/json");
        x.send(JSON.stringify({
            id: ident, n: n, touche: touche,
            etat: lecteur.playbackState === MediaPlayer.PlayingState ? "lecture" : (lecteur.playbackState === MediaPlayer.PausedState ? "pause" : "arret"),
            position: pos / 1000, duree: dur / 1000, volume: appli.vol, fini: fini, erreur: erreur
        }));
    }

    Timer { id: relance; interval: 3000; onTriggered: appli.attendre() }
    // 45 s sans toucher la télécommande pendant la musique : vue plein écran (pas pendant un choix de profil ou de code)
    Timer {
        id: inactivite; interval: 45000; running: true
        onTriggered: {
            if (appli.charge && appli.zone !== "profils" && appli.zone !== "code" && appli.zone !== "choix") { appli.veille = true; appli.zone = "lecteur"; }
            else restart();
        }
    }
    onChargeChanged: { if (!charge) veille = false; else inactivite.restart(); }
    // attente restée sans réponse (serveur redémarré, réseau coupé) : on l'abandonne et on recommence
    Timer {
        id: garde; interval: 40000
        onTriggered: { var x = appli.enAttente; appli.enAttente = null; if (x) x.abort(); appli.relie = false; appli.attendre(); }
    }
    Timer { interval: 2000; running: true; repeat: true; onTriggered: if (appli.charge) appli.rendreCompte("") }
    // au repos aussi, de loin en loin : le serveur sait ainsi que l'appli est ouverte mais ne joue rien (appli relancée)
    Timer { interval: 8000; running: true; repeat: true; triggeredOnStart: true; onTriggered: if (!appli.charge) appli.rendreCompte("") }
    // spectre : le Player ne donne pas accès au signal, on l'anime comme un vrai (il retombe à la pause)
    Timer {
        interval: 100; running: true; repeat: true
        onTriggered: {
            var v = [], ancien = appli.niveaux, t = Date.now() / 1000;
            // vrai spectre : l'image de la partition qui correspond à la position de lecture
            var ici = appli.posVue + Math.min(1500, Date.now() - appli.posVueA) * appli.vitesse;      // position fine, à la dizaine de millisecondes
            var image = appli.partition !== "" ? Math.floor(ici / 1000 * appli.imagesParSeconde) * 24 : -1;
            var vrai = image >= 0 && image + 24 <= appli.partition.length;
            for (var i = 0; i < 24; i++) {
                var cible = 0;
                if (appli.enLecture && vrai) {
                    cible = (appli.partition.charCodeAt(image + i) - 48) / 9;
                } else if (appli.enLecture) {
                    var forme = 0.85 - i * 0.022;                                   // plus d'énergie dans les graves
                    cible = Math.max(0.05, Math.min(1, forme * (0.45 + 0.55 * Math.random()) * (0.75 + 0.25 * Math.sin(t * 2.1 + i * 0.7))));
                }
                v.push(cible > ancien[i] ? cible : Math.max(cible, ancien[i] - 0.14));   // monte vite, retombe doucement
            }
            appli.niveaux = v;
        }
    }

    // Lecteur vidéo, pas seulement audio : le serveur envoie le son dans une vidéo noire minuscule (.ts), parce que le
    // Player se met en veille pendant un son seul mais pas pendant une vidéo (28/11/2026). L'image, noire, est cachée
    // sous l'écran de l'appli. Le Player n'accepte qu'un lecteur à la fois : pas de vidéo à part.
    Video {
        id: lecteur
        x: 0; y: 0; width: 4; height: 4
        volume: appli.vol
        onStatusChanged: {
            if (status !== MediaPlayer.EndOfMedia) return;
            // fin bien avant la fin connue du titre : le flux a été coupé (serveur redémarré), ce n'est pas la fin du morceau
            if (appli.dureeConnue > 30 && appli.pos / 1000 < appli.dureeConnue - 15) appli.erreur = "flux coupé à " + Math.round(appli.pos / 1000) + " s";
            else appli.fini = true;
            appli.rendreCompte("");
        }
        onErrorChanged: { if (error === MediaPlayer.NoError) return; appli.erreur = errorString || ("erreur " + error); console.log("[sonowalk] ERREUR " + appli.erreur); appli.rendreCompte(""); }
        onPlaybackStateChanged: appli.rendreCompte("")
        onPositionChanged: if (position < appli.posZero) appli.posZero = 0      // il a bien repris à zéro
    }

    // ---- écran
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: appli.sk.page1 }
            GradientStop { position: 1.0; color: appli.sk.page2 }
        }
    }

    Item {
        id: clavier
        anchors.fill: parent
        focus: true
        Keys.onPressed: {
            var k = event.key;
            var ok = k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Select || k === Qt.Key_Space;
            var retour = k === Qt.Key_Back || k === Qt.Key_Escape || k === Qt.Key_Backspace;
            var chiffre = (k >= Qt.Key_0 && k <= Qt.Key_9) ? k - Qt.Key_0 : -1;
            var z = appli.zone, n, i;
            // 28/11 : les touches de lecture de la télécommande (<<  ▶‖  >>) pilotent la musique, les flèches ne servent
            // qu'à naviguer (demande de Tchangy Studio). P+ / P- font défiler les listes de 10 en 10, la loupe ouvre la recherche.
            var pause = k === Qt.Key_MediaTogglePlayPause || k === Qt.Key_MediaPlay || k === Qt.Key_MediaPause || k === Qt.Key_Play || k === Qt.Key_Pause;
            var suivant = k === Qt.Key_MediaNext || k === Qt.Key_AudioForward || k === Qt.Key_Forward;
            var precedent = k === Qt.Key_MediaPrevious || k === Qt.Key_AudioRewind;
            var pagePlus = k === Qt.Key_PageUp || k === Qt.Key_ChannelUp;
            var pageMoins = k === Qt.Key_PageDown || k === Qt.Key_ChannelDown;
            if (k !== Qt.Key_Yellow) console.log("[sonowalk] touche " + k + " (zone " + z + ")");
            // une vraie touche (pas le signe de vie jaune du serveur) relance le compte avant la vue plein écran ;
            // en vue plein écran, les touches de lecture agissent, toute autre touche fait revenir les menus
            if (k !== Qt.Key_Yellow) {
                inactivite.restart();
                if (appli.veille && !pause && !suivant && !precedent) { appli.veille = false; event.accepted = true; return; }
            }
            if (pause) { if (appli.charge) { if (appli.enLecture) lecteur.pause(); else lecteur.play(); } }
            else if (suivant) { if (appli.charge) appli.rendreCompte("suivant"); }
            else if (precedent) { if (appli.charge) appli.rendreCompte("precedent"); }
            else if (k === Qt.Key_Yellow) { }      // signe de vie envoyé par le serveur contre l'écran de veille, rien à faire
            else if (k === Qt.Key_Search && (z === "lecteur" || z === "onglets" || z === "liste")) { appli.changerOnglet(3); appli.zone = "clavier"; }
            else if (z === "lecteur") {
                // rien de sélectionné : la première touche de navigation ouvre le panneau
                if (ok || retour || k === Qt.Key_Up || k === Qt.Key_Down || k === Qt.Key_Left || k === Qt.Key_Right) { appli.zone = "onglets"; appli.changerOnglet(appli.onglet); }
                else return;
            } else if (z === "onglets") {
                if (k === Qt.Key_Left) appli.changerOnglet(appli.onglet - 1);
                else if (k === Qt.Key_Right) appli.changerOnglet(appli.onglet + 1);
                else if (ok || k === Qt.Key_Down) appli.entrer();
                else if (retour) appli.zone = "lecteur";
                else return;
            } else if (z === "liste") {
                n = appli.lignesVues.length;
                if (k === Qt.Key_Down) appli.sel = Math.min(n - 1, appli.sel + 1);
                else if (k === Qt.Key_Up) { if (appli.sel > 0) appli.sel -= 1; else appli.zone = appli.onglet === 3 ? "clavier" : "onglets"; }
                else if (k === Qt.Key_Right || pageMoins) appli.sel = Math.min(n - 1, appli.sel + 10);
                else if (k === Qt.Key_Left || pagePlus) appli.sel = Math.max(0, appli.sel - 10);
                else if (ok) appli.activer(appli.lignesVues[appli.sel]);
                else if (retour) { if (appli.onglet === 3) appli.zone = "clavier"; else appli.retourPanneau(); }
                else return;
            } else if (z === "clavier") {
                // 36 touches en 6 colonnes (6 rangées), puis ESPACE / EFFACER / TOUT EFFACER, chacune large de 2 colonnes
                n = appli.touches.length;
                var c6 = appli.colsClavier, tSel = appli.toucheSel;
                if (k === Qt.Key_Right) appli.toucheSel = Math.min(n - 1, tSel + 1);
                else if (k === Qt.Key_Left) appli.toucheSel = Math.max(0, tSel - 1);
                else if (k === Qt.Key_Down) {
                    if (tSel < 30) appli.toucheSel = tSel + c6;
                    else if (tSel < 36) appli.toucheSel = 36 + Math.floor((tSel - 30) / 2);
                    else if (appli.resultats.length) { appli.sel = 0; appli.zone = "liste"; }
                }
                else if (k === Qt.Key_Up) {
                    if (tSel >= 36) appli.toucheSel = 30 + (tSel - 36) * 2;
                    else if (tSel >= c6) appli.toucheSel = tSel - c6;
                    else appli.zone = "onglets";
                }
                else if (ok) appli.taper(appli.touches[appli.toucheSel]);
                else if (chiffre >= 0) appli.taper(String(chiffre));
                else if (retour) appli.zone = "onglets";
                else return;
            } else if (z === "choix") {
                if (k === Qt.Key_Down) appli.choixSel = Math.min(3, appli.choixSel + 1);
                else if (k === Qt.Key_Up) appli.choixSel = Math.max(0, appli.choixSel - 1);
                else if (ok) appli.choisir(appli.choixSel);
                else if (retour || k === Qt.Key_Left) appli.zone = appli.zoneAvantChoix;
                else return;
            } else if (z === "profils") {
                n = appli.profils.length;
                if (k === Qt.Key_Right) appli.profilSel = Math.min(n - 1, appli.profilSel + 1);
                else if (k === Qt.Key_Left) appli.profilSel = Math.max(0, appli.profilSel - 1);
                else if (ok && n) appli.choisirProfil(appli.profils[appli.profilSel]);
                else if (retour) appli.zone = appli.session !== "" ? "onglets" : "lecteur";
                else return;
            } else if (z === "adresse") {
                // pavé 4 × 4 : chiffres, point, deux-points, effacer, valider ; les touches chiffrées tapent directement
                if (appli.adresseEssai) { }
                else if (chiffre >= 0) appli.toucheAdresse(String(chiffre));
                else if (k === Qt.Key_Right) appli.adresseSel = Math.min(15, appli.adresseSel + 1);
                else if (k === Qt.Key_Left) appli.adresseSel = Math.max(0, appli.adresseSel - 1);
                else if (k === Qt.Key_Down) appli.adresseSel = Math.min(15, appli.adresseSel + 4);
                else if (k === Qt.Key_Up) appli.adresseSel = Math.max(0, appli.adresseSel - 4);
                else if (ok) appli.toucheAdresse(appli.touchesAdresse[appli.adresseSel]);
                else if (retour) { if (appli.serveur !== "") appli.zone = appli.zoneAvantAdresse; else appli.toucheAdresse("EFFACER"); }
                else return;
            } else if (z === "code") {
                // pavé à l'écran : 1 2 3 / 4 5 6 / 7 8 9 / effacer 0 annuler (pour un enfant, 1 à 9 sont ses dessins)
                if (chiffre >= 0) appli.chiffreCode(chiffre);
                else if (k === Qt.Key_Right) appli.codeSel = Math.min(11, appli.codeSel + 1);
                else if (k === Qt.Key_Left) appli.codeSel = Math.max(0, appli.codeSel - 1);
                else if (k === Qt.Key_Down) appli.codeSel = Math.min(11, appli.codeSel + 3);
                else if (k === Qt.Key_Up) appli.codeSel = Math.max(0, appli.codeSel - 3);
                else if (ok) {
                    i = appli.codeSel;
                    if (i < 9) appli.chiffreCode(i + 1);
                    else if (i === 9) appli.codeSaisi = appli.codeSaisi.slice(0, -1);
                    else if (i === 10) { if (appli.profilChoisi && appli.profilChoisi.code !== "images") appli.chiffreCode(0); }
                    else appli.zone = "profils";
                }
                else if (retour) appli.zone = "profils";
                else return;
            } else return;
            event.accepted = true;
        }

        // =================== fenêtre du lecteur ===================
        Rectangle {
            id: fenetre
            // veille (03/12, demande de Tchangy Studio) : c'est l'écran du lecteur lui-même qui passe au centre, en grand
            x: appli.veille ? (appli.width - width) / 2 : 40 * u
            y: appli.veille ? (appli.height - height) / 2 : 40 * u
            width: 660 * u; height: 600 * u
            scale: appli.veille ? Math.min(1.16, appli.height * 0.96 / height) : 1
            Behavior on x { NumberAnimation { duration: 600; easing.type: Easing.InOutQuad } }
            Behavior on y { NumberAnimation { duration: 600; easing.type: Easing.InOutQuad } }
            Behavior on scale { NumberAnimation { duration: 600; easing.type: Easing.InOutQuad } }
            radius: appli.sk.rayon * u; color: appli.sk.sombre
            Rectangle {
                anchors.fill: parent; anchors.margins: 2 * u; radius: parent.radius; color: appli.sk.clair
                Rectangle {
                    anchors.fill: parent; anchors.leftMargin: 2 * u; anchors.topMargin: 2 * u; radius: parent.radius
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: appli.sk.fond1 }
                        GradientStop { position: 1.0; color: appli.sk.fond2 }
                    }
                }
            }

            // barre de titre
            Item {
                x: 26 * u; y: 16 * u; width: parent.width - 52 * u; height: 34 * u
                Rectangle { id: voyant; width: 14 * u; height: 14 * u; radius: 7 * u; anchors.verticalCenter: parent.verticalCenter
                            color: appli.enLecture ? appli.sk.lcdTexte : appli.sk.sombre; border.width: 1; border.color: appli.sk.sombre }
                Text { x: 28 * u; anchors.verticalCenter: parent.verticalCenter; text: "SONOWALK"; color: appli.sk.titre
                       font.family: appli.pTitre; font.pixelSize: 24 * u * appli.kp; font.bold: true; font.letterSpacing: 5 * u }
                Text { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: appli.relie ? appli.sk.nom.toUpperCase() : "RECHERCHE DU SERVEUR"
                       color: appli.sk.titre; opacity: 0.7; font.family: appli.pTitre; font.pixelSize: 16 * u * appli.kp; font.letterSpacing: 2 * u }
            }

            // écran LCD
            Rectangle {
                id: lcd
                x: 24 * u; y: 62 * u; width: parent.width - 48 * u; height: 300 * u
                radius: appli.sk.lcdRayon * u; border.width: 2 * u; border.color: appli.sk.sombre
                gradient: Gradient {
                    GradientStop { position: 0.0; color: appli.sk.lcd1 }
                    GradientStop { position: 1.0; color: appli.sk.lcd2 }
                }

                // pochette
                Rectangle {
                    id: cadre
                    x: 22 * u; y: 22 * u; width: 176 * u; height: 176 * u; color: "transparent"
                    border.width: 1; border.color: appli.sk.lcdTexte; clip: true
                    Text { anchors.centerIn: parent; text: appli.charge ? appli.titre.charAt(0).toUpperCase() : "S"; color: appli.sk.lcdTexte; opacity: 0.35
                           font.family: appli.pLcd; font.pixelSize: 96 * u * appli.kp; font.bold: true; visible: image.status !== Image.Ready }
                    Image { id: image; anchors.fill: parent; anchors.margins: 1; source: appli.pochette; asynchronous: true
                            fillMode: Image.PreserveAspectCrop; sourceSize.width: 400; sourceSize.height: 400 }
                }

                // temps en chiffres à segments
                Row {
                    id: horloge
                    x: 222 * u; y: 24 * u; spacing: 10 * u
                    property string txt: appli.chiffres(appli.pos)
                    Repeater {
                        model: 5                                    // m m : s s
                        Item {
                            id: ch
                            width: (index === 2 ? 16 : 46) * u; height: 84 * u
                            property int v: index === 2 ? -1 : parseInt(horloge.txt.charAt(index > 2 ? index - 1 : index))
                            // segments a b c d e f g allumés pour chaque chiffre
                            property var carte: ["1111110", "0110000", "1101101", "1111001", "0110011", "1011011", "1011111", "1110000", "1111111", "1111011"]
                            property string seg: v < 0 ? "0000000" : carte[v]
                            property real e: 8 * u                 // épaisseur d'un segment
                            // deux points
                            Rectangle { visible: ch.v < 0; x: 4 * u; y: 24 * u; width: 9 * u; height: 9 * u; color: appli.sk.lcdTexte }
                            Rectangle { visible: ch.v < 0; x: 4 * u; y: 54 * u; width: 9 * u; height: 9 * u; color: appli.sk.lcdTexte }
                            Rectangle { visible: ch.v >= 0; x: ch.e; y: 0; width: ch.width - 2 * ch.e; height: ch.e; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(0) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: ch.width - ch.e; y: ch.e; width: ch.e; height: 30 * u; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(1) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: ch.width - ch.e; y: 46 * u; width: ch.e; height: 30 * u; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(2) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: ch.e; y: 76 * u; width: ch.width - 2 * ch.e; height: ch.e; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(3) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: 0; y: 46 * u; width: ch.e; height: 30 * u; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(4) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: 0; y: ch.e; width: ch.e; height: 30 * u; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(5) === "1" ? 1 : 0.08 }
                            Rectangle { visible: ch.v >= 0; x: ch.e; y: 38 * u; width: ch.width - 2 * ch.e; height: ch.e; color: appli.sk.lcdTexte; opacity: ch.seg.charAt(6) === "1" ? 1 : 0.08 }
                        }
                    }
                }

                // infos à droite du temps
                Column {
                    anchors.right: parent.right; anchors.rightMargin: 22 * u; y: 24 * u; spacing: 6 * u
                    Text { anchors.right: parent.right; text: appli.erreur !== "" ? "ERREUR" : (!appli.charge ? "PRET" : (appli.enLecture ? "LECTURE" : "PAUSE"))
                           color: appli.sk.lcdTexte; font.family: appli.pLcd; font.pixelSize: 20 * u * appli.kp; font.bold: true; font.letterSpacing: 2 * u }
                    Text { anchors.right: parent.right; text: appli.total > 0 ? (appli.rang + " / " + appli.total) : ""; color: appli.sk.lcdTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                    // durée et égaliseur sur deux lignes : sur une seule, la ligne débordait sur l'horloge (« 0:00 » derrière les chiffres, 03/12) ;
                    // pas de durée pour une radio en direct
                    Text { anchors.right: parent.right; visible: text !== ""; text: appli.charge && appli.dur > 0 ? appli.duree(appli.dur) : ""; color: appli.sk.lcdTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                    Text { anchors.right: parent.right; visible: text !== ""; text: appli.charge && appli.eqNom !== "" ? "EQ " + appli.eqNom.toUpperCase() : ""; color: appli.sk.lcdTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                }

                // titre qui défile
                Item {
                    id: bande
                    x: 222 * u; y: 126 * u; width: parent.width - 244 * u; height: 34 * u; clip: true
                    Text {
                        id: defile
                        text: appli.charge ? (appli.artiste !== "" ? appli.artiste + "  -  " : "") + appli.titre
                                           : "Sur ton téléphone : SonoWalk, Diffuser, puis « " + appli.nomAppareil + " »"
                        color: appli.sk.lcdTexte; font.family: appli.pLcd; font.pixelSize: 26 * u * appli.kp; font.bold: true
                        onTextChanged: { tourne.stop(); x = 0; if (width > bande.width) tourne.start(); }
                        SequentialAnimation on x {
                            id: tourne; running: false; loops: Animation.Infinite
                            PauseAnimation { duration: 2500 }
                            NumberAnimation { from: 0; to: -(defile.width - bande.width); duration: Math.max(1, (defile.width - bande.width)) * 22 }
                            PauseAnimation { duration: 2500 }
                            NumberAnimation { to: 0; duration: 600 }
                        }
                    }
                }
                Text { x: 222 * u; y: 168 * u; width: parent.width - 244 * u; text: appli.charge && appli.album !== appli.titre && appli.album.indexOf("Unknown") < 0 ? appli.album : ""; color: appli.sk.lcdTexte; opacity: 0.7; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp; elide: Text.ElideRight }

                // spectre : 24 colonnes de 9 pavés
                Row {
                    x: 22 * u; y: 214 * u; spacing: 4 * u
                    Repeater {
                        model: 24
                        Column {
                            id: colonne
                            property real niveau: appli.niveaux[index]
                            spacing: 2 * u
                            Repeater {
                                model: 9
                                Rectangle {
                                    width: 20 * u; height: 5.5 * u
                                    property int etage: 8 - index           // 0 en bas
                                    color: etage >= 7 ? appli.sk.haut : (etage >= 4 ? appli.sk.milieu : appli.sk.bas)
                                    opacity: colonne.niveau * 9 > etage ? 1 : 0.07
                                }
                            }
                        }
                    }
                }
            }

            // avancement
            Rectangle {
                id: piste
                x: 24 * u; y: 380 * u; width: parent.width - 48 * u; height: 12 * u; radius: 3 * u; color: appli.sk.lcd2; border.width: 1; border.color: appli.sk.sombre
                Rectangle { x: 1; y: 1; height: parent.height - 2; radius: 3 * u; color: appli.sk.lcdTexte
                            width: appli.dur > 0 ? (parent.width - 2) * Math.min(1, appli.pos / appli.dur) : 0 }
            }

            // boutons : précédent, lecture, pause, stop, suivant
            Row {
                x: 24 * u; y: 416 * u; spacing: 12 * u
                Repeater {
                    model: 5
                    Rectangle {
                        id: bouton
                        width: 78 * u; height: 78 * u
                        radius: appli.sk.bRond ? width / 2 : 0
                        property bool allume: (index === 1 && appli.enLecture) || (index === 2 && appli.charge && !appli.enLecture && lecteur.playbackState === MediaPlayer.PausedState)
                        color: allume ? appli.sk.lcd2 : (index === 1 ? appli.sk.bPrincipal : appli.sk.bFond)
                        border.width: 2 * u; border.color: appli.sk.bBord
                        property color encre: allume ? appli.sk.lcdTexte : appli.sk.bTexte
                        Item {
                            anchors.centerIn: parent; width: 34 * u; height: 30 * u
                            // triangle vers la droite : un carré tourné, coupé par son cadre
                            Item { visible: index === 1 || index === 4; x: (index === 4 ? 5 : 11) * u; width: 22 * u; height: 30 * u; clip: true
                                   Rectangle { width: 22 * u; height: 22 * u; x: -11 * u; y: 4 * u; rotation: 45; color: bouton.encre } }
                            Rectangle { visible: index === 4; x: 23 * u; width: 6 * u; height: 30 * u; color: bouton.encre }
                            // triangle vers la gauche
                            Item { visible: index === 0; x: 7 * u; width: 22 * u; height: 30 * u; clip: true
                                   Rectangle { width: 22 * u; height: 22 * u; x: 11 * u; y: 4 * u; rotation: 45; color: bouton.encre } }
                            Rectangle { visible: index === 0; x: 5 * u; width: 6 * u; height: 30 * u; color: bouton.encre }
                            // pause
                            Rectangle { visible: index === 2; x: 6 * u; width: 8 * u; height: 30 * u; color: bouton.encre }
                            Rectangle { visible: index === 2; x: 20 * u; width: 8 * u; height: 30 * u; color: bouton.encre }
                            // stop
                            Rectangle { visible: index === 3; x: 4 * u; y: 2 * u; width: 26 * u; height: 26 * u; color: bouton.encre }
                        }
                    }
                }
            }

            // volume (affiché seulement quand il change)
            Item {
                x: 490 * u; y: 430 * u; width: parent.width - 514 * u; height: 50 * u
                opacity: appli.volVu ? 1 : 0; visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: 300 } }
                Text { text: "VOL  " + Math.round(appli.vol * 100); color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp; font.bold: true; font.letterSpacing: 2 * u }
                Rectangle { y: 30 * u; width: parent.width; height: 10 * u; radius: 3 * u; color: appli.sk.lcd2; border.width: 1; border.color: appli.sk.sombre
                            Rectangle { x: 1; y: 1; width: (parent.width - 2) * appli.vol; height: parent.height - 2; radius: 3 * u; color: appli.sk.lcdTexte } }
            }

            // mode d'emploi de la télécommande
            Text {
                x: 24 * u; y: 524 * u; width: parent.width - 48 * u; wrapMode: Text.WordWrap
                text: appli.veille ? "une flèche pour les menus" : appli.zone === "lecteur"
                      ? "▶‖ pause    <<  >> titre    flèches : menus"
                      : "OK choisir    retour revenir    P+ P- défiler    loupe chercher"
                color: appli.sk.titre; opacity: 0.85; font.family: appli.pTitre; font.pixelSize: (appli.pixel ? 17 : 21) * u * appli.kp
            }
        }

        // =================== panneau de droite : File, Biblio, Radios, Chercher, Profil ===================
        Rectangle {
            id: fenFile
            x: 720 * u; y: 40 * u; width: 520 * u; height: 600 * u
            opacity: appli.veille ? 0 : 1; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 400 } }
            radius: appli.sk.rayon * u; color: appli.panneau ? appli.sk.actif : appli.sk.sombre
            Rectangle {
                anchors.fill: parent; anchors.margins: (appli.panneau ? 4 : 2) * u; radius: parent.radius; color: appli.sk.clair
                Rectangle {
                    anchors.fill: parent; anchors.leftMargin: 2 * u; anchors.topMargin: 2 * u; radius: parent.radius
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: appli.sk.fond1 }
                        GradientStop { position: 1.0; color: appli.sk.fond2 }
                    }
                }
            }
            // onglets
            Row {
                x: 18 * u; y: 12 * u; spacing: 6 * u
                Repeater {
                    model: appli.nomsOnglets.length
                    Rectangle {
                        property bool choisi: index === appli.onglet
                        property bool vise: choisi && appli.zone === "onglets"
                        width: 91 * u; height: 40 * u; radius: 6 * u
                        color: vise ? appli.sk.actif : "transparent"
                        border.width: vise ? 3 * u : (choisi ? 2 * u : 0); border.color: vise ? "#FFFFFF" : appli.sk.titre
                        scale: vise ? 1.06 : 1
                        Text { anchors.centerIn: parent; text: index === 4 && appli.profilNom !== "" ? appli.profilNom.toUpperCase() : appli.nomsOnglets[index]
                               width: parent.width - 6 * u; horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                               color: choisi && appli.zone === "onglets" ? appli.sk.actifTexte : appli.sk.titre; opacity: choisi ? 1 : 0.65
                               font.family: appli.pTitre; font.pixelSize: 16 * u * appli.kp; font.bold: true }
                    }
                }
            }
            Text {
                x: 24 * u; y: 60 * u; width: parent.width - 48 * u; elide: Text.ElideRight
                text: appli.onglet === 0 ? "FILE D'ATTENTE" : (appli.onglet === 3 ? "CHERCHER" : (appli.onglet === 4 ? "QUI ÉCOUTE ?"
                      : (appli.page ? appli.page.titre.toUpperCase() : ""))) + (appli.chargement ? "   …" : "")
                color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 19 * u * appli.kp; font.bold: true; font.letterSpacing: 2 * u
            }
            Rectangle {
                id: zoneListe
                x: 20 * u; y: 92 * u; width: parent.width - 40 * u; height: parent.height - 136 * u
                radius: Math.min(appli.sk.lcdRayon, 12) * u; color: appli.sk.fileFond; border.width: 2 * u; border.color: appli.sk.sombre; clip: true

                // recherche : texte tapé et clavier
                Column {
                    id: blocClavier
                    visible: appli.onglet === 3
                    x: 8 * u; y: 8 * u; width: parent.width - 16 * u; spacing: 8 * u
                    Rectangle {
                        width: parent.width; height: 46 * u; radius: 6 * u; color: "transparent"; border.width: 2 * u; border.color: appli.sk.fileTexte
                        Text { x: 10 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 20 * u; elide: Text.ElideLeft
                               text: appli.saisie === "" ? "Artiste, album, titre ou radio" : appli.saisie + (appli.zone === "clavier" ? "▌" : "")
                               color: appli.sk.fileTexte; opacity: appli.saisie === "" ? 0.5 : 1; font.family: appli.pLcd; font.pixelSize: 24 * u * appli.kp }
                    }
                    // en parcourant les résultats, le clavier se replie pour leur laisser la place
                    Grid {
                        id: grilleTouches
                        visible: appli.zone !== "liste"
                        columns: appli.colsClavier; spacing: 6 * u
                        property real cote: (blocClavier.width - (appli.colsClavier - 1) * 6 * u) / appli.colsClavier
                        Repeater {
                            model: 36
                            Rectangle {
                                property string t: appli.touches[index]
                                property bool ici: appli.zone === "clavier" && index === appli.toucheSel
                                width: grilleTouches.cote; height: 40 * u; radius: 6 * u
                                color: ici ? appli.sk.actif : "transparent"; border.width: ici ? 3 * u : 1; border.color: ici ? "#FFFFFF" : appli.sk.fileTexte
                                Text { anchors.centerIn: parent; text: parent.t; color: parent.ici ? appli.sk.actifTexte : appli.sk.fileTexte
                                       font.family: appli.pLcd; font.pixelSize: 24 * u * appli.kp; font.bold: true }
                            }
                        }
                    }
                    Row {
                        visible: appli.zone !== "liste"
                        spacing: 6 * u
                        Repeater {
                            model: 3
                            Rectangle {
                                property string t: appli.touches[36 + index]
                                property bool ici: appli.zone === "clavier" && 36 + index === appli.toucheSel
                                width: 2 * grilleTouches.cote + 6 * u; height: 40 * u; radius: 6 * u
                                color: ici ? appli.sk.actif : "transparent"; border.width: ici ? 3 * u : 1; border.color: ici ? "#FFFFFF" : appli.sk.fileTexte
                                Text { anchors.centerIn: parent; text: parent.t === "EFFACER" ? "EFFACER" : (parent.t === "TOUT EFFACER" ? "TOUT EFFACER" : "ESPACE")
                                       color: parent.ici ? appli.sk.actifTexte : appli.sk.fileTexte
                                       font.family: appli.pTitre; font.pixelSize: 15 * u * appli.kp; font.bold: true }
                            }
                        }
                    }
                    Text { visible: appli.zone === "clavier" && appli.resultats.length > 0; text: appli.resultats.length + " résultats : flèche bas"
                           color: appli.sk.fileTexte; opacity: 0.75; font.family: appli.pTitre; font.pixelSize: 16 * u * appli.kp }
                }

                Text { visible: appli.lignesVues.length === 0 && appli.onglet !== 3; anchors.centerIn: parent; width: parent.width - 40 * u
                       horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: appli.onglet === 0 ? "Rien en attente." : (appli.session === "" ? "Choisis d'abord qui écoute (onglet Profil)." : (appli.chargement ? "Chargement…" : "OK pour ouvrir"))
                       color: appli.sk.fileTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 20 * u * appli.kp }

                ListView {
                    id: liste
                    x: 4 * u; y: appli.onglet === 3 ? blocClavier.height + 16 * u : 8 * u
                    width: parent.width - 8 * u; height: parent.height - y - 4 * u
                    clip: true; model: appli.lignesVues.length
                    currentIndex: appli.sel
                    highlightMoveDuration: 120
                    onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
                    delegate: Rectangle {
                        property var ligne: appli.lignesVues[index]
                        property bool ici: index === appli.sel && appli.zone === "liste"
                        property bool joue: ligne && ligne.type === "fileTitre" && ligne.rang === appli.rang
                        width: liste.width; height: 66 * u; radius: 8 * u; z: ici ? 2 : 1
                        color: ici ? appli.sk.actif : (joue ? Qt.rgba(1, 1, 1, 0.10) : "transparent")
                        border.width: ici ? 3 * u : 0; border.color: "#FFFFFF"
                        scale: ici ? 1.02 : 1
                        Behavior on scale { NumberAnimation { duration: 90 } }
                        Image { id: vignette; visible: !!(ligne && ligne.image) && status !== Image.Error; x: 8 * u; y: 7 * u; width: 52 * u; height: 52 * u
                                source: ligne && ligne.image ? ligne.image : ""; asynchronous: true; fillMode: Image.PreserveAspectCrop }
                        Text { visible: !!(ligne && ligne.numero); x: 4 * u; width: 50 * u; anchors.verticalCenter: parent.verticalCenter; horizontalAlignment: Text.AlignRight
                               text: ligne && ligne.numero ? ligne.numero : ""; color: parent.ici ? appli.sk.actifTexte : appli.sk.fileTexte; opacity: 0.7
                               font.family: appli.pLcd; font.pixelSize: 20 * u * appli.kp }
                        Column {
                            x: (ligne && (ligne.image || ligne.numero) ? 70 : 14) * u; width: parent.width - x - (ligne && ligne.duree ? 74 : 12) * u
                            anchors.verticalCenter: parent.verticalCenter
                            Text { width: parent.width; text: ligne ? ligne.texte : ""; elide: Text.ElideRight
                                   color: ici ? appli.sk.actifTexte : appli.sk.fileTexte; font.family: appli.pLcd; font.pixelSize: 24 * u * appli.kp; font.bold: ici || joue }
                            Text { visible: !!(ligne && ligne.sous); width: parent.width; text: ligne && ligne.sous ? ligne.sous : ""; elide: Text.ElideRight
                                   color: ici ? appli.sk.actifTexte : appli.sk.fileTexte; opacity: 0.75; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                        }
                        Text { visible: !!(ligne && ligne.duree); anchors.right: parent.right; anchors.rightMargin: 8 * u; anchors.verticalCenter: parent.verticalCenter
                               text: ligne && ligne.duree ? ligne.duree : ""; color: ici ? appli.sk.actifTexte : appli.sk.fileTexte; opacity: 0.7
                               font.family: appli.pLcd; font.pixelSize: 19 * u * appli.kp }
                    }
                }
            }
            Text {
                x: 24 * u; y: parent.height - 36 * u; width: parent.width - 48 * u; elide: Text.ElideRight
                text: appli.message !== "" ? appli.message : (appli.onglet !== 0 && appli.lignesVues.length > 1 ? (appli.sel + 1) + " / " + appli.lignesVues.length : "")
                color: appli.sk.titre; opacity: 0.85; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp
            }
        }

        // =================== choix sur un titre ===================
        Rectangle {
            visible: appli.zone === "choix"
            x: 790 * u; y: 230 * u; width: 420 * u; height: 270 * u; radius: 10 * u
            color: appli.sk.fond1; border.width: 3 * u; border.color: appli.sk.actif
            Text { x: 20 * u; y: 14 * u; width: parent.width - 40 * u; elide: Text.ElideRight
                   text: appli.choixLigne ? (appli.choixLigne.titres.length > 1 ? appli.choixLigne.titres.length + " titres" : appli.choixLigne.titres[0].title) : ""
                   color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp; font.bold: true }
            Column {
                x: 14 * u; y: 52 * u; width: parent.width - 28 * u; spacing: 6 * u
                Repeater {
                    model: 4
                    Rectangle {
                        width: parent.width; height: 46 * u; radius: 6 * u
                        color: index === appli.choixSel ? appli.sk.actif : "transparent"
                        border.width: index === appli.choixSel ? 3 * u : 0; border.color: "#FFFFFF"
                        Text { x: 14 * u; anchors.verticalCenter: parent.verticalCenter; text: appli.choixTextes[index]
                               color: index === appli.choixSel ? appli.sk.actifTexte : appli.sk.titre
                               font.family: appli.pTitre; font.pixelSize: 22 * u * appli.kp; font.bold: index === appli.choixSel }
                    }
                }
            }
        }

        // =================== adresse du serveur SonoWalk ===================
        Rectangle {
            visible: appli.zone === "adresse"
            anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.88)
            Rectangle {
                anchors.centerIn: parent; width: 1000 * u; height: 560 * u; radius: 16 * u
                color: appli.sk.fond1; border.width: 3 * u; border.color: appli.sk.sombre
                Text { x: 40 * u; y: 30 * u; text: "ADRESSE DU SERVEUR SONOWALK"; color: appli.sk.titre
                       font.family: appli.pTitre; font.pixelSize: 30 * u * appli.kp; font.bold: true; font.letterSpacing: 3 * u }
                Text { x: 40 * u; y: 84 * u; width: 460 * u; wrapMode: Text.WordWrap; color: appli.sk.titre; opacity: 0.85
                       font.family: appli.pTitre; font.pixelSize: 20 * u * appli.kp
                       text: "SonoWalk joue la musique de ton serveur SonoWalk. Tape son adresse sur ton réseau, par exemple 192.168.1.20:8090. Sans port précisé, c'est 8090.\n\nTouches chiffrées de la télécommande, ou flèches et OK." }
                Rectangle {
                    x: 40 * u; y: 300 * u; width: 460 * u; height: 64 * u; radius: 8 * u; color: appli.sk.fileFond
                    border.width: 2 * u; border.color: appli.sk.titre
                    Text { x: 18 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 36 * u; elide: Text.ElideLeft
                           text: appli.adresseSaisie === "" ? "192.168.1.20:8090" : appli.adresseSaisie + "▌"
                           color: appli.sk.fileTexte; opacity: appli.adresseSaisie === "" ? 0.4 : 1; font.family: appli.pLcd; font.pixelSize: 32 * u * appli.kp }
                }
                Text { x: 40 * u; y: 384 * u; width: 460 * u; wrapMode: Text.WordWrap
                       text: appli.adresseEssai ? "Recherche de SonoWalk…" : appli.adresseErreur
                       color: appli.adresseEssai ? appli.sk.titre : "#FF6B5A"; font.family: appli.pTitre; font.pixelSize: 20 * u * appli.kp }
                Grid {
                    x: 540 * u; y: 84 * u; columns: 4; spacing: 10 * u
                    Repeater {
                        model: 16
                        Rectangle {
                            property string t: appli.touchesAdresse[index]
                            property bool ici: index === appli.adresseSel
                            width: 100 * u; height: 92 * u; radius: 10 * u
                            color: ici ? appli.sk.actif : (t === "VALIDER" ? Qt.rgba(1, 1, 1, 0.10) : appli.sk.fond2)
                            border.width: ici ? 4 * u : 2 * u; border.color: ici ? "#FFFFFF" : appli.sk.sombre
                            scale: ici ? 1.06 : 1
                            Text { anchors.centerIn: parent; width: parent.width - 8 * u; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                                   text: parent.t === "EFFACER" ? "⌫" : parent.t
                                   color: parent.ici ? appli.sk.actifTexte : appli.sk.titre; font.family: appli.pTitre; font.bold: true
                                   font.pixelSize: (parent.t.length > 1 && parent.t !== "EFFACER" ? 15 : 34) * u * appli.kp }
                        }
                    }
                }
            }
        }

        // =================== « qui écoute ? » et code ===================
        Rectangle {
            visible: appli.zone === "profils" || appli.zone === "code"
            anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.82)
            Rectangle {
                anchors.centerIn: parent; width: 900 * u; height: 520 * u; radius: appli.sk.rayon * u
                color: appli.sk.fond1; border.width: 3 * u; border.color: appli.sk.sombre
                Text { x: 40 * u; y: 30 * u; text: appli.zone === "profils" ? "QUI ÉCOUTE ?" : ("CODE DE " + (appli.profilChoisi ? appli.profilChoisi.nom.toUpperCase() : ""))
                       color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 30 * u * appli.kp; font.bold: true; font.letterSpacing: 4 * u }
                // profils
                Row {
                    visible: appli.zone === "profils"
                    anchors.horizontalCenter: parent.horizontalCenter; y: 130 * u; spacing: 24 * u
                    Repeater {
                        model: appli.profils.length
                        Column {
                            property var p: appli.profils[index]
                            property bool ici: index === appli.profilSel
                            spacing: 10 * u
                            Rectangle {
                                id: rond
                                property var av: parent.p.avatar || {}
                                width: 130 * u; height: 130 * u; radius: 65 * u
                                color: av.image && imageAvatar.status === Image.Ready ? "transparent" : (av.fond || parent.p.couleur || "#888888")
                                border.width: parent.ici ? 8 * u : 0; border.color: appli.sk.titre
                                scale: parent.ici ? 1.08 : 1
                                Behavior on scale { NumberAnimation { duration: 120 } }
                                // avatar illustré choisi dans SonoWalk (servi en PNG par le relais), sinon l'initiale sur sa couleur
                                Image { id: imageAvatar; anchors.fill: parent; anchors.margins: parent.border.width; visible: !!rond.av.image && status === Image.Ready
                                        source: rond.av.image ? appli.serveur + rond.av.image : ""; asynchronous: true; smooth: true; fillMode: Image.PreserveAspectFit }
                                Text { anchors.centerIn: parent; visible: !imageAvatar.visible; text: parent.parent.p.nom.charAt(0).toUpperCase(); color: "#FFFFFF"; font.pixelSize: 60 * u; font.bold: true }
                            }
                            Text { width: 130 * u; horizontalAlignment: Text.AlignHCenter; text: parent.p.nom; elide: Text.ElideRight
                                   color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 20 * u * appli.kp; font.bold: parent.ici }
                        }
                    }
                }
                // pavé du code
                Grid {
                    visible: appli.zone === "code"
                    x: 60 * u; y: 110 * u; columns: 3; spacing: 10 * u
                    Repeater {
                        model: 12
                        Rectangle {
                            property bool images: appli.profilChoisi && appli.profilChoisi.code === "images"
                            property bool ici: index === appli.codeSel
                            width: 110 * u; height: 82 * u; radius: 8 * u
                            color: ici ? appli.sk.actif : appli.sk.fond2; border.width: 2 * u; border.color: appli.sk.sombre
                            opacity: index === 10 && images ? 0.3 : 1
                            Rectangle { visible: parent.images && index < 9; x: 10 * u; anchors.verticalCenter: parent.verticalCenter
                                        width: 34 * u; height: 34 * u; radius: 17 * u; color: index < 9 ? appli.dessins[index][1] : "transparent" }
                            Text { anchors.centerIn: parent; anchors.horizontalCenterOffset: parent.images && index < 9 ? 18 * u : 0
                                   text: index < 9 ? (parent.images ? (index + 1) + "\n" + appli.dessins[index][0] : String(index + 1))
                                         : (index === 9 ? "⌫" : (index === 10 ? "0" : "annuler"))
                                   horizontalAlignment: Text.AlignHCenter
                                   color: parent.ici ? appli.sk.actifTexte : appli.sk.titre; font.family: appli.pTitre
                                   font.pixelSize: (index < 9 && parent.images ? 16 : (index === 11 ? 18 : 30)) * u * appli.kp; font.bold: true }
                        }
                    }
                }
                Column {
                    visible: appli.zone === "code"
                    x: 470 * u; y: 120 * u; width: 380 * u; spacing: 22 * u
                    Row {
                        spacing: 14 * u
                        Repeater {
                            model: appli.profilChoisi && appli.profilChoisi.code === "images" ? 3 : 4
                            Rectangle {
                                width: 70 * u; height: 70 * u; radius: 10 * u; color: "transparent"; border.width: 3 * u; border.color: appli.sk.titre
                                property int c: index < appli.codeSaisi.length ? parseInt(appli.codeSaisi.charAt(index), 10) : -1
                                Rectangle { visible: parent.c >= 0; anchors.centerIn: parent; width: 30 * u; height: 30 * u; radius: 15 * u
                                            color: appli.profilChoisi && appli.profilChoisi.code === "images" && parent.c > 0 ? appli.dessins[parent.c - 1][1] : appli.sk.titre }
                            }
                        }
                    }
                    Text { width: parent.width; wrapMode: Text.WordWrap; color: appli.sk.titre; opacity: 0.85; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp
                           text: appli.profilChoisi && appli.profilChoisi.code === "images"
                                 ? "Choisis tes 3 dessins : le chiffre de chaque dessin sur la télécommande, ou flèches et OK."
                                 : "Tape ton code à 4 chiffres : touches chiffrées, ou flèches et OK." }
                }
                Text { x: 40 * u; y: parent.height - 60 * u; width: parent.width - 80 * u; wrapMode: Text.WordWrap
                       text: appli.codeErreur !== "" ? appli.codeErreur
                             : (appli.zone === "profils" ? "gauche / droite  choisir   ·   OK  valider   ·   retour  fermer" : "retour  changer de profil")
                       color: appli.codeErreur !== "" ? "#FF6B5A" : appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp }
            }
        }
    }

    Component.onCompleted: {
        // relais (installation de développement) : le serveur est le relais lui-même ; sinon l'adresse gardée, ou on la demande
        if (parRelais) serveur = String(Qt.resolvedUrl("main.qml")).replace(/^(http:\/\/[^\/:]+):8765\/.*$/, "$1:8766");
        else serveur = reglages.serveur;
        if (!parRelais) ident = identAppareil();      // lu ici, comme l'adresse : les réglages sont chargés à ce moment
        console.log("[sonowalk] récepteur démarré, serveur " + (serveur || "à saisir"));
        if (serveur === "") { zone = "adresse"; return; }
        attendre(); attenteProfil.start();
    }
}
