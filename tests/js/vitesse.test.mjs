// Slowed / Nightcore (18/12) : vitesse ET hauteur changent ensemble, et la vitesse survit au changement de titre.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

globalThis.Audio = class { constructor() { this.preservesPitch = true; this.playbackRate = 1; this.defaultPlaybackRate = 1; } addEventListener() {} };
globalThis.EventTarget ??= class {};
const { AudioWeb, appliquerVitesse } = await import('/app/js/audio-web.js');

const el = new Audio();
appliquerVitesse([el], 1.25);
assert.equal(el.playbackRate, 1.25);
assert.equal(el.defaultPlaybackRate, 1.25, 'la vitesse doit survivre au titre suivant');
assert.equal(el.preservesPitch, false, 'nightcore : la hauteur doit monter avec la vitesse');

const a = new AudioWeb(new Audio());
a.vitesse = 0.85;
for (const x of [a.principal, a.autre, a.secours]) assert.equal(x.playbackRate, 0.85);
a.vitesse = 0;
assert.equal(a.principal.playbackRate, 1, 'valeur absurde : vitesse normale');

const html = readFileSync('/app/index.html', 'utf8');
assert.match(html, /data-vitesse="slowed"/);
assert.match(html, /data-vitesse="nightcore"/);
const app = readFileSync('/app/js/app.js', 'utf8');
assert.match(app, /slowed: 0\.85, nightcore: 1\.25/);
console.log('ok — slowed / nightcore');
