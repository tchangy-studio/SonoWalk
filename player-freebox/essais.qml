// SonoWalk sur le Freebox Player — écran d'essai n° 1 (26/11/2026).
// But : savoir si une appli QML fait sortir du son sur les enceintes du Player, et avec quels formats.
// Télécommande : haut / bas pour choisir, OK pour lire ou arrêter, gauche / droite pour le volume.
import QtQuick 2.5
import QtMultimedia 5.0
import fbx.application 1.0

Application {
    id: appli

    property var essais: [
        { nom: "MP3 servi par la maison", detail: "Daft Punk – Get Lucky", url: Qt.resolvedUrl("essai.mp3") },
        { nom: "FLAC servi par la maison", detail: "X Ambassadors – BOOM", url: Qt.resolvedUrl("essai.flac") },
        { nom: "Radio sur internet", detail: "FIP, flux MP3", url: "http://icecast.radiofrance.fr/fip-midfi.mp3" },
        { nom: "MP3 pris directement sur le réseau de la maison", detail: "serveur 192.168.1.20, sans passer par le relais", url: "http://192.168.1.20:8480/essai.mp3" }
    ]
    property int choix: 0
    property int enCours: -1
    property var lignes: []

    function note(texte) {
        var l = lignes.slice(0, 11);
        l.unshift(Qt.formatTime(new Date(), "hh:mm:ss") + "   " + texte);
        lignes = l;
        console.log("[sonowalk] " + texte);
    }
    function duree(ms) {
        var s = Math.floor(ms / 1000);
        return Math.floor(s / 60) + ":" + (s % 60 < 10 ? "0" : "") + (s % 60);
    }
    function lancer(i) {
        lecteur.stop();
        enCours = i;
        note("Lecture demandée : " + essais[i].nom + "  (" + essais[i].url + ")");
        lecteur.source = essais[i].url;
        lecteur.play();
    }
    function arreter() {
        note("Arrêt demandé");
        lecteur.stop();
        enCours = -1;
    }

    Audio {
        id: lecteur
        volume: 0.6
        onStatusChanged: {
            var noms = {};
            noms[Audio.NoMedia] = "aucun média"; noms[Audio.Loading] = "chargement"; noms[Audio.Loaded] = "chargé";
            noms[Audio.Buffering] = "mise en mémoire"; noms[Audio.Stalled] = "en attente de données"; noms[Audio.Buffered] = "prêt";
            noms[Audio.EndOfMedia] = "fin du morceau"; noms[Audio.InvalidMedia] = "média refusé"; noms[Audio.UnknownStatus] = "état inconnu";
            appli.note("État : " + (noms[status] || status));
        }
        onPlaybackStateChanged: appli.note(playbackState === Audio.PlayingState ? "▶ lecture en cours" : (playbackState === Audio.PausedState ? "⏸ pause" : "■ arrêté"))
        onError: appli.note("ERREUR " + error + " : " + errorString)
        onDurationChanged: if (duration > 0) appli.note("Durée annoncée : " + appli.duree(duration))
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#101826" }
            GradientStop { position: 1.0; color: "#05070c" }
        }
    }

    Item {
        id: clavier
        anchors.fill: parent
        focus: true
        Keys.onPressed: {
            if (event.key === Qt.Key_Down) { appli.choix = (appli.choix + 1) % appli.essais.length; event.accepted = true; }
            else if (event.key === Qt.Key_Up) { appli.choix = (appli.choix + appli.essais.length - 1) % appli.essais.length; event.accepted = true; }
            else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Select || event.key === Qt.Key_Space) {
                if (appli.enCours === appli.choix && lecteur.playbackState === Audio.PlayingState) appli.arreter(); else appli.lancer(appli.choix);
                event.accepted = true;
            }
            else if (event.key === Qt.Key_Right) { lecteur.volume = Math.min(1.0, lecteur.volume + 0.1); appli.note("Volume de l'appli : " + Math.round(lecteur.volume * 100) + " %"); event.accepted = true; }
            else if (event.key === Qt.Key_Left) { lecteur.volume = Math.max(0.0, lecteur.volume - 0.1); appli.note("Volume de l'appli : " + Math.round(lecteur.volume * 100) + " %"); event.accepted = true; }
            else appli.note("Touche reçue : code " + event.key);
        }

        Text {
            id: titre
            x: 90; y: 60
            text: "SonoWalk  ·  essai du Player"
            color: "#ffffff"; font.pixelSize: 54; font.bold: true
        }
        Text {
            x: 90; y: 135
            text: "Haut / bas : choisir     OK : lire ou arrêter     Gauche / droite : volume"
            color: "#8fa3bf"; font.pixelSize: 26
        }

        Column {
            x: 90; y: 215; spacing: 14
            Repeater {
                model: appli.essais.length
                Rectangle {
                    width: 900; height: 92; radius: 14
                    color: index === appli.choix ? "#1f6feb" : "#172133"
                    border.width: index === appli.enCours ? 4 : 0; border.color: "#3fe08a"
                    Text { x: 28; y: 12; text: (index + 1) + ".  " + appli.essais[index].nom; color: "#ffffff"; font.pixelSize: 34 }
                    Text { x: 28; y: 54; text: appli.essais[index].detail; color: "#c6d3e6"; font.pixelSize: 24 }
                    Text { anchors.right: parent.right; anchors.rightMargin: 28; anchors.verticalCenter: parent.verticalCenter
                           text: index === appli.enCours ? (lecteur.playbackState === Audio.PlayingState ? "▶ " + appli.duree(lecteur.position) : "…") : ""
                           color: "#3fe08a"; font.pixelSize: 34 }
                }
            }
        }

        Rectangle {
            x: 90; y: 660; width: parent.width - 180; height: parent.height - 720; radius: 14; color: "#0c121d"
            border.width: 1; border.color: "#243349"
            Text { x: 24; y: 14; text: "Ce qui se passe (à me lire ou à photographier)"; color: "#8fa3bf"; font.pixelSize: 24 }
            Text {
                x: 24; y: 56; width: parent.width - 48; height: parent.height - 70; clip: true
                text: appli.lignes.join("\n")
                color: "#e6edf7"; font.pixelSize: 24; lineHeight: 1.15; wrapMode: Text.WrapAnywhere
            }
        }
    }

    Component.onCompleted: note("Appli démarrée. Choisis un essai et appuie sur OK.")
}
