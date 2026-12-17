import { detecterLangue } from '/app/js/paroles.js';
const L = (s) => s.split('\n').map((texte) => ({ texte }));
const cas = {
  en: "Who you provokin', what you want now?\nTake a look around, it's pimp shit goin' down\nIt's a lot of bitches, a whole lot of freaks\nI always wanted you to go into space, man",
  fr: "Je ne peux pas descendre du carrousel\nTu es la plus belle chose que j'ai vue\nOn danse dans la nuit et je pense à toi\nMa vie n'est pas un rêve",
  es: "Despacito, quiero respirar tu cuello despacito\nDeja que te diga cosas al oído\nPara que te acuerdes si no estás conmigo\nTú eres el imán y yo soy el metal",
  it: "Nel blu dipinto di blu, felice di stare lassù\nE volavo volavo felice più in alto del sole\nMentre il mondo pian piano spariva lontano laggiù\nUna musica dolce suonava soltanto per me",
  de: "Ich will dich, ich will dich nicht verlieren\nDu bist das Licht in der Nacht und ich bin bei dir\nWir sind noch hier, es ist nicht zu spät\nWas ist das nur",
  pt: "Eu sei que vou te amar por toda a minha vida\nEu vou te amar, em cada despedida\nNão sei por que você se foi\nTudo que eu quero é você",
};
let ok = true;
for (const [k, v] of Object.entries(cas)) { const r = detecterLangue(L(v)); console.log(k, '→', r); if (r !== k) ok = false; }
console.log(detecterLangue(L('la la la\noh oh')), '(court → ?)');
process.exit(ok ? 0 : 1);
