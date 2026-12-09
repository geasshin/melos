// VUE DORMANTE. Sortie de static/js/views/ le 9 décembre 2026 (décision H6 : aucune statistique
// d’écoute dans l’interface) et gardée telle quelle pour le récap de décembre (D12, docs/ROADMAP.md).
// Rien ne l’importe ni ne la sert : ses imports relatifs (../h.js, ../ui.js…) visent static/js/ et ne
// se résolvent qu’une fois le fichier remis dans static/js/views/. Sa feuille est docs/wrapped/bilan.css.
// Ton mois : le bilan d’un mois, jour par jour. Même calcul que l’année (melos/stats.py), mêmes
// cartes que le bilan (recap.js) ; ce qui change : un sélecteur de mois, la courbe des jours, et le
// classement des cinq titres à la place du seul « titre de l’année ».
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { useApi, Loader, ErrorNotice, BusyLabel } from '../ui.js';
import { link, navigate } from '../router.js';
import { toast, toastError } from '../store.js';
import { api } from '../api.js';
import { plural } from '../fmt.js';
import { Visuel, Barres, MOIS, heures } from './recap.js';

const pad = (n) => String(n).padStart(2, '0');
const key = (y, m) => `${y}-${pad(m)}`;            // m de 1 à 12

function shift(month, delta) {
  const [y, m] = month.split('-').map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return key(d.getFullYear(), d.getMonth() + 1);
}

