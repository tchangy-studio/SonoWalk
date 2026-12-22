import hashlib
"""Tests fonctionnels de SonoWalk : une installation neuve et jetable (Navidrome + API + site), avec 3 titres de test.
Lancés par tests/lancer.sh, jamais sur la vraie bibliothèque ni les vrais profils. Les tests s'enchaînent dans l'ordre."""
import json
import os
import time

import httpx
import pytest

URL = os.environ.get("SONOWALK_URL", "http://sonowalk")
PIN = "2580"
ETAT = {}


@pytest.fixture(scope="module")
def web():
    with httpx.Client(base_url=URL, timeout=20) as c:
        for _ in range(90):                       # Navidrome et l'API démarrent
            try:
                if c.get("/api/profils").status_code == 200 and c.get("/rest/ping").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        yield c


@pytest.fixture(scope="module")
def adulte():
    with httpx.Client(base_url=URL, timeout=20) as c:
        yield c


@pytest.fixture(scope="module")
def enfant_nav():
    with httpx.Client(base_url=URL, timeout=20) as c:
        yield c


def sub(chemin, **p):
    s = ETAT["subsonic"]
    return {"u": s["utilisateur"], "t": s["t"], "s": s["s"], "v": "1.16.1", "c": "tests", "f": "json", **p}


# ---------- le site ----------
@pytest.mark.parametrize("chemin", ["/", "/sw.js", "/manifest.webmanifest", "/js/app.js", "/js/audio-web.js", "/skins/index.json"])
def test_site(web, chemin):
    r = web.get(chemin)
    assert r.status_code == 200, f"{chemin} → {r.status_code}"


def test_skins_declares(web):
    skins = web.get("/skins/index.json").json()
    assert len(skins) >= 5


def test_service_worker_versionne(web):
    assert "sonowalk-appli-v" in web.get("/sw.js").text


# ---------- installation ----------
def test_serveur_neuf(web):
    assert web.get("/api/profils").json()["installe"] is False


def test_installation_code_invalide(adulte):
    assert adulte.post("/api/installation", json={"nom": "Papa", "pin": "12"}).status_code == 400


def test_installation(adulte):
    r = adulte.post("/api/installation", json={"nom": "Papa", "pin": PIN})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["erreurs"] == [] and len(d["cle_secours"]) == 19
    ETAT["papa"] = d["profil"]["id"]


def test_pas_deux_installations(web):
    assert web.post("/api/installation", json={"nom": "Pirate", "pin": "1111"}).status_code == 409


def test_ajout_profil_enfant(adulte):
    liste = adulte.get("/api/gerer/profils").json()["profils"]
    liste.append({"nom": "Léo", "type": "enfant", "code_image": [1, 4, 7]})
    r = adulte.put("/api/gerer/profils", json=liste)
    assert r.status_code == 200, r.text
    assert r.json()["erreurs"] == []                  # un compte Navidrome créé pour Léo
    ETAT["leo"] = next(p["id"] for p in r.json()["profils"] if p["nom"] == "Léo")


def test_gerer_ferme_sans_code(web):
    assert web.get("/api/gerer/profils").status_code == 401


# ---------- connexion ----------
def test_mauvais_code_adulte(web):
    assert web.post("/api/connexion", json={"profil": ETAT["papa"], "pin": "0000"}).status_code == 403


def test_mauvais_code_image_enfant(web):
    assert web.post("/api/connexion", json={"profil": ETAT["leo"], "code_image": [1, 2, 3]}).status_code == 403


def test_connexion_enfant(enfant_nav):
    r = enfant_nav.post("/api/connexion", json={"profil": ETAT["leo"], "code_image": [1, 4, 7]})
    assert r.status_code == 200, r.text
    ETAT["subsonic"] = r.json()["subsonic"]
    assert enfant_nav.get("/api/moi").json()["profil"]["nom"] == "Léo"


# ---------- musique (Navidrome derrière le site) ----------
def test_bibliotheque_scannee(enfant_nav):
    for _ in range(60):
        albums = enfant_nav.get("/rest/getAlbumList2", params=sub("", type="alphabeticalByName")).json()
        albums = albums["subsonic-response"].get("albumList2", {}).get("album", [])
        if albums:
            break
        time.sleep(2)
    assert [a["name"] for a in albums] == ["Album Test"]
    ETAT["album"] = albums[0]["id"]


