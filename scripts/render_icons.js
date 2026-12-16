// Rend les icônes PNG de Melos depuis les sources SVG de `scripts/make_icons.py`.
//
//   python3 scripts/make_icons.py
//   playwright-cli -s=icons run-code --filename=scripts/render_icons.js
//
// Réglage en tête : ROOT, le dossier du dépôt (run-code n’a ni `process` ni `require`).
async (page) => {
  const ROOT = '/Users/aurelientrouble/Documents/Hermes/melos';
  const jobs = [
    ['src/square.svg', 'apple-touch-icon.png', 180, false],
    // Les deux adresses qu’iOS demande à la racine de `static/`.
    ['src/square.svg', '../apple-touch-icon.png', 180, false],
    ['src/square.svg', '../apple-touch-icon-precomposed.png', 180, false],
    ['src/square.svg', 'icon-192.png', 192, false],
    ['src/square.svg', 'icon-512.png', 512, false],
    ['src/square.svg', 'icon-1024.png', 1024, false],
    ['src/maskable.svg', 'icon-maskable-512.png', 512, false],
    ['src/macos.svg', 'icon-macos-1024.png', 1024, true],
  ];
  const done = [];
  for (const [src, out, size, transparent] of jobs) {
    const dest = out.startsWith('../') ? `${ROOT}/static/${out.slice(3)}` : `${ROOT}/static/icons/${out}`;
    await page.setViewportSize({ width: size, height: size });
    // Un SVG sans largeur ni hauteur remplit la fenêtre : la fenêtre a la taille de l’icône.
    await page.goto(`file://${ROOT}/static/icons/${src}`);
    // Même SVG d’une taille à l’autre : sans pause, la capture part parfois avant la nouvelle mise en page
    // et rend une icône décalée (vu le 16 décembre 2026 sur apple-touch-icon.png puis icon-192.png).
    await page.waitForTimeout(200);
    await page.screenshot({ path: dest, omitBackground: transparent });
    done.push(`${out} ${size}`);
  }
  return done.join(', ');
}
