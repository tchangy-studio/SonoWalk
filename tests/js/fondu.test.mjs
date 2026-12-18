// Fondu enchaîné : quand fondre, quand enchaîner sans fondu.
import { doitFondre } from '/app/js/audio-web.js';
let ok = true;
const v = (nom, cond) => { console.log(`${cond ? 'ok' : 'ÉCHEC'} — ${nom}`); if (!cond) ok = false; };
const a = { id: 1, album: 'The Wash', albumId: 'x', track: 3 };
v('même album, titre suivant : pas de fondu', !doitFondre(a, { id: 2, album: 'The Wash', albumId: 'x', track: 4 }));
v('même album en aléatoire : fondu', doitFondre(a, { id: 2, album: 'The Wash', albumId: 'x', track: 4 }, { aleatoire: true }));
v('même album, titre plus loin : fondu', doitFondre(a, { id: 5, album: 'The Wash', albumId: 'x', track: 9 }));
v('autre album : fondu', doitFondre(a, { id: 7, album: 'Barbra Streisand', albumId: 'y', track: 4 }));
v('radio : pas de fondu', !doitFondre(a, { id: 'r', radio: true }));
v('pas de suivant : pas de fondu', !doitFondre(a, undefined));
process.exit(ok ? 0 : 1);