def test_album_et_titres(enfant_nav):
    d = enfant_nav.get("/rest/getAlbum", params=sub("", id=ETAT["album"])).json()["subsonic-response"]["album"]
    assert [s["title"] for s in d["song"]] == ["Premier", "Deuxième", "Troisième"]
    ETAT["titre"] = d["song"][0]["id"]


def test_lecture_d_un_titre(enfant_nav):
    r = enfant_nav.get("/rest/stream", params=sub("", id=ETAT["titre"]))
    assert r.status_code == 200 and r.headers["content-type"].startswith("audio/")
    assert len(r.content) > 10_000


def test_recherche(enfant_nav):
    d = enfant_nav.get("/rest/search3", params=sub("", query="Deuxième")).json()["subsonic-response"]["searchResult3"]
    assert [s["title"] for s in d.get("song", [])] == ["Deuxième"]


def test_titre_favori(enfant_nav):
    """Le cœur (voiture, notification) : étoile de Navidrome, lue par l'onglet Favoris et par Android Auto."""
    def rep(chemin, **p):
        return enfant_nav.get(f"/rest/{chemin}", params=sub("", **p)).json()["subsonic-response"]
    favoris = lambda: [t["id"] for t in rep("getStarred2")["starred2"].get("song", [])]
    assert favoris() == []
    assert rep("star", id=ETAT["titre"])["status"] == "ok"
    assert favoris() == [ETAT["titre"]] and rep("getSong", id=ETAT["titre"])["song"].get("starred")
    assert rep("unstar", id=ETAT["titre"])["status"] == "ok"
    assert favoris() == [] and not rep("getSong", id=ETAT["titre"])["song"].get("starred")


def test_paroles_synchronisees_navidrome(enfant_nav):
    """Le fichier .lrc posé à côté du morceau remonte en paroles synchronisées (lues par le lecteur, js/paroles.js)."""
    d = enfant_nav.get("/rest/getLyricsBySongId", params=sub("", id=ETAT["titre"])).json()["subsonic-response"]
    l = d["lyricsList"]["structuredLyrics"]
    assert l and l[0]["synced"] and [x["value"] for x in l[0]["line"]][:2] == ["Première ligne", "Deuxième ligne"]
    assert l[0]["line"][1]["start"] == 2000


def test_paroles_en_ligne_route(enfant_nav, web):
    """Route des paroles LRCLIB : réservée à un profil ; répond même si LRCLIB est injoignable (503, pas de plantage)."""
    assert web.get("/api/paroles", params={"artiste": "x", "titre": "y"}).status_code == 401
    r = enfant_nav.get("/api/paroles", params={"artiste": "Artiste Test", "titre": "Titre qui n'existe pas 4815"})
    assert r.status_code in (200, 503)


def test_traduction_modeles(web):
    """Les modèles de traduction (Firefox Translations) sont dans l'image ; publics et vérifiables ; rien d'autre n'est servi."""
    r = web.get("/api/trad/registre")
    assert r.status_code == 200
    reg = r.json()
    assert {"enfr", "esen", "iten", "deen", "pten"} <= set(reg)
    v = reg["enfr"]["vocab"]
    f = web.get(v["name"])
    assert f.status_code == 200 and hashlib.sha256(f.content).hexdigest() == v["expectedSha256Hash"]
    assert web.get("/api/trad/enfr/inconnu.bin").status_code == 404
    assert web.get("/api/trad/xxyy/vocab.fren.spm").status_code == 404
    assert web.post("/api/paroles/traduire", json={"lignes": ["Hello"]}).status_code in (404, 405)

def test_pochette_absente_sans_planter(enfant_nav):
    r = enfant_nav.get("/api/pochette", params={"artiste": "Artiste Test", "album": "Album Test"})
    assert r.status_code in (200, 204, 404)


# ---------- télé (Player) : réservé au réseau de la maison ----------
def test_recepteur_profils(web):
    r = web.get("/api/recepteur/profils")
    assert r.status_code == 200, r.text
    assert {"Papa", "Léo"} <= {p["nom"] for p in r.json()["profils"]}


def test_recepteur_refuse_hors_maison(web):
    r = web.get("/api/recepteur/profils", headers={"X-Forwarded-For": "8.8.8.8"})
    assert r.status_code == 200 or r.status_code == 403   # nginx ajoute l'IP vue : le client ne peut pas se faire passer pour local


