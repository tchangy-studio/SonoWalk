// SonoWalk — ouvrir un profil adulte (ou Gérer) avec l'empreinte ou le visage du téléphone.
// • Appli Android : l'empreinte d'Android déverrouille le code, gardé chiffré dans le téléphone (Empreinte.kt).
// • Navigateur : passkeys WebAuthn (seulement en https, ex. https://sonowalk.home) ; le serveur ne garde qu'une clé publique.
// Le code à 4 chiffres marche toujours, partout.
import { NATIF, natif } from './natif.js';
import { api, fenetre, el } from './profils.js';

const WEB = !NATIF && typeof window !== 'undefined' && !!window.PublicKeyCredential && location.protocol === 'https:';
const REFUS = 'sonowalk.empreinte.refus';

const b64u = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const deB64u = (s) => { const b = atob(String(s).replace(/-/g, '+').replace(/_/g, '/')); const o = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) o[i] = b.charCodeAt(i); return o.buffer; };
const refuses = () => { try { return JSON.parse(localStorage.getItem(REFUS) || '[]'); } catch { return []; } };
const refuser = (pid) => { try { localStorage.setItem(REFUS, JSON.stringify([...new Set([...refuses(), pid])])); } catch { /* rien */ } };
const accepter = (pid) => { try { localStorage.setItem(REFUS, JSON.stringify(refuses().filter((x) => x !== pid))); } catch { /* rien */ } };

let _dispo = null;
export async function empreinteDispo() {
  if (_dispo !== null) return _dispo;
  try {
    if (NATIF) _dispo = !!(await natif.empreinte({ op: 'dispo' }))?.dispo;
    else if (WEB) _dispo = await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
    else _dispo = false;
  } catch { _dispo = false; }
  return _dispo;
}
const natifA = async (pid) => !!(await natif.empreinte({ op: 'etat', pid }))?.a;

async function cleWeb(pid, gerer) {
  const o = await api('/api/passkeys/options-connexion', { methode: 'POST', json: { profil: pid || null } });
  if (!o.ok) return { erreur: o.data.detail || 'Empreinte indisponible.' };
  const pk = o.data;
  pk.challenge = deB64u(pk.challenge);
  (pk.allowCredentials || []).forEach((c) => { c.id = deB64u(c.id); });
  let cred;
  try { cred = await navigator.credentials.get({ publicKey: pk }); } catch (e) {
    return { erreur: e.name === 'NotAllowedError' ? 'Empreinte annulée : tape ton code.' : e.message };
  }
  const r = cred.response;
  const reponse = { id: cred.id, rawId: b64u(cred.rawId), type: cred.type, clientExtensionResults: {},
    response: { clientDataJSON: b64u(r.clientDataJSON), authenticatorData: b64u(r.authenticatorData), signature: b64u(r.signature),
      userHandle: r.userHandle ? b64u(r.userHandle) : null } };
  const v = await api('/api/passkeys/connexion', { methode: 'POST', json: { profil: pid || null, gerer: !!gerer, reponse } });
  return v.ok ? { ok: v.data } : { erreur: v.data.detail || 'Empreinte refusée.' };
}

async function codeNatif(pid, verifier) {
  const r = await natif.empreinte({ op: 'lire', pid });
  if (!r || r.annule) return { erreur: '' };
  if (r.erreur) return { erreur: r.erreur };
  const v = await verifier(r.code);
  if (v && v.ok) return v;
  if (v && v.erreur && !/attend|bloqu/i.test(v.erreur)) {      // le code a changé depuis : on l'oublie
    await natif.empreinte({ op: 'oublier', pid });
    return { erreur: 'Ton code a changé : tape-le, puis réactive l’empreinte.' };
  }
  return v || { erreur: 'Empreinte refusée.' };
}

/** Pour la fenêtre du code d'un profil adulte : fonction qui tente l'empreinte, ou null si rien d'inscrit ici. */
export async function empreintePourProfil(p, verifier) {
  if (!(await empreinteDispo())) return null;
  if (NATIF) return (await natifA(p.id)) ? () => codeNatif(p.id, verifier) : null;
  return p.empreinte ? () => cleWeb(p.id, false) : null;
}

