// VUE DORMANTE. Sortie de static/js/views/ le 9 décembre 2026 (décision H6 : aucune statistique
// d’écoute dans l’interface) et gardée telle quelle pour le récap de décembre (D12, docs/ROADMAP.md).
// Rien ne l’importe ni ne la sert : ses imports relatifs (../h.js, ../ui.js…) visent static/js/ et ne
// se résolvent qu’une fois le fichier remis dans static/js/views/. Sa feuille est docs/wrapped/bilan.css.
// Ton année : le bilan d’écoute. Chiffres calculés côté serveur (melos/stats.py, docs/WRAPPED.md),
// cette vue ne fait que les mettre en scène.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { useApi, Loader, ErrorNotice, BusyLabel, bandStyle } from '../ui.js';
import { bandFor } from '../fmt.js';
import { link, navigate } from '../router.js';
import { toast, toastError } from '../store.js';
import { api } from '../api.js';
import { plural } from '../fmt.js';

// Pochette ou bande : une image absente ne doit pas ressembler à une image cassée.
export function Visuel({ src, seed, title }) {
  const b = bandFor(seed || title || 'melos');
  const lettre = (title || seed || '').trim().charAt(0).toUpperCase();
  return html`<div class=${'rec-visuel' + (b.light ? ' light' : '')} style=${bandStyle(b)}>
    ${src ? html`<img src=${src} alt="" loading="lazy" decoding="async" />` : html`
      <i class="v1"></i>
      <i class="v2"></i>
      <i class="v3"></i>
      <b>${lettre}</b>`}
  </div>`;
}

export const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
  'octobre', 'novembre', 'décembre'];
const MOIS_COURT = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'];

// Résumé en image : dessiné dans un canevas, partagé en PNG. Aucune dépendance, et le rendu ne
// dépend pas de la taille de l’écran.
function poster(data, annee) {
  const { totals, top, discoveries } = data;
  const canvas = document.createElement('canvas');
  canvas.width = 1080;
  canvas.height = 1350;
  const c = canvas.getContext('2d');
  const fond = c.createLinearGradient(0, 0, 1080, 1350);
  fond.addColorStop(0, '#17181b');
  fond.addColorStop(1, '#0f1012');
  c.fillStyle = fond;
  c.fillRect(0, 0, 1080, 1350);
  const bandes = [['#ff5b3a', 0], ['#ffc83d', 130], ['#3e63ff', 260]];
  for (const [couleur, y] of bandes) {
    c.fillStyle = couleur;
    c.beginPath();
    c.moveTo(0, 1270 + y);
    c.lineTo(1080, 1120 + y);
    c.lineTo(1080, 1170 + y);
    c.lineTo(0, 1320 + y);
    c.closePath();
    c.fill();
  }
  const famille = '-apple-system, "SF Pro Display", "Helvetica Neue", sans-serif';
  c.fillStyle = '#85868e';
  c.font = `600 30px ${famille}`;
  c.fillText('MELOS', 80, 120);
  c.fillText('TON ANNÉE', 80, 180);
  c.fillStyle = '#f1f0ec';
  c.font = `700 200px "Arial Narrow", ${famille}`;
  c.fillText(String(annee), 74, 380);
  c.font = `700 120px "Arial Narrow", ${famille}`;
  c.fillText(heures(totals.minutes), 80, 540);
  c.fillStyle = '#a6a7ae';
  c.font = `500 38px ${famille}`;
  c.fillText(`${totals.plays} écoutes · ${totals.artists} artistes · ${totals.tracks} titres`, 84, 610);
  let y = 760;
  c.fillStyle = '#85868e';
  c.font = `600 26px ${famille}`;
  c.fillText('ARTISTE DE L’ANNÉE', 80, y);
  c.fillStyle = '#f1f0ec';
  c.font = `700 64px ${famille}`;
  c.fillText((top.artists[0] && top.artists[0].name || '').slice(0, 22), 80, y + 76);
  y = 930;
  c.fillStyle = '#85868e';
  c.font = `600 26px ${famille}`;
  c.fillText('TITRE DE L’ANNÉE', 80, y);
  c.fillStyle = '#f1f0ec';
  c.font = `700 56px ${famille}`;
  c.fillText((top.tracks[0] && top.tracks[0].title || '').slice(0, 24), 80, y + 70);
  if (discoveries.revelation) {
    c.fillStyle = '#85868e';
    c.font = `500 30px ${famille}`;
    c.fillText(`Révélation : ${discoveries.revelation.name}`, 80, 1090);
  }
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
}