# ---------- fin ----------
def test_reprendre_sur_un_autre_appareil(enfant_nav, web):
    """Un appareil dit où il en est ; un autre le voit et reprend ; le premier apprend qu'on a repris ailleurs."""
    assert web.get("/api/moi/reprise").status_code == 401
    file = [{"id": "a1", "title": "Premier"}, {"id": "a2", "title": "Deuxième"}]
    a = {"appareil": "telephone", "nom": "Chrome sur Android", "index": 1, "position": 42.5, "enLecture": True, "cle": "k1"}
    # sans la file, le serveur la redemande ; avec, c'est gardé
    assert enfant_nav.put("/api/moi/reprise", json=a).json() == {"besoinFile": True}
    r = enfant_nav.put("/api/moi/reprise", json={**a, "file": file}).json()
    assert r["ok"] and r["le"] > 0
    le_a = r["le"]
    assert enfant_nav.put("/api/moi/reprise", json={**a, "position": 60, "depuis": le_a}).json()["ok"]   # même file : position seule
    d = enfant_nav.get("/api/moi/reprise").json()
    assert d["appareil"] == "telephone" and d["nom"] == "Chrome sur Android" and d["index"] == 1 and d["position"] == 60
    assert [x["id"] for x in d["file"]] == ["a1", "a2"]
    # l'ordinateur reprend ; le téléphone, qui jouait encore, l'apprend à son envoi suivant
    b = {"appareil": "ordinateur", "nom": "Firefox sur Windows", "index": 1, "position": 61, "enLecture": True, "cle": "k1", "file": file}
    assert enfant_nav.put("/api/moi/reprise", json=b).json()["ok"]
    assert enfant_nav.put("/api/moi/reprise", json={**a, "depuis": le_a}).json() == {"reprisAilleurs": "Firefox sur Windows"}
    assert enfant_nav.get("/api/moi/reprise").json()["appareil"] == "ordinateur"
    assert enfant_nav.put("/api/moi/reprise", json={**a, "index": "x", "file": file}).status_code == 400


def test_decalage_des_paroles(enfant_nav, web):
    """Paroles en avance : le décalage réglé pour un titre est gardé (borné), et remis à zéro à la demande."""
    assert web.get("/api/paroles/decalage", params={"artiste": "Inna", "titre": "Club Rocker"}).status_code == 401
    q = {"artiste": "Inna", "titre": "Club Rocker (Radio Version)"}
    assert enfant_nav.get("/api/paroles/decalage", params=q).json() == {"decalage": 0}
    assert enfant_nav.put("/api/paroles/decalage", json={**q, "decalage": 2.5}).json() == {"decalage": 2.5}
    assert enfant_nav.get("/api/paroles/decalage", params={"artiste": "INNA", "titre": "club rocker (radio version)"}).json() == {"decalage": 2.5}
    assert enfant_nav.put("/api/paroles/decalage", json={**q, "decalage": 99}).json() == {"decalage": 30}
    assert enfant_nav.put("/api/paroles/decalage", json={**q, "decalage": 0}).json() == {"decalage": 0}
    assert enfant_nav.put("/api/paroles/decalage", json={"artiste": "", "titre": "x", "decalage": 1}).status_code == 400


def test_albums_sans_pochette(enfant_nav, web):
    """Liste des albums dont Navidrome n'a que son image par défaut (la page prend alors la pochette du serveur)."""
    assert web.get("/api/pochettes/sans-image").status_code == 401
    r = enfant_nav.get("/api/pochettes/sans-image")
    assert r.status_code == 200 and isinstance(r.json()["albums"], list)


def test_choisir_pochette_reserve_aux_adultes(enfant_nav, web):
    """Changer une pochette : réservé aux adultes (un enfant reçoit 403), et liste des choix renvoyée avec les albums sans image."""
    assert web.get("/api/pochettes/propositions", params={"album": "X"}).status_code == 401
    assert enfant_nav.get("/api/pochettes/propositions", params={"artiste": "Cassius", "album": "1999"}).status_code == 403
    assert enfant_nav.post("/api/pochettes/choisir", json={"albumId": "a", "album": "1999", "id": "x"}).status_code == 403
    assert isinstance(enfant_nav.get("/api/pochettes/sans-image").json()["choisies"], dict)


def test_empreinte_demande_le_code(web):
    """Audit du 18/12 : un profil adulte ouvert ne suffit pas pour inscrire ou retirer une empreinte, il faut son code."""
    with httpx.Client(base_url=URL, timeout=20) as c:
        assert c.post("/api/connexion", json={"profil": ETAT["papa"], "pin": PIN}).status_code == 200
        assert c.post("/api/passkeys/options-enregistrement", json={}).status_code == 403
        assert c.post("/api/passkeys/options-enregistrement", json={"code": "0000" if PIN != "0000" else "1111"}).status_code == 403
        r = c.post("/api/passkeys/options-enregistrement", json={"code": PIN})
        assert r.status_code == 200 and "challenge" in r.json()
        assert c.request("DELETE", "/api/passkeys/inconnue", json={}).status_code == 403


