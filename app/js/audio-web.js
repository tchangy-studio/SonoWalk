// SonoWalk — lecteur de la page web : deux éléments <audio> derrière une seule façade.
//  - le principal (crossorigin, branché sur Web Audio : égaliseur et spectre) pour tout ce qui passe par le serveur ;
//  - un second, sans Web Audio, pour les radios écoutées directement quand le serveur ne répond pas (hors de la maison) :
//    une radio sans en-têtes CORS ne peut pas passer par Web Audio (elle y serait muette).
// Une adresse « direct:… » part sur le second. Mêmes propriétés et événements qu'un <audio>.
// 17/12/2026 : sur Chrome Android, un <audio> branché sur Web Audio s'arrête dès que l'écran s'éteint ou qu'on change
// d'appli. En arrière-plan, la lecture passe donc sur le second élément (sans Web Audio : sans égaliseur ni spectre),
// à la même seconde, et revient sur le principal au retour à l'écran (basculer).
const EVENEMENTS = ['play', 'pause', 'playing', 'waiting', 'timeupdate', 'ended', 'loadedmetadata', 'durationchange',
  'error', 'canplay', 'seeking', 'seeked', 'volumechange'];

export class AudioWeb extends EventTarget {
  constructor(principal) {
    super();
    this.principal = principal;
    this.secours = new Audio();
    this.secours.preload = 'none';
    this.actif = principal;
    this.estDirect = false;
    this.arriere = false;
    for (const nom of EVENEMENTS) {
      for (const el of [this.principal, this.secours]) {
        el.addEventListener(nom, () => { if (el === this.actif) this.dispatchEvent(new Event(nom)); });
      }
    }
  }
  get element() { return this.principal; }      // pour Web Audio
  get src() { return this.actif.src; }
  set src(u) {
    const direct = typeof u === 'string' && u.startsWith('direct:');
    const cible = direct || this.arriere ? this.secours : this.principal;
    if (cible !== this.actif) {
      this.actif.pause();
      if (this.actif === this.secours) this.secours.removeAttribute('src');   // la radio directe s'arrête vraiment
      this.actif = cible;
    }
    this.estDirect = direct;
    cible.src = direct ? u.slice(7) : u;
  }
  basculer(arriere) {
    if (this.arriere === arriere) return;
    this.arriere = arriere;
    if (this.estDirect) return;                                   // radio directe : déjà sur le second élément
    const de = this.actif, vers = arriere ? this.secours : this.principal;
    if (de === vers) return;
    const url = de.getAttribute('src') ? de.src : '';
    const enLecture = !de.paused, pos = de.currentTime;
    this.actif = vers;                                            // les événements de l'ancien ne remontent plus
    if (!url) return;
    vers.preload = 'auto';                                         // le secours est en « none » : il ne chargeait rien
    if (vers.src !== url) vers.src = url;
    const caler = () => { try { if (Math.abs(vers.currentTime - pos) > 1) vers.currentTime = pos; } catch { /* pas prêt */ } };
    if (vers.readyState >= 1) caler(); else { vers.addEventListener('loadedmetadata', caler, { once: true }); vers.load(); }
    de.pause();
    if (enLecture) vers.play().catch(() => {});                    // tout de suite : Chrome garde la main sur le son
    if (!arriere) { this.secours.removeAttribute('src'); this.secours.load(); }   // plus de double téléchargement
    this.dispatchEvent(new Event(enLecture ? 'play' : 'pause'));
  }
  play() { return this.actif.play(); }
  pause() { this.actif.pause(); }
  get paused() { return this.actif.paused; }
  get currentTime() { return this.actif.currentTime; }
  set currentTime(v) { this.actif.currentTime = v; }
  get duration() { return this.actif.duration; }
  get volume() { return this.principal.volume; }
  set volume(v) { this.principal.volume = v; this.secours.volume = v; }
}
