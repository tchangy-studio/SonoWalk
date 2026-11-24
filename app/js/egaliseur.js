// SonoWalk — égaliseur 10 bandes, comme celui de Winamp (60 Hz → 16 kHz, ±12 dB, préampli).
// Il s'insère dans la chaîne Web Audio du lecteur : source → préampli → 10 filtres → analyseur (spectre) → sortie.

export const BANDES = [60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000];
export const NOMS_BANDES = ['60', '170', '310', '600', '1K', '3K', '6K', '12K', '14K', '16K'];

// Préréglages façon Winamp (dB par bande)
export const PREREGLAGES = {
  'Plat':          [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  'Rock':          [5, 3, -3, -5, -2, 2, 5, 6, 6, 6],
  'Pop':           [-1, 3, 4, 5, 3, 0, -1, -1, -1, -1],
  'Dance':         [6, 4, 1, 0, 0, -3, -4, -4, 0, 0],
  'Classique':     [0, 0, 0, 0, 0, 0, -4, -4, -4, -6],
  'Basses +':      [7, 7, 5, 2, 0, -2, -3, -3, -3, -3],
  'Aigus +':       [-6, -6, -6, -2, 1, 6, 8, 8, 8, 9],
  'Rap / Hip-hop': [7, 6, 3, 0, -2, -1, 1, 2, 3, 3],
  'Trap':          [9, 7, 2, -1, -2, 0, 2, 3, 4, 4],
  'Voix':          [-2, -3, -3, 1, 4, 4, 3, 1, 0, -2],
  'Casque':        [3, 6, 3, -2, -1, 1, 3, 6, 8, 9],
};

export const REGLAGE_DEFAUT = { actif: true, preampli: 0, gains: PREREGLAGES['Plat'].slice(), nom: 'Plat' };

export function normaliser(r) {
  const borne = (v) => Math.max(-12, Math.min(12, Number(v) || 0));
  const gains = Array.isArray(r?.gains) && r.gains.length === 10 ? r.gains.map(borne) : REGLAGE_DEFAUT.gains.slice();
  return { actif: r?.actif !== false, preampli: borne(r?.preampli), gains, nom: typeof r?.nom === 'string' ? r.nom : '' };
}

export class Egaliseur {
  constructor(ctx) {
    this.ctx = ctx;
    this.entree = ctx.createGain();               // préampli
    this.filtres = BANDES.map((f, i) => {
      const b = ctx.createBiquadFilter();
      b.type = i === 0 ? 'lowshelf' : i === BANDES.length - 1 ? 'highshelf' : 'peaking';
      b.frequency.value = f;
      b.Q.value = 1.4;
      b.gain.value = 0;
      return b;
    });
    let n = this.entree;
    for (const b of this.filtres) { n.connect(b); n = b; }
    this.sortie = n;
  }
  appliquer(r) {
    const { actif, preampli, gains } = normaliser(r);
    const t = this.ctx.currentTime;
    this.entree.gain.setTargetAtTime(actif ? 10 ** (preampli / 20) : 1, t, 0.02);
    this.filtres.forEach((b, i) => b.gain.setTargetAtTime(actif ? gains[i] : 0, t, 0.02));
  }
}