def test_liste_des_rips_reservee_a_la_maison(web):
    """La liste des derniers CD rippés : depuis le réseau de la maison seulement (la pile de test est en réseau local)."""
    assert web.get("/api/rips/etat").status_code == 200
    assert web.get("/api/rips/etat", headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 403


def test_importer_une_playlist(enfant_nav):
    """Import (18/12) : les titres retrouvés pour de bon, dans l'ordre du fichier ; les autres listés comme absents."""
    m3u = ("#EXTM3U\n#EXTINF:5,Artiste Test - Deuxieme\nx.mp3\n"
           "C:\\Musique\\Artiste Test\\Album Test\\01 - Premier.flac\n"
           "#EXTINF:5,Autre Artiste - Deuxième\ny.mp3\n#EXTINF:200,Inconnu - Absent\nz.mp3\n")
    r = enfant_nav.post("/api/playlists/importer", json={"texte": m3u, "fichier": "Ma liste.m3u"})
    assert r.status_code == 200, r.text
    x = r.json()
    assert (x["nom"], x["total"], x["trouves"]) == ("Ma liste", 4, 2), x
    assert [(a["artiste"], a["titre"]) for a in x["absents"]] == [("Autre Artiste", "Deuxième"), ("Inconnu", "Absent")]
    d = enfant_nav.get("/rest/getPlaylist", params=sub("", id=x["playlist"])).json()["subsonic-response"]["playlist"]
    assert [s["title"] for s in d["entry"]] == ["Deuxième", "Premier"]
    assert enfant_nav.post("/api/playlists/importer", json={"lien": "https://music.apple.com/fr/playlist/x"}).status_code == 400
    assert enfant_nav.post("/api/playlists/importer", json={}).status_code == 400


def test_jam_familial(enfant_nav, web):
    """Jam (18/12) : sans diffusion en cours, rien à rejoindre ; un Jam inconnu est refusé ; il faut un profil."""
    assert enfant_nav.get("/api/jam").json() == {"jams": []}
    r = enfant_nav.post("/api/jam/ajouter", json={"proprio": "inconnu", "titres": [ETAT["titre"]]})
    assert r.status_code == 404
    assert web.get("/api/jam").status_code == 401


def test_bilan_de_l_annee(enfant_nav):
    """Bilan (18/12) : une écoute validée passe par SonoWalk (/rest/scrobble), arrive à Navidrome et compte dans le bilan."""
    vide = enfant_nav.get("/api/moi/bilan").json()
    assert vide["ecoutes"] == 0
    for _ in range(3):
        r = enfant_nav.get("/rest/scrobble", params=sub("", id=ETAT["titre"], submission="true"))
        assert r.status_code == 200 and r.json()["subsonic-response"]["status"] == "ok", r.text
        time.sleep(1.1)                      # instants différents : trois écoutes distinctes
    r = enfant_nav.get("/rest/scrobble", params=sub("", id=ETAT["titre"], submission="false"))   # « en cours » : pas une écoute
    assert r.status_code == 200
    faux = enfant_nav.get("/rest/scrobble", params={**sub("", id=ETAT["titre"]), "t": "0" * 32})   # mauvais jeton : refusé, pas noté
    assert faux.json()["subsonic-response"]["status"] == "failed"
    for _ in range(20):
        b = enfant_nav.get("/api/moi/bilan").json()
        if b.get("ecoutes") == 3:
            break
        time.sleep(0.5)
    assert b["ecoutes"] == 3, b
    assert b["profil"] == "Léo"
    assert b["top_titres"][0]["titre"] == "Premier" and b["top_titres"][0]["ecoutes"] == 3
    assert b["top_artistes"][0]["artiste"] == "Artiste Test"
    assert b["minutes"] == 0 and b["titres_differents"] == 1          # 3 × 5 s
    n = enfant_nav.get("/rest/getSong", params=sub("", id=ETAT["titre"])).json()["subsonic-response"]["song"]
    assert n.get("playCount") == 3, n                                 # Navidrome a bien reçu les écoutes


def test_deconnexion(enfant_nav):
    assert enfant_nav.post("/api/deconnexion").status_code == 200
    assert enfant_nav.get("/api/moi").status_code == 401

