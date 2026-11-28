// SonoWalk sur le Freebox Player — récepteur, à l'image du lecteur SonoWalk (27/11/2026).
// L'appli ne choisit pas la musique : elle joue ce que SonoWalk lui envoie (bouton « Diffuser » du téléphone) et sort
// le son sur les enceintes du Player. Elle reprend la fenêtre du lecteur (barre de titre, écran LCD, spectre, boutons,
// file d'attente) et le skin du profil qui diffuse : Rétro 99, Chrome liquide ou Platine 2005.
// Ordres : attente longue sur /api/recepteur/attente ; comptes rendus : /api/recepteur/etat.
// Télécommande : OK = pause / reprise, gauche / droite = titre précédent / suivant, haut / bas = volume.
import QtQuick 2.5
import QtMultimedia 5.0
import fbx.application 1.0

Application {
    id: appli

    // Le bac à sable de l'appli ne joint pas le réseau de la maison : ses requêtes (ordres, pochettes) passent par le
    // relais de la VM de la Freebox. Le lecteur audio, lui, va chercher la musique directement.
    property string serveur: "http://192.168.1.9:8766"
    property string ident: "freebox-salon"
    property string nomAppareil: "Freebox Player (salon)"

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
    property real debut: 0                 // secondes déjà passées quand le flux a commencé (flux égalisé repris en cours de titre)
    property real dureeConnue: 0           // durée du titre donnée par le serveur (un flux égalisé n'annonce pas la sienne)
    property string eqNom: ""              // préréglage d'égaliseur appliqué par le serveur, vide si aucun
    property real pos: debut * 1000 + lecteur.position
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
            fileFond: "#FFFFFF", fileTexte: "#26303A", actif: "#4F8FE0", actifTexte: "#FFFFFF" }
    })
    property string skinId: "retro-99"
    property var sk: skins[skinId] || skins["retro-99"]

    // polices des skins (libres, licence OFL), embarquées avec l'appli : dossier polices/
    FontLoader { id: pRetro; source: "polices/vt323.ttf" }
    FontLoader { id: pChrome; source: "polices/orbitron.ttf" }
    FontLoader { id: pMono; source: "polices/sharetech.ttf" }
    FontLoader { id: pExo; source: "polices/exo2.ttf" }
    property string pTitre: skinId === "chrome-liquide" ? pChrome.name : (skinId === "platine" ? pExo.name : pRetro.name)
    property string pLcd: skinId === "retro-99" ? pRetro.name : pMono.name
    property real kp: skinId === "retro-99" ? 1.25 : 1.0      // la police pixel du Rétro 99 est petite à corps égal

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

    // ---- ordres du serveur
    function attendre() {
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
            file = c.file || []; rang = c.rang || 0; total = c.total || 0;
            debut = c.debut || 0; dureeConnue = c.duree || 0; eqNom = c.eq || "";
            if ((c.spectre || "") !== cleSpectre) { partition = ""; cleSpectre = c.spectre || ""; essaisSpectre = 0; if (cleSpectre !== "") demanderSpectre(); }
            fini = false; erreur = "";
            lecteur.stop();
            lecteur.source = c.url;
            lecteur.play();
        } else if (c.action === "pause") lecteur.pause();
        else if (c.action === "lecture") lecteur.play();
        else if (c.action === "stop") { lecteur.stop(); titre = ""; artiste = ""; album = ""; pochette = ""; file = []; rang = 0; total = 0; }
        else if (c.action === "volume") { vol = Math.max(0, Math.min(1, c.valeur)); }
        else if (c.action === "file") { file = c.file || []; rang = c.rang || 0; total = c.total || 0; }   // titre ajouté : le son continue
        else if (c.action === "eq") { eqNom = c.nom || ""; }      // réglage changé à chaud par le serveur : seul l'affichage suit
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
            var ici = appli.posVue + Math.min(1500, Date.now() - appli.posVueA);      // position fine, à la dizaine de millisecondes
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
            if (k === Qt.Key_Return || k === Qt.Key_Enter || k === Qt.Key_Select || k === Qt.Key_Space || k === Qt.Key_MediaTogglePlayPause || k === Qt.Key_MediaPlay || k === Qt.Key_MediaPause) {
                if (appli.charge) { if (appli.enLecture) lecteur.pause(); else lecteur.play(); }
            } else if (k === Qt.Key_Right || k === Qt.Key_MediaNext) { if (appli.charge) appli.rendreCompte("suivant"); }
            else if (k === Qt.Key_Left || k === Qt.Key_MediaPrevious) { if (appli.charge) appli.rendreCompte("precedent"); }
            else if (k === Qt.Key_Up) { appli.vol = Math.min(1.0, appli.vol + 0.05); appli.rendreCompte(""); }
            else if (k === Qt.Key_Down) { appli.vol = Math.max(0.0, appli.vol - 0.05); appli.rendreCompte(""); }
            else if (k === Qt.Key_Yellow) { }      // signe de vie envoyé par le serveur : il retient l'écran de veille du Player, rien à faire
            else { console.log("[sonowalk] touche sans effet : " + k); return; }
            event.accepted = true;
        }

        // =================== fenêtre du lecteur ===================
        Rectangle {
            id: fenetre
            x: 50 * u; y: 40 * u; width: 700 * u; height: 600 * u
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
                Text { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: appli.relie ? appli.sk.nom.toUpperCase() : "RECHERCHE DE LA MAISON"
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
                    Text { anchors.right: parent.right; text: appli.charge ? appli.duree(appli.dur) + (appli.eqNom !== "" ? "   EQ " + appli.eqNom.toUpperCase() : "") : ""; color: appli.sk.lcdTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                }

                // titre qui défile
                Item {
                    id: bande
                    x: 222 * u; y: 126 * u; width: parent.width - 244 * u; height: 34 * u; clip: true
                    Text {
                        id: defile
                        text: appli.charge ? (appli.artiste !== "" ? appli.artiste + "  -  " : "") + appli.titre + (appli.album !== "" ? "   (" + appli.album + ")" : "")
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
                Text { x: 222 * u; y: 168 * u; width: parent.width - 244 * u; text: appli.charge ? appli.album : ""; color: appli.sk.lcdTexte; opacity: 0.7; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp; elide: Text.ElideRight }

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
                                    width: 21.5 * u; height: 5.5 * u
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

            // volume
            Item {
                x: 490 * u; y: 430 * u; width: parent.width - 514 * u; height: 50 * u
                Text { text: "VOL  " + Math.round(appli.vol * 100); color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 18 * u * appli.kp; font.bold: true; font.letterSpacing: 2 * u }
                Rectangle { y: 30 * u; width: parent.width; height: 10 * u; radius: 3 * u; color: appli.sk.lcd2; border.width: 1; border.color: appli.sk.sombre
                            Rectangle { x: 1; y: 1; width: (parent.width - 2) * appli.vol; height: parent.height - 2; radius: 3 * u; color: appli.sk.lcdTexte } }
            }

            // mode d'emploi de la télécommande
            Text {
                x: 24 * u; y: 524 * u; width: parent.width - 48 * u; wrapMode: Text.WordWrap
                text: "Télécommande :  OK  pause   ·   gauche / droite  titre précédent / suivant   ·   haut / bas  volume"
                color: appli.sk.titre; opacity: 0.75; font.family: appli.pTitre; font.pixelSize: 17 * u * appli.kp
            }
        }

        // =================== fenêtre de la file d'attente ===================
        Rectangle {
            id: fenFile
            x: 770 * u; y: 40 * u; width: 460 * u; height: 600 * u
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
            Text { x: 26 * u; y: 20 * u; text: "FILE D'ATTENTE"; color: appli.sk.titre; font.family: appli.pTitre; font.pixelSize: 20 * u * appli.kp; font.bold: true; font.letterSpacing: 4 * u }
            Rectangle {
                x: 20 * u; y: 62 * u; width: parent.width - 40 * u; height: parent.height - 86 * u
                radius: Math.min(appli.sk.lcdRayon, 12) * u; color: appli.sk.fileFond; border.width: 2 * u; border.color: appli.sk.sombre; clip: true
                Text { visible: appli.file.length === 0; anchors.centerIn: parent; width: parent.width - 40 * u; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: "Rien en attente.\nLance un titre dans SonoWalk et choisis cet appareil dans Diffuser."; color: appli.sk.fileTexte; opacity: 0.8; font.family: appli.pLcd; font.pixelSize: 20 * u * appli.kp }
                Column {
                    x: 4 * u; y: 8 * u; width: parent.width - 8 * u
                    Repeater {
                        model: appli.file.length
                        Rectangle {
                            property var ligne: appli.file[index]
                            property bool actif: ligne.r === appli.rang
                            width: parent.width; height: 46 * u; color: actif ? appli.sk.actif : "transparent"
                            Text { x: 10 * u; width: 44 * u; anchors.verticalCenter: parent.verticalCenter; text: ligne.r + "."; horizontalAlignment: Text.AlignRight
                                   color: actif ? appli.sk.actifTexte : appli.sk.fileTexte; opacity: actif ? 1 : 0.7; font.family: appli.pLcd; font.pixelSize: 18 * u * appli.kp }
                            Column {
                                x: 64 * u; width: parent.width - 74 * u; anchors.verticalCenter: parent.verticalCenter
                                Text { width: parent.width; text: ligne.t; elide: Text.ElideRight; color: actif ? appli.sk.actifTexte : appli.sk.fileTexte; font.family: appli.pLcd; font.pixelSize: 19 * u * appli.kp; font.bold: actif }
                                Text { width: parent.width; text: ligne.a; elide: Text.ElideRight; color: actif ? appli.sk.actifTexte : appli.sk.fileTexte; opacity: 0.7; font.family: appli.pLcd; font.pixelSize: 14 * u * appli.kp }
                            }
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: { console.log("[sonowalk] récepteur démarré, serveur " + serveur); attendre(); }
}
