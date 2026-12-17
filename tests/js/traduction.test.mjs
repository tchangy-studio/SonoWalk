// Traduction sur l'appareil : vrai moteur (WebAssembly) et vrais modèles servis par la pile de test SonoWalk.
import { traduire, normaliserOral, arreter } from '/app/js/traduction.js';
const BASE = process.env.SONOWALK_URL || 'http://sonowalk';
let ok = true;
const verifier = (nom, cond, detail) => { console.log(`${cond ? 'ok' : 'ÉCHEC'} — ${nom}${detail ? ' : ' + detail : ''}`); if (!cond) ok = false; };

verifier('anglais parlé', normaliserOral("Who you provokin', what you wanna do 'til") === 'Who you provoking, what you want to do until');

const en = await traduire(['Tomorrow is another day', '', "I can't breathe"], 'en', BASE);
verifier('anglais → français', /demain/i.test(en[0]) && en[1] === '' && /respirer/i.test(en[2]), JSON.stringify(en));

const es = await traduire(['Te quiero mucho'], 'es', BASE);
verifier('espagnol → français (par l\'anglais)', /aime|adore/i.test(es[0]), JSON.stringify(es));

arreter();
process.exit(ok ? 0 : 1);
