// Données de démonstration des maquettes Melos : artistes, titres et pochettes FICTIFS.
// Les pochettes sont générées (SVG) à partir d’une graine ; aucune n’est une vraie pochette.
(function () {
  const PALETTES = [
    ['#1f3b4d', '#f2c14e', '#f78154'], ['#0d1b2a', '#e0e1dd', '#ff5d73'], ['#2b2d42', '#8d99ae', '#ef233c'],
    ['#003049', '#fcbf49', '#d62828'], ['#264653', '#2a9d8f', '#e9c46a'], ['#3d348b', '#f7b801', '#f18701'],
    ['#1b4332', '#95d5b2', '#d8f3dc'], ['#22223b', '#c9ada7', '#f2e9e4'], ['#ff595e', '#ffca3a', '#1982c4'],
    ['#5f0f40', '#fb8b24', '#0f4c5c'], ['#0b132b', '#5bc0be', '#f9f871'], ['#540d6e', '#ee4266', '#ffd23f'],
    ['#10002b', '#e0aaff', '#7b2cbf'], ['#f4f1de', '#e07a5f', '#3d405b'], ['#011627', '#2ec4b6', '#ff9f1c'],
  ];

  function hash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rng(seed) {
    let s = hash(seed) || 1;
    return () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 10000) / 10000; };
  }

  function cover(seed) {
    const r = rng(seed);
    const [bg, a, b] = PALETTES[hash(seed) % PALETTES.length];
    const kind = hash(seed + 'k') % 7;
    let body = '';
    if (kind === 0) { // concentric
      const cx = 30 + r() * 40, cy = 30 + r() * 40;
      for (let i = 5; i > 0; i--) body += `<circle cx="${cx}" cy="${cy}" r="${i * 12}" fill="${i % 2 ? a : b}"/>`;
    } else if (kind === 1) { // diagonal split + dot
      body = `<path d="M0 100 L100 0 L100 100Z" fill="${a}"/><circle cx="${25 + r() * 20}" cy="${25 + r() * 20}" r="${10 + r() * 8}" fill="${b}"/>`;
    } else if (kind === 2) { // stripes
      let y = 8;
      while (y < 100) { const h = 3 + r() * 12; body += `<rect x="0" y="${y}" width="100" height="${h}" fill="${r() > .5 ? a : b}"/>`; y += h + 4 + r() * 8; }
    } else if (kind === 3) { // sun over horizon
      const hy = 55 + r() * 15;
      body = `<circle cx="50" cy="${hy}" r="${22 + r() * 10}" fill="${a}"/><rect x="0" y="${hy}" width="100" height="${100 - hy}" fill="${b}"/>`;
      for (let i = 1; i < 5; i++) body += `<rect x="0" y="${hy + i * 6}" width="100" height="1.5" fill="${bg}" opacity=".5"/>`;
    } else if (kind === 4) { // dot grid
      const hl = Math.floor(r() * 25);
      for (let i = 0; i < 25; i++) body += `<circle cx="${14 + (i % 5) * 18}" cy="${14 + Math.floor(i / 5) * 18}" r="${i === hl ? 7 : 3.4}" fill="${i === hl ? b : a}"/>`;
    } else if (kind === 5) { // nested squares
      body = `<rect x="12" y="12" width="76" height="76" fill="${a}"/><rect x="${24 + r() * 6}" y="${30 + r() * 8}" width="46" height="46" fill="${b}"/><rect x="${38 + r() * 4}" y="${48 + r() * 6}" width="18" height="18" fill="${bg}"/>`;
    } else { // waves
      for (let i = 0; i < 6; i++) {
        const y = 20 + i * 13, amp = 4 + r() * 6;
        body += `<path d="M-5 ${y} Q 20 ${y - amp} 45 ${y} T 105 ${y}" stroke="${i % 2 ? a : b}" stroke-width="5" fill="none" stroke-linecap="round"/>`;
      }
    }
    return `<svg viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg"><rect width="100" height="100" fill="${bg}"/>${body}</svg>`;
  }

  const DEMO = {
    now: { title: 'Signal faible', artist: 'Néons Sauvages', album: 'Zone franche', elapsed: '1:42', total: '3:58', progress: 0.43 },
    mixes: [
      { n: 1, name: 'Mix quotidien 1', artists: 'Néons Sauvages, Lune Basse et plus', seed: 'mix1' },
      { n: 2, name: 'Mix quotidien 2', artists: 'Hélène Marais, Ocelot Club et plus', seed: 'mix2' },
      { n: 3, name: 'Mix quotidien 3', artists: 'Kōji Arata, Tamsin Vale et plus', seed: 'mix3' },
    ],
    recent: [
      { title: 'Après minuit', artist: 'Lune Basse', seed: 'apres', dur: '4:12' },
      { title: 'Haute fréquence', artist: 'Ocelot Club', seed: 'haute', dur: '3:27' },
      { title: 'Verre trempé', artist: 'Hélène Marais', seed: 'verre', dur: '5:03' },
      { title: 'Satellite', artist: 'Tamsin Vale', seed: 'sat', dur: '3:41' },
      { title: 'Rue des Martyrs', artist: 'Les Pierres Bleues', seed: 'rue', dur: '2:58' },
    ],
    radar: [
      { title: 'Courant alternatif', artist: 'Ocelot Club', seed: 'courant', kind: 'Album · 9 titres' },
      { title: 'Pacifique', artist: 'Kōji Arata', seed: 'paci', kind: 'Single' },
      { title: 'Atlas', artist: 'Brume Électrique', seed: 'atlas', kind: 'EP · 5 titres' },
    ],
    queue: [
      { title: 'Cartographie', artist: 'Lune Basse', seed: 'carto', dur: '3:33' },
      { title: 'Sous la pluie fine', artist: 'Hélène Marais', seed: 'pluie', dur: '4:20' },
      { title: 'Ligne de flottaison', artist: 'Ocelot Club', seed: 'ligne', dur: '3:05' },
    ],
  };

  window.MelosDemo = { cover, DEMO, hash };

  // <div data-cover="seed"></div> → pochette générée
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-cover]').forEach((el) => { el.innerHTML = cover(el.dataset.cover); });
  });
})();
