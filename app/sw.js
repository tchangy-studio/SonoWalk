// SonoWalk — service worker : l'appli s'ouvre même sans réseau (en promenade, hors de la maison).
// - l'appli elle-même (HTML, CSS, JS, skins) : réseau d'abord, copie gardée pour le hors ligne ;
// - les pochettes : copie gardée en priorité (rangée sans les paramètres d'identification, qui changent) ;
// - les polices Google : copie gardée en priorité ;
// - la musique hors ligne n'est pas ici : elle est dans IndexedDB (voir js/hors-ligne.js).
const APPLI = 'sonowalk-appli-v57';
const POCHETTES = 'sonowalk-pochettes-v1';  // (v1 gardé : les téléchargements hors ligne y rangent aussi)
const POLICES = 'sonowalk-polices-v1';
const COQUILLE = ['./', 'index.html', 'manifest.webmanifest', 'icone.svg', 'icone-192.png', 'icone-maskable-192.png', 'icone-maskable-512.png', 'css/base.css', 'css/lecteur.css',
  'js/app.js', 'js/profils.js', 'js/subsonic.js', 'js/egaliseur.js', 'js/diffusion.js', 'js/hors-ligne.js', 'js/radios.js', 'js/regroupe.js', 'js/avatar.js', 'js/natif.js', 'js/audio-web.js', 'js/empreinte.js', 'js/paroles.js', 'js/traduction.js', 'js/karaoke.js', 'js/bilan.js', 'js/apropos.js', 'soutiens.json',
  'skins/index.json'];

self.addEventListener('install', (e) => {
  e.waitUntil((async () => {
    const c = await caches.open(APPLI);
    await Promise.all(COQUILLE.map((u) => c.add(new Request(u, { cache: 'no-cache' })).catch(() => {})));
    // les skins listés : leur fiche et leur feuille de style
    try {
      const ids = await (await fetch('skins/index.json', { cache: 'no-cache' })).json();
      for (const id of ids) {
        const r = await fetch(`skins/${id}/skin.json`, { cache: 'no-cache' });
        await c.put(`skins/${id}/skin.json`, r.clone());
        const s = await r.json();
        if (s.css) await c.add(new Request(`skins/${id}/${s.css}`, { cache: 'no-cache' })).catch(() => {});
      }
    } catch { /* pas grave : ils seront gardés à la première utilisation */ }
    self.skipWaiting();
  })());
});

self.addEventListener('activate', (e) => {
  e.waitUntil((async () => {
    const garder = [APPLI, POCHETTES, POLICES];
    for (const k of await caches.keys()) if (!garder.includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

// clé de pochette sans u/t/s/c/v/f : la même image reste retrouvable d'une connexion à l'autre
function clePochette(url) {
  const u = new URL(url);
  return `${u.origin}/rest/getCoverArt?id=${encodeURIComponent(u.searchParams.get('id') || '')}&size=${u.searchParams.get('size') || ''}`;
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    e.respondWith((async () => {
      const c = await caches.open(POLICES);
      const vu = await c.match(req);
      if (vu) return vu;
      try { const r = await fetch(req); c.put(req, r.clone()); return r; } catch { return new Response('', { status: 504 }); }
    })());
    return;
  }
  if (url.origin !== location.origin) return;

  if (url.pathname === '/api/pochette') {          // pochettes trouvées par le serveur : gardées aussi pour le hors ligne
    e.respondWith((async () => {
      const c = await caches.open(POCHETTES);
      const vu = await c.match(req.url);
      if (vu) return vu;
      try { const r = await fetch(req); if (r.ok) c.put(req.url, r.clone()); return r; } catch { return new Response('', { status: 504 }); }
    })());
    return;
  }
  if (url.pathname.endsWith('/rest/getCoverArt')) {
    e.respondWith((async () => {
      const c = await caches.open(POCHETTES);
      const cle = clePochette(req.url);
      const vu = await c.match(cle);
      if (vu) return vu;
      try {
        const r = await fetch(req);
        if (r.ok) c.put(cle, r.clone());
        return r;
      } catch {
        // hors ligne : la même pochette dans une autre taille fait l'affaire
        const id = `?id=${encodeURIComponent(url.searchParams.get('id') || '')}&`;
        for (const k of await c.keys()) if (k.url.includes(id)) return c.match(k);
        return new Response('', { status: 504 });
      }
    })());
    return;
  }
  // l'API et la musique : toujours le réseau (la musique hors ligne est lue depuis IndexedDB)
  if (url.pathname.startsWith('/rest/') || url.pathname.startsWith('/api/') || url.pathname.startsWith('/share/')) return;
  // les téléchargements (SonoWalk Rip pour Windows…) : jamais par le service worker (gros fichiers, reprises partielles)
  if (url.pathname.startsWith('/telecharger/')) return;

  e.respondWith((async () => {
    const c = await caches.open(APPLI);
    try {
      const r = await fetch(req, { cache: 'no-cache' });
      if (r.ok) c.put(req.url.split('?')[0], r.clone());
      return r;
    } catch {
      const vu = await c.match(req.url.split('?')[0]) || (req.mode === 'navigate' ? await c.match('index.html') : null);
      return vu || new Response('Hors ligne', { status: 504 });
    }
  })());
});
