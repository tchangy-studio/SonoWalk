"""Usage : ranger_mb.py "<dossier source sous /musique>" <mbid de l'édition> [recherche "artiste|titre"]
Sans mbid ("-"), liste les éditions MusicBrainz qui correspondent à la recherche et au nombre de pistes."""
import json, sys, urllib.request, urllib.parse
from pathlib import Path
from mutagen.flac import FLAC
H = {"User-Agent": "SonoWalk/1 (tchangystudio@gmail.com)"}
def q(path, **p):
    import time
    p["fmt"] = "json"
    for essai in range(6):
        time.sleep(1.5 + 4 * essai)
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(
                "https://musicbrainz.org/ws/2/" + path + "?" + urllib.parse.urlencode(p), headers=H), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code != 503 or essai == 5:
                raise
import urllib.error
src = Path(sys.argv[1]); rid = sys.argv[2]
flacs = sorted(src.glob("*.flac"))
if rid == "-":
    art, tit = sys.argv[3].split("|")
    print("durées :", [round(FLAC(f).info.length) for f in flacs])
    for x in q("release/", query=f'release:"{tit}" AND artist:"{art}"', limit=25)["releases"]:
        if x.get("track-count", 99) > 4:
            continue
        r = q("release/" + x["id"], inc="recordings")
        print(x["id"], x.get("date"), x.get("country"), x.get("barcode"),
              [(t["title"], round((t.get("length") or 0) / 1000)) for t in r["media"][0]["tracks"]])
    sys.exit()
rel = q("release/" + rid, inc="recordings artist-credits")
credit = lambda ac: "".join(a["name"] + a.get("joinphrase", "") for a in ac or [])
aa = credit(rel["artist-credit"]); annee = (rel.get("date") or "")[:4]
pistes = rel["media"][0]["tracks"]
assert len(flacs) == len(pistes)
for f, t in zip(flacs, pistes):
    m = FLAC(f)
    m["title"] = t["title"]; m["artist"] = credit(t.get("artist-credit")) or aa; m["albumartist"] = aa
    m["album"] = rel["title"]; m["musicbrainz_albumid"] = rid; m["musicbrainz_trackid"] = t["recording"]["id"]
    m["tracknumber"] = str(t["position"]); m["tracktotal"] = str(len(flacs))
    if annee: m["date"] = annee
    m.save()
    f.rename(f.with_name(f"{int(t['position']):02d} - {t['title'].replace('/', '_')}.flac"))
for j in src.glob("*.log"):
    j.rename(j.with_name(rel["title"].replace("/", "_") + ".log"))
(src / "folder.jpg").unlink(missing_ok=True)
try:
    (src / "folder.jpg").write_bytes(urllib.request.urlopen(urllib.request.Request(
        f"https://coverartarchive.org/release/{rid}/front-500", headers=H), timeout=30).read())
except Exception as e:
    print("pas de pochette :", e)
dst = Path("/musique") / aa.replace("/", "_") / rel["title"].replace("/", "_")
dst.parent.mkdir(parents=True, exist_ok=True)
src.rename(dst)
try: src.parent.rmdir()
except OSError: pass
e = Path("/data/rips_etat.json"); d = json.loads(e.read_text())
d[src.name] = {"titre": f"{aa} — {rel['title']}", "message": f"rangé à la main dans {aa}/{rel['title']} ({len(flacs)} titres)",
               "le": int(__import__("time").time())}
e.write_text(json.dumps(d, ensure_ascii=False, indent=1))
print("rangé :", dst, sorted(p.name for p in dst.iterdir()))
