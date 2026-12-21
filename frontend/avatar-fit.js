// Locul feței live (Anam) în fotografia sălii. Cât vorbește, scaunul are trei
// straturi: sala goală, omul întreg (filmat pe verde) și masa cu mâinile lui.
// Nimic din omul din fotografie nu rămâne în spate, deci se poate mișca liber.
//
// SQUARES: pătratul trimis la Anam (tools/avatar-sources/<id>.png) — stânga, sus,
// latura, în pixelii lui comisia-5.webp. LAYERS: stânga și lățimea imaginilor
// assets/live/<id>-sala.webp și -masa.webp, care acoperă rândurile 300–930.
export const SQUARES = {
  psiholog: [-115, 310, 600],
  "judecator-civil": [317, 310, 600],
  presedinte: [667, 280, 630],
  procuror: [1058, 260, 650],
  profesor: [1465, 220, 690],
};
// Unde stă capul omului în poza de pe scaun: creștetul și mijlocul lui, în
// fracțiuni din canvas, măsurate pe imaginile din tools/avatar-sources. Anam
// încadrează omul mai de aproape; după primul cadru, fața live e adusă aici.
export const HEADS = {
  psiholog: { top: .2778, x: .4867 },
  "judecator-civil": { top: .2986, x: .5064 },
  presedinte: { top: .2778, x: .5005 },
  procuror: { top: .3056, x: .5005 },
  profesor: { top: .3472, x: .4934 },
};
const LAYERS = { psiholog: [0, 430], "judecator-civil": [340, 500], presedinte: [730, 500], procuror: [1140, 500], profesor: [1548, 500] };
const COLUMN = 2048 / 5;
const HEIGHT = 1152;

function box(id, x, y, width, height) {
  const column = Object.keys(SQUARES).indexOf(id) * COLUMN;
  return `left:${((x - column) / COLUMN * 100).toFixed(3)}%;top:${(y / HEIGHT * 100).toFixed(3)}%;`
    + `width:${(width / COLUMN * 100).toFixed(3)}%;height:${(height / HEIGHT * 100).toFixed(3)}%`;
}

// Video-ul e portret: două treimi din lățimea pătratului, toată înălțimea.
export function liveLayers(id) {
  const [x, y, side] = SQUARES[id];
  const [left, width] = LAYERS[id];
  const around = box(id, left, 300, width, 630);
  return `<img src="assets/live/${id}-sala.webp" alt="" style="${around}" />
    <canvas style="${box(id, x + side / 6, y, side * 2 / 3, side)}"></canvas>
    <img src="assets/live/${id}-masa.webp" alt="" style="${around}" />`;
}
