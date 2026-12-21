// soutiens.json : bien formé, et le menu n'affiche que des noms (19/12/2026)
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { nomsSoutiens, testeurs } from '/app/js/apropos.js';
const d = JSON.parse(readFileSync('/app/soutiens.json', 'utf8'));
assert.ok(Array.isArray(d.soutiens), 'soutiens doit être une liste');
for (const s of d.soutiens) {
  assert.equal(typeof s.nom, 'string', 'chaque soutien a un nom');
  assert.ok(s.nom.trim().length > 0 && s.nom.length <= 60, `nom trop long ou vide : ${s.nom}`);
  if (s.depuis) assert.match(s.depuis, /^\d{4}-\d{2}$/, 'depuis : AAAA-MM');
}
assert.deepEqual(nomsSoutiens({ soutiens: [{ nom: ' Paul ' }, { nom: '' }, {}, null, { nom: 3 }] }), ['Paul']);
assert.deepEqual(nomsSoutiens(null), []);
// testeurs (21/12/2026) : prénom + ce qu'ils ont trouvé
assert.ok(!d.testeurs || Array.isArray(d.testeurs), 'testeurs doit être une liste');
for (const t of d.testeurs || []) {
  assert.ok(typeof t.nom === 'string' && t.nom.trim().length > 0 && t.nom.length <= 60, `testeur sans nom : ${JSON.stringify(t)}`);
  if (t.merci) assert.ok(t.merci.length <= 120, `merci trop long : ${t.merci}`);
}
assert.deepEqual(testeurs({ testeurs: [{ nom: ' Léa ', merci: ' un bug ' }, { nom: '' }, null, { nom: 'Tom' }] }),
  [{ nom: 'Léa', merci: 'un bug' }, { nom: 'Tom', merci: '' }]);
assert.deepEqual(testeurs(null), []);
console.log(`soutiens.json : ${d.soutiens.length} soutien(s), ${(d.testeurs || []).length} testeur(s), format OK`);
