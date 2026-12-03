#!/usr/bin/env python3
"""Garde dans l'appli Android les polices Google utilisées par SonoWalk (licence OFL) : aucune requête vers Google.
Usage : polices.py <dossier du dépôt SonoWalk>   → écrit android/polices/ (css/<sha1>.css, f/*.woff2, licences)."""
import hashlib, json, pathlib, re, sys, urllib.parse, urllib.request

depot = pathlib.Path(sys.argv[1])
sortie = depot / 'android' / 'polices'
(sortie / 'css').mkdir(parents=True, exist_ok=True)
(sortie / 'f').mkdir(parents=True, exist_ok=True)
NAV = {'User-Agent': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36'}
MOTIF = re.compile(r"https://fonts\.googleapis\.com/css2\?[^'\")\s`]+")

urls = set()
for p in list((depot / 'app').rglob('*.js')) + list((depot / 'app').rglob('*.css')) + list((depot / 'skins').rglob('*.css')) + list((depot / 'skins').rglob('*.json')):
    if '/android/' in str(p):
        continue
    urls.update(u.replace('&amp;', '&') for u in MOTIF.findall(p.read_text(encoding='utf-8', errors='ignore')))

familles = set()
for url in sorted(urls):
    req = urllib.request.Request(url, headers=NAV)
    css = urllib.request.urlopen(req, timeout=30).read().decode()
    for f in set(re.findall(r'url\((https://fonts\.gstatic\.com/[^)]+)\)', css)):
        nom = hashlib.sha1(f.encode()).hexdigest()[:16] + '.' + f.rsplit('.', 1)[-1]
        cible = sortie / 'f' / nom
        if not cible.exists():
            cible.write_bytes(urllib.request.urlopen(urllib.request.Request(f, headers=NAV), timeout=60).read())
        css = css.replace(f, f'https://appassets.androidplatform.net/polices/f/{nom}')
    requete = urllib.parse.unquote(urllib.parse.urlsplit(url).query)
    (sortie / 'css' / (hashlib.sha1(requete.encode()).hexdigest() + '.css')).write_text(css, encoding='utf-8')
    familles.update(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get('family', []))
    print('ok', url)

# licences
noms = sorted({f.split(':')[0] for f in familles})
(sortie / 'LISEZMOI.txt').write_text(
    'Polices libres (SIL Open Font License 1.1) gardées dans l’appli Android pour ne rien demander à Google :\n'
    + '\n'.join(f'- {n}' for n in noms) + '\nTextes des licences : OFL-*.txt.\n', encoding='utf-8')
for n in noms:
    dossier = n.replace(' ', '').lower()
    try:
        t = urllib.request.urlopen(f'https://raw.githubusercontent.com/google/fonts/main/ofl/{dossier}/OFL.txt', timeout=30).read()
        (sortie / f'OFL-{dossier}.txt').write_bytes(t)
    except Exception as e:  # noqa: BLE001
        print('licence non trouvée pour', n, e)
print(len(urls), 'feuilles,', len(list((sortie / 'f').iterdir())), 'fichiers de police')
