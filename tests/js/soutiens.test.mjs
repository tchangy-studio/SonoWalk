// soutiens.json : bien formé, et le menu n'affiche que des noms (19/12/2026)
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { nomsSoutiens } from '/app/js/apropos.js';
const d = JSON.parse(readFileSync('/app/soutiens.json', 'utf8'));
assert.ok(Array.isArray(d.soutiens), 'soutiens doit être une liste');
for (const s of d.soutiens) {
  assert.equal(typeof s.nom, 'string', 'chaque soutien a un nom');
  assert.ok(s.nom.trim().length > 0 && s.nom.length <= 60, `nom trop long ou vide : ${s.nom}`);
  if (s.depuis) assert.match(s.depuis, /^\d{4}-\d{2}$/, 'depuis : AAAA-MM');
}
assert.deepEqual(nomsSoutiens({ soutiens: [{ nom: ' Paul ' }, { nom: '' }, {}, null, { nom: 3 }] }), ['Paul']);
assert.deepEqual(nomsSoutiens(null), []);
console.log(`soutiens.json : ${d.soutiens.length} soutien(s), format OK`);