/** Pour ouvrir Gérer : l'empreinte d'un adulte inscrit sur ce téléphone. */
export async function empreintePourGerer(adultes, verifier) {
  if (!(await empreinteDispo())) return null;
  if (NATIF) {
    for (const a of adultes) if (await natifA(a.id)) return () => codeNatif(a.id, verifier);
    return null;
  }
  return adultes.some((a) => a.empreinte) ? () => cleWeb(null, true) : null;
}

async function inscrire(p, code, toast) {
  if (NATIF) {
    const r = await natif.empreinte({ op: 'garder', pid: p.id, code });
    if (r?.ok) { accepter(p.id); toast('Empreinte activée sur ce téléphone.'); return true; }
    if (r?.erreur) toast(r.erreur);
    return false;
  }
  const o = await api('/api/passkeys/options-enregistrement', { methode: 'POST', json: { code } });
  if (!o.ok) { toast(o.data.detail || 'Empreinte indisponible.'); return false; }
  const pk = o.data;
  pk.challenge = deB64u(pk.challenge);
  pk.user.id = deB64u(pk.user.id);
  (pk.excludeCredentials || []).forEach((c) => { c.id = deB64u(c.id); });
  let cred;
  try { cred = await navigator.credentials.create({ publicKey: pk }); } catch (e) {
    toast(e.name === 'InvalidStateError' ? 'Ce téléphone est déjà inscrit.' : e.name === 'NotAllowedError' ? 'Empreinte annulée.' : e.message);
    return false;
  }
  const reponse = { id: cred.id, rawId: b64u(cred.rawId), type: cred.type, clientExtensionResults: {},
    response: { clientDataJSON: b64u(cred.response.clientDataJSON), attestationObject: b64u(cred.response.attestationObject),
      transports: cred.response.getTransports ? cred.response.getTransports() : [] } };
  const appareil = /Android/i.test(navigator.userAgent) ? 'Téléphone Android' : /iPhone|iPad/i.test(navigator.userAgent) ? 'iPhone' : 'Navigateur';
  const v = await api('/api/passkeys/enregistrer', { methode: 'POST', json: { reponse, appareil, code } });
  if (v.ok) { p.empreinte = true; accepter(p.id); toast('Empreinte activée sur ce téléphone.'); return true; }
  toast(v.data.detail || 'Empreinte non enregistrée.');
  return false;
}

/** Après un code juste : proposer une fois d'utiliser l'empreinte la prochaine fois. */
export async function proposerEmpreinte(p, code, toast) {
  if (!p || p.type !== 'parent' || !code || refuses().includes(p.id) || !(await empreinteDispo())) return;
  if (NATIF ? await natifA(p.id) : p.empreinte) return;
  const zone = el(`<div class="code"><p class="discret">La prochaine fois, ouvre ton profil avec l’empreinte ou le visage de ce téléphone.
    Le code reste valable partout.</p><div class="rangee"><button type="button" class="bouton secondaire" data-non>Non merci</button>
    <button type="button" class="bouton" data-oui>👆 Activer</button></div></div>`);
  const d = fenetre('Empreinte', zone);
  zone.querySelector('[data-non]').onclick = () => { refuser(p.id); d.close(); };
  zone.querySelector('[data-oui]').onclick = async () => { d.close(); await inscrire(p, code, toast); };
}

/** Menu du profil : activer / désactiver l'empreinte sur ce téléphone. */
export async function etatEmpreinte(p) {
  if (!p || p.type !== 'parent' || !(await empreinteDispo())) return null;
  return NATIF ? await natifA(p.id) : !!p.empreinte;
}
export async function basculerEmpreinte(p, actif, demanderLeCode, toast) {
  if (actif) {
    if (NATIF) await natif.empreinte({ op: 'oublier', pid: p.id });
    else {
      const code = await demanderLeCode();             // audit du 18/12 : le code de l'adulte, pas seulement son profil ouvert
      if (!code) return;
      const l = await api('/api/passkeys');
      for (const c of (l.ok ? l.data.cles : [])) {
        const s = await api('/api/passkeys/' + encodeURIComponent(c.id), { methode: 'DELETE', json: { code } });
        if (!s.ok) { toast(s.data.detail || 'Code incorrect.'); return; }
      }
      p.empreinte = false;
    }
    refuser(p.id);
    toast('Empreinte désactivée sur ce téléphone.');
    return;
  }
  const code = await demanderLeCode();               // le code, toujours (audit du 18/12)
  if (code) await inscrire(p, code, toast);
}
