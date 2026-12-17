// Traduction sur l'appareil : vrai moteur (WebAssembly) et vrais modèles servis par la pile de test SonoWalk.
import { traduire, normaliserOral, arreter } from '/app/js/traduction.js';
const BASE = process.env.SONOWALK_URL || 'http://sonowalk';
const vraiFetch = globalThis.fetch;
globalThis.__requetes = [];
globalThis.fetch = (u, o) => { globalThis.__requetes.push(String(u)); return vraiFetch(u, o); };
let ok = true;
const verifier = (nom, cond, detail) => { console.log(`${cond ? 'ok' : 'ÉCHEC'} — ${nom}${detail ? ' : ' + detail : ''}`); if (!cond) ok = false; };

verifier('anglais parlé', normaliserOral("Who you provokin', what you wanna do 'til") === 'Who you provoking, what you want to do until');

const en = await traduire(['Tomorrow is another day', '', "I can't breathe"], 'en', BASE);
verifier('anglais → français', /demain/i.test(en[0]) && en[1] === '' && /respirer/i.test(en[2]), JSON.stringify(en));

const es = await traduire(['Te quiero mucho'], 'es', BASE);
verifier('espagnol → français (par l\'anglais)', /aime|adore/i.test(es[0]), JSON.stringify(es));

// les modèles doivent venir du serveur SonoWalk (et de nulle part ailleurs)
const vus = globalThis.__requetes || [];
verifier('modèles servis par SonoWalk', vus.length > 0 && vus.every((u) => u.startsWith(BASE + '/api/trad/')), vus.map((u) => u.replace(BASE, '')).join(' '));
arreter();
process.exit(ok ? 0 : 1);
