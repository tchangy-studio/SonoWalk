// SonoWalk — mode karaoké (18/12) : retire la voix, presque toujours au centre du mixage.
// On garde la différence gauche − droite (au-dessus de 120 Hz) et le centre seulement dans les basses, sinon la basse
// et la grosse caisse partiraient avec la voix. Uniquement des nœuds Web Audio du navigateur : rien à télécharger.
// Même calcul dans l'appli Android (Egaliseur.kt) et sur le serveur pour la diffusion (ffmpeg).
export const COUPURE_HZ = 120;

export class Karaoke {
  constructor(ctx) {
    this.ctx = ctx;
    this.entree = ctx.createGain();
    this.sortie = ctx.createGain();
    this.direct = ctx.createGain();
    this.voie = ctx.createGain();
    this.voie.gain.value = 0;
    this.entree.connect(this.direct).connect(this.sortie);
    const sep = ctx.createChannelSplitter(2), fusion = ctx.createChannelMerger(2);
    this.entree.connect(sep);
    const melange = (gg, gd) => {                     // gg × gauche + gd × droite
      const s = ctx.createGain(), g = ctx.createGain(), d = ctx.createGain();
      g.gain.value = gg; d.gain.value = gd;
      sep.connect(g, 0); sep.connect(d, 1); g.connect(s); d.connect(s);
      return s;
    };
    const filtre = (type) => { const f = ctx.createBiquadFilter(); f.type = type; f.frequency.value = COUPURE_HZ; f.Q.value = Math.SQRT1_2; return f; };
    const cote = melange(0.5, -0.5).connect(filtre('highpass'));      // ce qui n'est pas au centre : instruments, réverbération
    const remonte = ctx.createGain();
    remonte.gain.value = 1.4;                                        // la différence est plus faible : on la remonte un peu
    cote.connect(remonte);
    // le centre, seulement sous 120 Hz (basse, grosse caisse) : deux filtres à la suite, pour couper net au-dessus (la voix)
    const basses = melange(0.35, 0.35).connect(filtre('lowpass')).connect(filtre('lowpass'));
    const somme = ctx.createGain();
    remonte.connect(somme); basses.connect(somme);
    somme.connect(fusion, 0, 0); somme.connect(fusion, 0, 1);
    fusion.connect(this.voie).connect(this.sortie);
    this._actif = false;
  }
  get actif() { return this._actif; }
  set actif(v) {
    this._actif = !!v;
    const t = this.ctx.currentTime;
    this.direct.gain.setTargetAtTime(v ? 0 : 1, t, 0.04);
    this.voie.gain.setTargetAtTime(v ? 1 : 0, t, 0.04);
  }
}
