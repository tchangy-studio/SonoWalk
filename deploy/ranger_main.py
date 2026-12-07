"""Usage : ranger_main.py "<dossier sous /musique>" "Artiste" "Album" annee "<mbid pochette ou ->" "Titre 1" "Titre 2" ...
Range à la main un CD que MusicBrainz ne connaît pas (single 2 titres FR par ex.) ; pochette prise sur une autre édition."""
import json, sys, time, urllib.request
from pathlib import Path
from mutagen.flac import FLAC
H = {"User-Agent": "SonoWalk/1 (tchangystudio@gmail.com)"}
src = Path(sys.argv[1]); art, alb, annee, poch = sys.argv[2:6]; titres = sys.argv[6:]
flacs = sorted(src.glob("*.flac"))
assert len(flacs) == len(titres), (len(flacs), len(titres))
for i, (f, t) in enumerate(zip(flacs, titres), 1):
    m = FLAC(f)
    for k in ("musicbrainz_albumid", "musicbrainz_trackid"):
        m.pop(k, None)
    m["title"] = t; m["artist"] = m["albumartist"] = art; m["album"] = alb
    m["date"] = annee; m["tracknumber"] = str(i); m["tracktotal"] = str(len(titres))
    m.save()
    f.rename(f.with_name(f"{i:02d} - {t.replace('/', '_')}.flac"))
for j in src.glob("*.log"):
    j.rename(j.with_name(alb.replace("/", "_") + ".log"))
if poch != "-":
    (src / "folder.jpg").unlink(missing_ok=True)
    for essai in range(3):
        try:
            (src / "folder.jpg").write_bytes(urllib.request.urlopen(urllib.request.Request(
                f"https://coverartarchive.org/release/{poch}/front-500", headers=H), timeout=30).read()); break
        except Exception as e:
            print("pochette :", e); time.sleep(3)
dst = Path("/musique") / art.replace("/", "_") / alb.replace("/", "_")
dst.parent.mkdir(parents=True, exist_ok=True)
src.rename(dst)
try: src.parent.rmdir()
except OSError: pass
e = Path("/data/rips_etat.json"); d = json.loads(e.read_text())
d[src.name] = {"titre": f"{art} — {alb}", "message": f"rangé à la main dans {art}/{alb} ({len(titres)} titres)", "le": int(time.time())}
e.write_text(json.dumps(d, ensure_ascii=False, indent=1))
print(sorted(p.name for p in dst.iterdir()))
