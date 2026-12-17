"""Traduction des paroles en français, 100 % locale (modèle Argos/OPUS-MT EN→FR, moteur CTranslate2, sur le CPU).
Modèle Argos Translate 1.9, embarqué dans l'image de l'API (Dockerfile, empreinte vérifiée) : SonoWalk se suffit
à lui-même, rien ne dépend d'un autre serveur. Aucune donnée ne sort de la maison.
Une ligne = une phrase traduite à part, pour que la traduction reste en face de sa ligne. Cache : /data/paroles-fr/."""
import hashlib
import re
import json
import os
import threading
from pathlib import Path

DATA = Path(os.environ.get("SONOWALK_DATA", "/data"))
MODELE = Path(os.environ.get("SONOWALK_MODELE_TRAD", "/srv/modele-en-fr"))
CACHE = DATA / "paroles-fr"
_verrou = threading.Lock()
_tr = _sp = None


class Indisponible(Exception):
    pass


def disponible() -> bool:
    return (MODELE / "model" / "model.bin").exists() and (MODELE / "sentencepiece.model").exists()


def _charger():
    global _tr, _sp
    if _tr is None:
        if not disponible():
            raise Indisponible("Traduction non installée sur le serveur.")
        import ctranslate2
        import sentencepiece
        _tr = ctranslate2.Translator(str(MODELE / "model"), device="cpu", inter_threads=1, intra_threads=2)
        _sp = sentencepiece.SentencePieceProcessor(model_file=str(MODELE / "sentencepiece.model"))


# Anglais parlé des chansons (« provokin' », « wanna », « 'til ») → anglais standard, sinon le modèle invente des mots.
_ORAL = [
    (r"\b(\w+)in['’](?=\W|$)", r"\1ing"),           # provokin' → provoking, goin' → going
    (r"\bwan['’]", "want to"), (r"\bwanna\b", "want to"), (r"\bgonna\b", "going to"), (r"\bgotta\b", "have to"),
    (r"\bgimme\b", "give me"), (r"\blemme\b", "let me"), (r"\bkinda\b", "kind of"), (r"\boutta\b", "out of"),
    (r"\bain['’]t\b", "is not"), (r"['’]til\b", "until"), (r"['’]cause\b", "because"), (r"\bcuz\b", "because"),
    (r"['’]em\b", "them"), (r"\by['’]all\b", "you all"), (r"\bya\b", "you"), (r"\bnothin\b", "nothing"),
    (r"\bhoes\b", "women"),
]


def _standard(ligne: str) -> str:
    for motif, rempl in _ORAL:
        ligne = re.sub(motif, rempl, ligne, flags=re.I)
    return ligne


def traduire(lignes: list[str]) -> list[str]:
    lignes = [str(x or "")[:300] for x in lignes[:300]]
    cle = hashlib.sha1(("v3\n" + "\n".join(lignes)).encode()).hexdigest()
    f = CACHE / f"{cle}.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    with _verrou:                                  # un modèle chargé une fois, une traduction à la fois
        _charger()
        a_faire = [i for i, x in enumerate(lignes) if x.strip()]
        res = _tr.translate_batch([_sp.encode(_standard(lignes[i]), out_type=str) for i in a_faire], max_batch_size=32, beam_size=2) if a_faire else []
    sortie = list(lignes)
    for i, r in zip(a_faire, res):
        texte = "".join(r.hypotheses[0]).replace("\u2581", " ").strip()
        # le modèle sépare parfois les élisions : « l ' espace » → « l'espace »
        sortie[i] = re.sub(r"(\w)\s*['’]\s*(?=\w)", r"\1'", texte)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(sortie, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return sortie
