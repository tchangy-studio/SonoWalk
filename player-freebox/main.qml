// SonoWalk sur le Freebox Player — récepteur (27/11/2026).
// L'appli ne choisit pas la musique : elle joue ce que SonoWalk lui envoie (bouton « Diffuser » du téléphone)
// et sort le son sur les enceintes du Player. Elle vient chercher ses ordres sur le serveur de la maison
// (attente longue sur /api/recepteur/attente) et lui rend compte de ce qu'elle joue (/api/recepteur/etat).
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
    property bool relie: false
    property bool fini: false
    property string erreur: ""
    property var enAttente: null
    property bool enLecture: lecteur.playbackState === Audio.PlayingState
    property bool charge: titre !== ""

    function duree(ms) {
        if (!(ms > 0)) return "0:00";
        var s = Math.floor(ms / 1000);
        return Math.floor(s / 60) + ":" + (s % 60 < 10 ? "0" : "") + (s % 60);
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
            n = c.n; titre = c.titre || "Sans titre"; artiste = c.artiste || ""; album = c.album || ""; pochette = (c.pochette || "").replace(/^http:\/\/[^\/]+/, serveur);
            fini = false; erreur = "";
            lecteur.stop();
            lecteur.source = c.url;
            lecteur.play();
        } else if (c.action === "pause") lecteur.pause();
        else if (c.action === "lecture") lecteur.play();
        else if (c.action === "stop") { lecteur.stop(); titre = ""; artiste = ""; album = ""; pochette = ""; }
        else if (c.action === "volume") { lecteur.volume = c.valeur; voirVolume.restart(); }
        else if (c.action === "aller") lecteur.seek(c.valeur * 1000);
        rendreCompte("");
    }

    function rendreCompte(touche) {
        var x = new XMLHttpRequest();
        x.open("POST", serveur + "/api/recepteur/etat");
        x.setRequestHeader("Content-Type", "application/json");
        x.send(JSON.stringify({
            id: ident, n: n, touche: touche,
            etat: lecteur.playbackState === Audio.PlayingState ? "lecture" : (lecteur.playbackState === Audio.PausedState ? "pause" : "arret"),
            position: lecteur.position / 1000, duree: lecteur.duration / 1000, volume: lecteur.volume, fini: fini, erreur: erreur
        }));
    }

    Timer { id: relance; interval: 3000; onTriggered: appli.attendre() }
    // attente restée sans réponse (serveur redémarré, réseau coupé) : on l'abandonne et on recommence
    Timer {
        id: garde; interval: 40000
        onTriggered: { var x = appli.enAttente; appli.enAttente = null; if (x) x.abort(); appli.relie = false; appli.attendre(); }
    }
    Timer { interval: 2000; running: true; repeat: true; onTriggered: if (appli.charge) appli.rendreCompte("") }
    Timer { id: voirVolume; interval: 2500 }

    Audio {
        id: lecteur
        volume: 0.7
        onStatusChanged: {
            if (status === Audio.EndOfMedia) { appli.fini = true; appli.rendreCompte(""); }
        }
        onError: { appli.erreur = errorString || ("erreur " + error); console.log("[sonowalk] ERREUR " + appli.erreur); appli.rendreCompte(""); }
        onPlaybackStateChanged: appli.rendreCompte("")
    }

    // ---- écran
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#13233f" }
            GradientStop { position: 1.0; color: "#05070c" }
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
            else if (k === Qt.Key_Up) { lecteur.volume = Math.min(1.0, lecteur.volume + 0.05); voirVolume.restart(); appli.rendreCompte(""); }
            else if (k === Qt.Key_Down) { lecteur.volume = Math.max(0.0, lecteur.volume - 0.05); voirVolume.restart(); appli.rendreCompte(""); }
            else return;
            event.accepted = true;
        }

        // marque, en haut à gauche
        Text { x: 70 * u; y: 44 * u; text: "SonoWalk"; color: "#ffffff"; font.pixelSize: 34 * u; font.bold: true }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 70 * u; y: 54 * u; spacing: 10 * u
            Rectangle { width: 12 * u; height: 12 * u; radius: 6 * u; color: appli.relie ? "#3fe08a" : "#f0a030"; anchors.verticalCenter: parent.verticalCenter }
            Text { text: appli.relie ? "Relié à la maison" : "Recherche du serveur de la maison…"; color: "#9fb2cc"; font.pixelSize: 20 * u }
        }

        // rien en lecture : mode d'emploi
        Column {
            visible: !appli.charge
            anchors.centerIn: parent; spacing: 22 * u; width: 900 * u
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Prêt à jouer sur les enceintes du Player"; color: "#ffffff"; font.pixelSize: 46 * u; font.bold: true; wrapMode: Text.WordWrap }
            Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; color: "#c6d3e6"; font.pixelSize: 28 * u; wrapMode: Text.WordWrap; lineHeight: 1.25
                   text: "Sur ton téléphone, ouvre SonoWalk, lance un titre,\npuis touche Diffuser et choisis « " + appli.nomAppareil + " »." }
        }

        // en lecture
        Item {
            visible: appli.charge
            x: 70 * u; y: 130 * u; width: parent.width - 140 * u; height: 470 * u

            Rectangle {
                id: cadre
                width: 400 * u; height: 400 * u; radius: 18 * u; color: "#172133"; clip: true
                Text { anchors.centerIn: parent; text: appli.titre.charAt(0).toUpperCase(); color: "#2f4366"; font.pixelSize: 200 * u; font.bold: true; visible: image.status !== Image.Ready }
                Image { id: image; anchors.fill: parent; source: appli.pochette; asynchronous: true; fillMode: Image.PreserveAspectCrop; sourceSize.width: 600; sourceSize.height: 600 }
            }

            Column {
                x: 450 * u; y: 20 * u; width: parent.width - 450 * u; spacing: 10 * u
                Text { text: appli.erreur !== "" ? "LECTURE IMPOSSIBLE" : (appli.enLecture ? "EN LECTURE" : "EN PAUSE"); color: appli.erreur !== "" ? "#ff7b6b" : (appli.enLecture ? "#3fe08a" : "#f0c040"); font.pixelSize: 22 * u; font.bold: true }
                Text { width: parent.width; text: appli.titre; color: "#ffffff"; font.pixelSize: 52 * u; font.bold: true; wrapMode: Text.WordWrap; maximumLineCount: 3; elide: Text.ElideRight }
                Text { width: parent.width; text: appli.artiste; color: "#dbe6f5"; font.pixelSize: 34 * u; elide: Text.ElideRight }
                Text { width: parent.width; text: appli.album; color: "#8fa3bf"; font.pixelSize: 26 * u; elide: Text.ElideRight }
            }

            // avancement
            Item {
                x: 450 * u; y: 340 * u; width: parent.width - 450 * u; height: 60 * u
                Rectangle { id: fond; width: parent.width; height: 8 * u; radius: 4 * u; color: "#22314a" }
                Rectangle { height: 8 * u; radius: 4 * u; color: "#4aa3ff"; width: lecteur.duration > 0 ? fond.width * Math.min(1, lecteur.position / lecteur.duration) : 0 }
                Text { y: 20 * u; text: appli.duree(lecteur.position); color: "#c6d3e6"; font.pixelSize: 24 * u }
                Text { y: 20 * u; anchors.right: parent.right; text: appli.duree(lecteur.duration); color: "#c6d3e6"; font.pixelSize: 24 * u }
            }
        }

        // volume, affiché quelques secondes quand il change
        Rectangle {
            visible: voirVolume.running
            anchors.horizontalCenter: parent.horizontalCenter; y: parent.height - 190 * u
            width: 520 * u; height: 64 * u; radius: 14 * u; color: "#0c121d"; border.width: 1; border.color: "#243349"
            Text { x: 22 * u; anchors.verticalCenter: parent.verticalCenter; text: "Volume"; color: "#c6d3e6"; font.pixelSize: 24 * u }
            Rectangle { x: 130 * u; anchors.verticalCenter: parent.verticalCenter; width: 300 * u; height: 10 * u; radius: 5 * u; color: "#22314a"
                Rectangle { width: parent.width * lecteur.volume; height: parent.height; radius: parent.radius; color: "#4aa3ff" } }
            Text { anchors.right: parent.right; anchors.rightMargin: 22 * u; anchors.verticalCenter: parent.verticalCenter; text: Math.round(lecteur.volume * 100) + " %"; color: "#ffffff"; font.pixelSize: 24 * u }
        }

        Text {
            anchors.horizontalCenter: parent.horizontalCenter; y: parent.height - 84 * u
            text: "OK : pause     Gauche / droite : titre précédent / suivant     Haut / bas : volume"
            color: "#7f93b0"; font.pixelSize: 22 * u
        }
    }

    Component.onCompleted: { console.log("[sonowalk] récepteur démarré, serveur " + serveur); attendre(); }
}