export function heures(minutes) {
  const m = Math.round(minutes || 0);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  const rest = m % 60;
  return rest ? `${h} h ${String(rest).padStart(2, '0')}` : `${h} h`;
}

// Une barre par période. Avec `onPick`, chaque barre est un bouton (le bilan de l’année ouvre le mois).
export function Barres({ values, labels, highlight, onPick }) {
  const max = Math.max(1, ...values);
  const style = (v) => ({ '--h': Math.round((v / max) * 100) + '%' });
  const cls = (i) => 'rec-bar' + (i === highlight ? ' on' : '');
  return html`<div class="rec-bars" role=${onPick ? 'group' : 'img'} aria-label=${labels.filter((_, i) => values[i] > 0).length + ' périodes avec écoute'}>
    ${values.map((v, i) => (onPick
      ? html`<button type="button" class=${cls(i)} key=${i} style=${style(v)} aria-label=${`${labels[i]} · ${heures(v)}`}
          title=${`${labels[i]} · ${heures(v)}`} onClick=${() => onPick(i)}></button>`
      : html`<div class=${cls(i)} key=${i} title=${`${labels[i]} · ${heures(v)}`} style=${style(v)}></div>`))}
  </div>`;
}

export function RecapView() {
  const annee = new Date().getFullYear();
  const { data, error, loading, reload } = useApi(`/api/stats?period=year&year=${annee}`);
  const [busy, setBusy] = useState(false);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;

  const { totals, top, shapes, discoveries, obsessions, period } = data;
  const premierArtiste = top.artists[0];
  const premierTitre = top.tracks[0];
  const vide = !totals.plays;

  const partager = async () => {
    const texte = `Mon année ${annee} sur Melos : ${heures(totals.minutes)} de musique, ${totals.plays} écoutes`
      + (premierArtiste ? `, ${premierArtiste.name} en tête` : '')
      + (premierTitre ? `, « ${premierTitre.title} » en boucle.` : '.');
    try {
      const blob = await poster(data, annee);
      const fichier = blob && new File([blob], `melos-${annee}.png`, { type: 'image/png' });
      if (fichier && navigator.canShare && navigator.canShare({ files: [fichier] })) {
        await navigator.share({ files: [fichier], title: `Mon année ${annee}`, text: texte });
      } else if (navigator.share) {
        await navigator.share({ title: `Mon année ${annee}`, text: texte });
      } else {
        await navigator.clipboard.writeText(texte);
        toast('Résumé copié');
      }
    } catch (err) { if (err && err.name !== 'AbortError') toastError(err); }
  };

  const creerPlaylist = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/stats/playlist', { year: annee });
      toast(r.created ? `Playlist « ${annee} » créée` : `Playlist « ${annee} » déjà là`);
      if (r.playlist_id) navigate('/playlist/' + r.playlist_id);
    } catch (err) { toastError(err); } finally { setBusy(false); }
  };

  const moisMax = shapes.months.indexOf(Math.max(...shapes.months));
  const heureMax = shapes.hours.indexOf(Math.max(...shapes.hours));

  return html`<div class="recap">
    <div class="rec-head">
      <div><div class="kind">Ton année</div><h1>${annee}</h1></div>
      <button class="icon-btn" aria-label="Partager le résumé" onClick=${partager}><${Icon} name="share" /></button>
    </div>
    ${period.partial && html`<p class="muted small">Année en cours : ${period.days_covered} jours comptés.</p>`}

    ${vide ? html`<div class="rec-card"><p class="muted">Aucune écoute en ${annee} pour l’instant. Le bilan se remplira tout seul.</p></div>` : html`
      <div class="rec-card rec-hero">
        <div class="rec-big">${heures(totals.minutes)}</div>
        <div class="rec-label">de musique</div>
        <div class="rec-row">
          <span>${plural(totals.plays, 'écoute', 'écoutes')}</span><i>·</i>
          <span>${plural(totals.artists, 'artiste', 'artistes')}</span><i>·</i>
          <span>${plural(totals.tracks, 'titre', 'titres')}</span>
        </div>
      </div>

      ${premierArtiste && html`<a class="rec-card rec-top" href=${link('/artiste/' + premierArtiste.id)}>
        <${Visuel} src=${premierArtiste.image || premierArtiste.cover} title=${premierArtiste.name} seed=${premierArtiste.name} />
        <div class="txt"><div class="rec-label">Artiste de l’année</div><div class="rec-name">${premierArtiste.name}</div>
          <div class="muted small">${plural(premierArtiste.plays, 'écoute', 'écoutes')} · ${heures(premierArtiste.minutes)}</div></div>
      </a>`}

      ${premierTitre && html`<a class="rec-card rec-top" href=${link('/album/' + (premierTitre.album_id || ''))}>
        <${Visuel} src=${premierTitre.cover} title=${premierTitre.title} seed=${premierTitre.album || premierTitre.artist} />
        <div class="txt"><div class="rec-label">Titre de l’année</div><div class="rec-name">${premierTitre.title}</div>
          <div class="muted small">${premierTitre.artist} · ${plural(premierTitre.plays, 'écoute', 'écoutes')}</div></div>
      </a>`}

      ${discoveries.revelation && (!premierArtiste || discoveries.revelation.name !== premierArtiste.name) && html`<div class="rec-card">
        <div class="rec-label">Ta révélation</div>
        <div class="rec-top-inline">
          <${Visuel} src=${discoveries.revelation.cover} title=${discoveries.revelation.name} seed=${discoveries.revelation.name} />
          <div><div class="rec-name">${discoveries.revelation.name}</div>
            <div class="muted small">${plural(discoveries.tracks, 'titre découvert', 'titres découverts')} cette année</div></div>
        </div>
      </div>`}

      <div class="rec-card">
        <div class="rec-label">Tes habitudes</div>
        <div class="rec-line"><b>${Math.round((discoveries.tracks / Math.max(1, totals.tracks)) * 100)} %</b>
          <span>de tes titres étaient des découvertes</span></div>
        <div class="rec-line"><b>${plural(totals.streak, 'jour', 'jours')}</b>
          <span>d’affilée en ce moment · record ${plural(totals.longest_streak, 'jour', 'jours')}</span></div>
      </div>

      <div class="rec-card">
        <div class="rec-label">Tes mois</div>
        <${Barres} values=${shapes.months} highlight=${moisMax} labels=${MOIS}
          onPick=${(i) => navigate(`/mois/${annee}-${String(i + 1).padStart(2, '0')}`)} />
        <div class="rec-axis">${MOIS_COURT.map((m, i) => html`<span key=${i}>${m}</span>`)}</div>
        <div class="muted small">Le plus écouté : ${MOIS[moisMax]}</div>
      </div>

      <div class="rec-card">
        <div class="rec-label">Un artiste par mois</div>
        <div class="rec-chips">${shapes.monthly_artists.map((a, i) => html`
          <span class=${'rec-chip' + (a ? '' : ' off')} key=${i}><b>${MOIS_COURT[i]}</b>${a ? a.name : '—'}</span>`)}
        </div>
      </div>

      <div class="rec-card">
        <div class="rec-label">Tes heures</div>
        <${Barres} values=${shapes.hours} highlight=${heureMax}
          labels=${Array.from({ length: 24 }, (_, h) => `${h} h`)} />
        <div class="rec-axis"><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>23 h</span></div>
        <div class="muted small">Tu écoutes surtout vers ${heureMax} h · ${Math.round(shapes.weekend_share * 100)} % le week-end</div>
      </div>

      ${obsessions.length > 0 && html`<div class="rec-card">
        <div class="rec-label">Tes obsessions</div>
        <div class="list plain">${obsessions.map((o) => html`<div class="li" key=${o.id}>
          <${Visuel} src=${o.cover} title=${o.title} seed=${o.artist} />
          <div class="txt"><div class="t">${o.title}</div><div class="s">${o.artist} · ${o.plays} fois le ${o.day.slice(8)}/${o.day.slice(5, 7)}</div></div>
        </div>`)}</div>
      </div>`}

      <button class="btn btn-primary rec-cta" onClick=${creerPlaylist} disabled=${busy}>
        <${Icon} name="list-plus" /><${BusyLabel} busy=${busy} idle=${`Créer la playlist « ${annee} »`} active="Création…" />
      </button>
    `}
  </div>`;
}
