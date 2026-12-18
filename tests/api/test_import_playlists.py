"""Import de playlists : lecture des fichiers et rapprochement strict avec la bibliothèque (sans réseau).
Lancé dans l'image de l'API (tests/lancer.sh)."""
import sys

sys.path.insert(0, "/srv")
from app import import_playlists as ip   # noqa: E402

ok = 0


def verifie(cond, quoi):
    global ok
    assert cond, quoi
    ok += 1


# --- fichiers
m3u = "#EXTM3U\n#EXTINF:215,Daft Punk - One More Time\n/musique/Daft Punk/Discovery/01 - One More Time.flac\n" \
      "D:\\Musique\\Cassius\\1999\\03 - Feeling For You.mp3\n#EXTINF:-1,Radio\nhttp://flux.example/radio\n"
l = ip.lire_fichier(m3u, "ma.m3u")
verifie([(x["artiste"], x["titre"]) for x in l] == [("Daft Punk", "One More Time"), ("Cassius", "Feeling For You"), ("", "Radio")], f"m3u : {l}")
verifie(l[0]["duree"] == 215 and l[1]["album"] == "1999", f"m3u détails : {l[:2]}")

exportify = ('"Track URI","Track Name","Artist Name(s)","Album Name","Duration (ms)"\n'
             '"spotify:track:1","Get Lucky (feat. Pharrell Williams)","Daft Punk, Pharrell Williams","Random Access Memories","369626"\n')
l = ip.lire_fichier(exportify, "exportify.csv")
verifie(l == [{"artiste": "Daft Punk", "titre": "Get Lucky (feat. Pharrell Williams)", "album": "Random Access Memories", "duree": 369}],
        f"csv Exportify : {l}")

tmm = "Track name;Artist name;Album\nDeuxième;Artiste Test;Album Test\n"
l = ip.lire_fichier(tmm, "")
verifie(l and l[0]["titre"] == "Deuxième" and l[0]["artiste"] == "Artiste Test", f"csv point-virgule sans extension : {l}")

xspf = ('<?xml version="1.0"?><playlist xmlns="http://xspf.org/ns/0/"><trackList>'
        '<track><title>Premier</title><creator>Artiste Test</creator><duration>5000</duration></track></trackList></playlist>')
l = ip.lire_fichier(xspf, "a.xspf")
verifie(l == [{"artiste": "Artiste Test", "titre": "Premier", "album": "", "duree": 5}], f"xspf : {l}")

l = ip.lire_fichier("1. Stromae – Alors on danse\nIndochine - J'ai demandé à la lune\n", "liste.txt")
verifie([(x["artiste"], x["titre"]) for x in l] == [("Stromae", "Alors on danse"), ("Indochine", "J'ai demandé à la lune")], f"txt : {l}")

# --- normalisation
verifie(ip.normaliser("Get Lucky (feat. Pharrell Williams) - Radio Edit") == "get lucky", ip.normaliser("Get Lucky (feat. Pharrell Williams) - Radio Edit"))
verifie(ip.normaliser("Bohemian Rhapsody - Remastered 2011") == "bohemian rhapsody", "remaster")
verifie(ip.normaliser("Hey Jude - Live") != ip.normaliser("Hey Jude"), "un live reste un live")
verifie(ip.normaliser("Déjà Vu") == "deja vu", "accents")

# --- rapprochement : pas d'approximation
biblio = [
    {"id": "a", "title": "One More Time", "artist": "Daft Punk", "duration": 320, "album": "Discovery"},
    {"id": "b", "title": "One More Time", "artist": "Britney Spears", "duration": 211},
    {"id": "c", "title": "Get Lucky", "artist": "Daft Punk", "duration": 369},
    {"id": "d", "title": "Get Lucky (Live)", "artist": "Daft Punk", "duration": 600},
    {"id": "e", "title": "Alors on danse", "artist": "Stromae", "duration": 206},
]
chercher = lambda q: biblio
t = lambda a, ti, d=0: {"artiste": a, "titre": ti, "album": "", "duree": d}
verifie((ip.trouver(t("Daft Punk", "One More Time", 320), chercher) or {}).get("id") == "a", "bon artiste")
verifie((ip.trouver(t("Britney Spears", "...One More Time"), chercher) or {}).get("id") is None or
        ip.trouver(t("Britney Spears", "...One More Time"), chercher)["id"] == "b", "jamais l'autre artiste")
