// SonoWalk — « Mon bilan de l'année » (18/12/2026) : les écoutes du profil, façon rétrospective.
// Les chiffres viennent du serveur (/api/moi/bilan), calculés sur le journal des écoutes de la maison : rien ne sort.

const nombre = (n) => Number(n || 0).toLocaleString('fr-FR');
const pluriel = (n, mot, motP = `${mot}s`) => `${nombre(n)} ${Number(n) > 1 ? motP : mot}`;

function carte(classe, html) {
  const c = document.createElement('section');
  c.className = `bilan-carte ${classe}`;
  c.innerHTML = html;
  return c;
}
function texte(el, sel, v) { const x = el.querySelector(sel); if (x) x.textContent = v ?? ''; }

export async function ouvrirBilan({ api, fenetre, poserPochette, toast }, annee) {
  const zone = document.createElement('div');
  zone.className = 'bilan';
  zone.innerHTML = '<p class="discret">Calcul de ton année…</p>';
  const d = fenetre('Mon bilan', zone);
  const r = await api(`/api/moi/bilan${annee ? `?annee=${annee}` : ''}`);
  if (!r.ok) { zone.textContent = r.data.detail || 'Bilan indisponible.'; return; }
  const b = r.data;
  zone.replaceChildren();
  if ((b.annees || []).length > 1) {
    const choix = document.createElement('div');
    choix.className = 'bilan-annees';
    for (const a of b.annees) {
      const x = document.createElement('button');
      x.type = 'button'; x.className = 'puce'; x.textContent = a;
      x.setAttribute('aria-pressed', String(a === b.annee));
      x.onclick = () => { d.close(); ouvrirBilan({ api, fenetre, poserPochette, toast }, a); };
      choix.append(x);
    }
    zone.append(choix);
  }
  if (!b.ecoutes) {
    zone.append(carte('bilan-vide', `<h3></h3><p>Pas encore d'écoute notée cette année. Lance de la musique : ton bilan se remplit tout seul.</p>`));
    texte(zone, 'h3', `${b.annee}, ${b.profil}`);
    return;
  }
  const heures = Math.floor(b.minutes / 60);
  const c1 = carte('bilan-intro', `<small></small><h3></h3><p class="bilan-gros"></p><p class="bilan-sous"></p>`);
  texte(c1, 'small', b.depuis && b.annee === new Date().getFullYear() && !b.depuis.endsWith(`/01/${b.annee}`) ? `Depuis le ${b.depuis}` : `Ton année ${b.annee}`);
  texte(c1, 'h3', `${b.profil}, voici ton année en musique`);
  texte(c1, '.bilan-gros', pluriel(b.minutes, 'minute'));
  texte(c1, '.bilan-sous', `${heures >= 1 ? `soit ${pluriel(heures, 'heure')} · ` : ''}${pluriel(b.ecoutes, 'écoute')} · ${pluriel(b.titres_differents, 'titre')} différents · ${pluriel(b.artistes_differents, 'artiste')}`);

  const n1 = b.top_artistes[0];
  const c2 = carte('bilan-artiste', `<small>Ton artiste n°1</small><h3></h3><p class="bilan-sous"></p><ol class="bilan-liste"></ol>`);
  texte(c2, 'h3', n1.artiste);
  texte(c2, '.bilan-sous', `${pluriel(n1.ecoutes, 'écoute')} · ${pluriel(n1.minutes, 'minute')}`);
  for (const a of b.top_artistes.slice(1)) {
    const li = document.createElement('li');
    li.textContent = `${a.artiste} — ${pluriel(a.ecoutes, 'écoute')}`;
    c2.querySelector('ol').append(li);
  }

  const c3 = carte('bilan-titres', `<small>Tes titres de l'année</small><ol class="bilan-pistes"></ol>`);
  for (const [i, t] of b.top_titres.entries()) {
    const li = document.createElement('li');
    li.innerHTML = '<span class="rang"></span><img alt="" loading="lazy"><span><b></b><small></small></span>';
    texte(li, '.rang', String(i + 1));
    texte(li, 'b', t.titre);
    texte(li, 'small', `${t.artiste} · ${pluriel(t.ecoutes, 'fois', 'fois')}`);
    poserPochette(li.querySelector('img'), t.pochette, 120, t.album, t.artiste, { albumId: t.album_id });
    c3.querySelector('ol').append(li);
  }

  const c4 = carte('bilan-albums', `<small>Tes albums</small><div class="bilan-grille"></div>`);
  for (const a of b.top_albums) {
    const f = document.createElement('figure');
    f.innerHTML = '<img alt="" loading="lazy"><figcaption><b></b><small></small></figcaption>';
    texte(f, 'b', a.album);
    texte(f, 'small', pluriel(a.ecoutes, 'écoute'));
    poserPochette(f.querySelector('img'), a.pochette, 300, a.album, a.artiste, { albumId: a.id });
    c4.querySelector('.bilan-grille').append(f);
  }

  const c5 = carte('bilan-habitudes', `<small>Tes habitudes</small><ul class="bilan-faits"></ul>`);
  const faits = [
    `Tu écoutes surtout ${b.moment}, et plutôt le ${b.jour_prefere}.`,
    `Ton record : ${pluriel(b.jour_record.ecoutes, 'titre')} le ${b.jour_record.jour}.`,
    `Ton mois le plus musical : ${b.mois_record.mois} (${pluriel(b.mois_record.ecoutes, 'écoute')}).`,
    b.serie > 1 ? `Ta plus longue série : ${b.serie} jours d'affilée avec de la musique.` : null,
    b.top_genres.length ? `Ton style : ${b.top_genres.map((g) => g.genre).join(', ')}.` : null,
    `Ton premier titre de l'année : « ${b.premier.titre} » de ${b.premier.artiste}, le ${b.premier.le}.`,
  ].filter(Boolean);
  for (const f of faits) { const li = document.createElement('li'); li.textContent = f; c5.querySelector('ul').append(li); }

  zone.append(c1, c2, c3, c4, c5);
}