export function MonthView({ params }) {
  const now = new Date();
  const current = key(now.getFullYear(), now.getMonth() + 1);
  const month = /^\d{4}-\d{2}$/.test(params.month || '') ? params.month : current;
  const [y, m] = month.split('-').map(Number);
  const { data, error, loading, reload } = useApi(`/api/stats?month=${month}`);
  const [busy, setBusy] = useState(false);
  const name = MOIS[m - 1];
  const Name = name.charAt(0).toUpperCase() + name.slice(1);
  const titre = Name + (y !== now.getFullYear() ? ' ' + y : '');
  const playlistName = `${Name} ${y}`;          // le nom que le serveur donne à la playlist
  const prev = shift(month, -1);
  const next = shift(month, 1);
  const hasNext = next <= current;

  // Les flèches partagent la ligne du titre : alignées sur lui, pas sur le bloc étiquette + titre.
  const head = html`<div class="rec-head month-head">
    <div class="kind">Ton mois</div>
    <div class="month-title"><h1>${titre}</h1>
    <div class="rec-nav">
      <a class="icon-btn solid" href=${link('/mois/' + prev)} aria-label=${'Mois précédent : ' + MOIS[Number(prev.slice(5)) - 1]}><${Icon} name="chevron-left" /></a>
      ${hasNext ? html`<a class="icon-btn solid" href=${link('/mois/' + next)} aria-label=${'Mois suivant : ' + MOIS[Number(next.slice(5)) - 1]}><${Icon} name="chevron-right" /></a>`
        : html`<button class="icon-btn solid" disabled aria-label="Mois suivant"><${Icon} name="chevron-right" /></button>`}
    </div></div>
  </div>`;

  if (loading && !data) return html`<div class="recap">${head}<${Loader} /></div>`;
  if (error && !data) return html`<div class="recap">${head}<${ErrorNotice} error=${error} retry=${reload} /></div>`;

  const { totals, top, shapes, discoveries, obsessions } = data;
  const days = shapes.days || [];
  const premierArtiste = top.artists[0];
  const enCours = month === current;
  const joursComptes = enCours ? now.getDate() : days.length;
  const jourMax = days.indexOf(Math.max(...days));
  const libelleJour = (i) => new Date(y, m - 1, i + 1, 12).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric' });
  const milieu = Math.ceil(days.length / 2);

  const creerPlaylist = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/stats/playlist', { month });
      toast(r.created ? `Playlist « ${playlistName} » créée` : `Playlist « ${playlistName} » déjà là`);
      if (r.playlist_id) navigate('/playlist/' + r.playlist_id);
    } catch (err) { toastError(err); } finally { setBusy(false); }
  };

  if (!totals.plays) {
    return html`<div class="recap">${head}
      <div class="rec-card"><p class="muted">Aucune écoute en ${name} ${y}.</p></div></div>`;
  }

  return html`<div class="recap">${head}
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
      <div class="txt"><div class="rec-label">Artiste du mois</div><div class="rec-name">${premierArtiste.name}</div>
        <div class="muted small">${plural(premierArtiste.plays, 'écoute', 'écoutes')} · ${heures(premierArtiste.minutes)}</div></div>
    </a>`}

    ${top.tracks.length > 0 && html`<div class="rec-card">
      <div class="rec-label">Tes titres du mois</div>
      <div class="rec-rank">${top.tracks.map((t) => html`<a class="li" key=${t.id} href=${t.album_id ? link('/album/' + t.album_id) : null}>
        <${Visuel} src=${t.cover} title=${t.title} seed=${t.album || t.artist} />
        <div class="txt"><div class="t">${t.title}</div><div class="s">${t.artist} · ${plural(t.plays, 'écoute', 'écoutes')}</div></div>
      </a>`)}</div>
    </div>`}

    <div class="rec-card rec-days">
      <div class="rec-label">Tes jours</div>
      <${Barres} values=${days} highlight=${jourMax} labels=${days.map((_, i) => libelleJour(i))} />
      <div class="rec-axis"><span>1</span><span>${milieu}</span><span>${days.length}</span></div>
      <div class="muted small">Le plus chargé : ${libelleJour(jourMax)}</div>
    </div>

    <div class="rec-card">
      <div class="rec-label">Tes habitudes</div>
      <div class="rec-line"><b>${totals.days}</b><span>${totals.days > 1 ? 'jours' : 'jour'} de musique sur ${joursComptes}</span></div>
      ${totals.longest_streak > 1 && html`<div class="rec-line"><b>${plural(totals.longest_streak, 'jour', 'jours')}</b><span>d’affilée, ta plus longue série du mois</span></div>`}
      <div class="rec-line"><b>${Math.round((discoveries.tracks / Math.max(1, totals.tracks)) * 100)} %</b>
        <span>de tes titres étaient des découvertes</span></div>
    </div>

    ${discoveries.revelation && (!premierArtiste || discoveries.revelation.name !== premierArtiste.name) && html`<div class="rec-card">
      <div class="rec-label">Ta révélation</div>
      <div class="rec-top-inline">
        <${Visuel} src=${discoveries.revelation.cover} title=${discoveries.revelation.name} seed=${discoveries.revelation.name} />
        <div><div class="rec-name">${discoveries.revelation.name}</div>
          <div class="muted small">${plural(discoveries.tracks, 'titre découvert', 'titres découverts')} ce mois-ci</div></div>
      </div>
    </div>`}

    <div class="rec-card">
      <div class="rec-label">Tes heures</div>
      <${Barres} values=${shapes.hours} highlight=${shapes.hours.indexOf(Math.max(...shapes.hours))}
        labels=${Array.from({ length: 24 }, (_, h) => `${h} h`)} />
      <div class="rec-axis"><span>0 h</span><span>6 h</span><span>12 h</span><span>18 h</span><span>23 h</span></div>
      <div class="muted small">Tu écoutes surtout vers ${shapes.hours.indexOf(Math.max(...shapes.hours))} h · ${Math.round(shapes.weekend_share * 100)} % le week-end</div>
    </div>

    ${obsessions.length > 0 && html`<div class="rec-card">
      <div class="rec-label">Tes obsessions</div>
      <div class="rec-list">${obsessions.map((o) => html`<div class="li" key=${o.id + o.day}>
        <${Visuel} src=${o.cover} title=${o.title} seed=${o.artist} />
        <div class="txt"><div class="t">${o.title}</div><div class="s">${o.artist} · ${o.plays} fois le ${Number(o.day.slice(8))}</div></div>
      </div>`)}</div>
    </div>`}

    <button class="btn btn-primary rec-cta" onClick=${creerPlaylist} disabled=${busy}>
      <${Icon} name="list-plus" /><${BusyLabel} busy=${busy} idle=${`Créer la playlist « ${playlistName} »`} active="Création…" />
    </button>
  </div>`;
}