verifie((ip.trouver(t("Daft Punk", "Get Lucky (feat. Pharrell Williams) - Radio Edit", 369), chercher) or {}).get("id") == "c", "feat/édition retirés")
verifie(ip.trouver(t("Daft Punk", "Around the World"), chercher) is None, "absent = absent")
verifie(ip.trouver(t("Indochine", "Alors on danse"), chercher) is None, "même titre, autre artiste = absent")
verifie(ip.trouver(t("Daft Punk", "One More Time", 120), chercher) is None, "durée trop différente = autre morceau")
verifie((ip.trouver(t("stromae", "alors on dance"), chercher) or {}).get("id") == "e", "petite faute de frappe acceptée")

# --- liens
verifie(ip._propre_yt("QueenVEVO", "Queen - Don't Stop Me Now (Official Video)") == ("Queen", "Don't Stop Me Now"), "vidéo YouTube")
verifie(ip._propre_yt("Piccologollum", "pink floyd - another brick in the wall", video=True) == ("pink floyd", "another brick in the wall"), "vidéo d'une autre chaîne")
verifie(ip._propre_yt("Queen", "Don't Stop Me Now - Remastered 2011", video=True) == ("Queen", "Don't Stop Me Now - Remastered 2011"), "remaster pas pris pour un artiste")
verifie(ip._propre_yt("Stromae - Topic", "Alors on danse") == ("Stromae", "Alors on danse"), "chaîne Topic")
verifie(ip._propre_yt("Ma chaîne", "Hey Jude (Live) [Clip officiel]") == ("Ma chaîne", "Hey Jude (Live)"), "live gardé, clip retiré")
for lien, attendu in (("https://music.youtube.com/playlist?list=LM", "privés"), ("https://www.youtube.com/watch?v=abc", "non reconnu"),
                      ("https://music.apple.com/fr/playlist/x", "Apple"),
                      ("https://exemple.fr", "non reconnu")):
    try:
        ip.lire_lien(lien)
        verifie(False, lien)
    except ip.ErreurImport as e:
        verifie(attendu in str(e), str(e))
# liens piégés (audit du 18/12) : refusés sans le moindre appel réseau (le test tourne sans réseau)
appels = []
ip._suivre_vrai, ip._suivre = ip._suivre, lambda *a: appels.append(a) or ""
for piege in ("http://127.0.0.1:8080/x?link.deezer.com", "https://127.0.0.1/x?spotify.link", "http://link.deezer.com/s/abc",
              "https://link.deezer.com.evil.fr/s/abc", "https://user@link.deezer.com/s/abc", "https://link.deezer.com:8443/s/abc",
              "https://10.0.0.1/playlist/1?deezer.com/playlist/1", "https://open.spotify.com.evil.fr/playlist/abc",
              "file:///etc/passwd#deezer", "https://evil.fr/?list=PL123&youtube"):
    try:
        ip.lire_lien(piege)
        verifie(False, f"lien piégé accepté : {piege}")
    except ip.ErreurImport:
        verifie(True, piege)
verifie(appels == [], f"aucun lien suivi : {appels}")
ip._suivre = ip._suivre_vrai
verifie(ip._hote("https://Link.Deezer.com/s/x") == "link.deezer.com" and ip._hote("http://link.deezer.com/s/x") == "", "hôte")
h = ip._Redirections(ip.COURTS_DEEZER | ip.SITES_DEEZER)
try:
    h.redirect_request(None, None, 302, "", {}, "http://10.0.0.1/admin")
    verifie(False, "redirection vers la maison acceptée")
except ip.ErreurImport:
    verifie(True, "redirection refusée")
if not ip.spotify_configure():
    try:
        ip.lire_lien("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")
        verifie(False, "spotify sans clé")
    except ip.ErreurImport as e:
        verifie("CSV" in str(e), str(e))

print(f"import de playlists : {ok} vérifications OK")
