// Pictogrammes dessinés pour Melos : grille 24 px, trait 2 px, extrémités arrondies.
import { html } from './h.js';

const S = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';
const F = 'fill="currentColor"';

const ICONS = {
  home: [F, '<path d="M3.5 10.6 12 3.8l8.5 6.8V20a1 1 0 0 1-1 1h-5v-6.2h-5V21h-5a1 1 0 0 1-1-1z"/>'],
  'home-line': [S, '<path d="M4 10.8 12 4.5l8 6.3V20h-5v-6h-6v6H4z"/>'],
  search: [S, '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>'],
  radar: [S, '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/><circle cx="12" cy="12" r="1" fill="currentColor"/>'],
  play: [F, '<path d="M7.5 4.8v14.4a1 1 0 0 0 1.5.86l11.6-7.2a1 1 0 0 0 0-1.72L9 3.94a1 1 0 0 0-1.5.86z"/>'],
  pause: [F, '<rect x="6" y="4.5" width="4.2" height="15" rx="1.2"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.2"/>'],
  next: [F, '<path d="M4.5 5.6v12.8a1 1 0 0 0 1.53.85l9.6-6.4a1 1 0 0 0 0-1.7l-9.6-6.4a1 1 0 0 0-1.53.85z"/><rect x="17" y="4.5" width="2.6" height="15" rx="1.2"/>'],
  prev: [F, '<path d="M19.5 5.6v12.8a1 1 0 0 1-1.53.85l-9.6-6.4a1 1 0 0 1 0-1.7l9.6-6.4a1 1 0 0 1 1.53.85z"/><rect x="4.4" y="4.5" width="2.6" height="15" rx="1.2"/>'],
  shuffle: [S, '<path d="M16 4h4v4M20 4l-6.5 6.5M4 20l5.5-5.5M16 20h4v-4M20 20 4 4"/>'],
  repeat: [S, '<path d="M17 2.5 20 5.5l-3 3"/><path d="M4 11.5V10a4.5 4.5 0 0 1 4.5-4.5H20"/><path d="M7 21.5 4 18.5l3-3"/><path d="M20 12.5V14a4.5 4.5 0 0 1-4.5 4.5H4"/>'],
  'repeat-one': [S, '<path d="M17 2.5 20 5.5l-3 3"/><path d="M4 11.5V10a4.5 4.5 0 0 1 4.5-4.5H20"/><path d="M7 21.5 4 18.5l3-3"/><path d="M20 12.5V14a4.5 4.5 0 0 1-4.5 4.5H4"/><path d="M11.2 10.2 12.5 9.5v5" stroke-width="1.8"/>'],
  heart: [S, '<path d="M12 20.3s-7.6-4.6-7.6-10.4A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 7.6 2.6c0 5.8-7.6 10.4-7.6 10.4z"/>'],
  eye: [S, '<path d="M2.6 12S6.4 5.5 12 5.5 21.4 12 21.4 12 17.6 18.5 12 18.5 2.6 12 2.6 12z"/><circle cx="12" cy="12" r="3.2"/>'],
  'eye-off': [S, '<path d="M9.6 5.9A9.7 9.7 0 0 1 12 5.5c5.6 0 9.4 6.5 9.4 6.5a17 17 0 0 1-3.1 4.1"/><path d="M6.3 6.6A17.4 17.4 0 0 0 2.6 12s3.8 6.5 9.4 6.5a9.9 9.9 0 0 0 3.6-.7"/><path d="M10 10a2.9 2.9 0 0 0 4.1 4.1"/><path d="m3.5 3.5 17 17"/>'],
  'heart-off': [S, '<path d="M12 20.3s-7.6-4.6-7.6-10.4A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 7.6 2.6c0 5.8-7.6 10.4-7.6 10.4z"/><path d="M4.5 4.5l15 15"/>'],
  'heart-fill': [F, '<path d="M12 20.8s-8.1-4.9-8.1-11a4.7 4.7 0 0 1 8.1-3.2 4.7 4.7 0 0 1 8.1 3.2c0 6.1-8.1 11-8.1 11z"/>'],
  more: [F, '<circle cx="5" cy="12" r="1.9"/><circle cx="12" cy="12" r="1.9"/><circle cx="19" cy="12" r="1.9"/>'],
  plus: [S, '<path d="M12 5v14M5 12h14"/>'],
  check: [S, '<path d="m5 12.5 4.5 4.5L19 7.5"/>'],
  'check-circle': [S, '<circle cx="12" cy="12" r="9"/><path d="m8 12.2 2.8 2.8L16.2 9.6"/>'],
  // Le bac de ce qui arrive : l’entrée de l’écran Téléchargements. La flèche de téléchargement
  // n’existe plus dans le langage visuel (deux effets : écouter, aimer).
  inbox: [S, '<path d="M4 13.5 6.2 5.6a1.5 1.5 0 0 1 1.4-1.1h8.8a1.5 1.5 0 0 1 1.4 1.1L20 13.5V18a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18z"/><path d="M4 13.5h4.5l1.2 2h4.6l1.2-2H20"/>'],
  close: [S, '<path d="M6 6l12 12M18 6 6 18"/>'],
  'chevron-down': [S, '<path d="m6 9 6 6 6-6"/>'],
  'chevron-left': [S, '<path d="m15 5-7 7 7 7"/>'],
  'chevron-right': [S, '<path d="m9 5 7 7-7 7"/>'],
  queue: [S, '<path d="M4 6h11M4 11h11M4 16h7"/><path d="M16 14.5v6l4.5-3z" fill="currentColor"/>'],
  'play-next': [S, '<path d="M4 6h11M4 11h7M4 16h7"/><path d="M14 13l5 3-5 3z" fill="currentColor"/>'],
  'list-plus': [S, '<path d="M4 6h12M4 11h12M4 16h7M17 14v6M14 17h6"/>'],
  share: [S, '<path d="M12 15V3M8 7l4-4 4 4M5 13v6h14v-6"/>'],
  volume: [S, '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor" stroke-linejoin="round"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11"/>'],
  'volume-off': [S, '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" fill="currentColor"/><path d="m16 9.5 5 5M21 9.5l-5 5"/>'],
  settings: [S, '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'],
  folder: [S, '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>'],
  trash: [S, '<path d="M4.5 7h15M10 11v6M14 11v6M6.5 7l1 12a2 2 0 0 0 2 1.8h5a2 2 0 0 0 2-1.8l1-12M9.5 7V4.5h5V7"/>'],
  edit: [S, '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>'],
  grip: [F, '<circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/>'],
  up: [S, '<path d="m6 14 6-6 6 6"/>'],
  down: [S, '<path d="m6 10 6 6 6-6"/>'],
  disc: [S, '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.5"/>'],
  user: [S, '<circle cx="12" cy="8.5" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>'],
  // Paroles : une bulle de texte, distincte de la note de musique qui désigne un morceau.
  lyrics: [S, '<path d="M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-8.5L6 20v-3.5H5A1.5 1.5 0 0 1 3.5 15V6A1.5 1.5 0 0 1 5 4.5z"/><path d="M8 9h8M8 12.5h5"/>'],
  note: [S, '<path d="M9 18V5.5l10-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>'],
  refresh: [S, '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4.5V11h-6.5"/>'],
  warning: [S, '<path d="M12 4 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.3"/>'],
  info: [S, '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.3"/>'],
  link: [S, '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>'],
  file: [S, '<path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5z"/><path d="M14 3.5v5h5"/>'],
  phone: [S, '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>'],
  expand: [S, '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>'],
  'arrow-left': [S, '<path d="M19 12H5m6-6-6 6 6 6"/>'],
  'arrow-right': [S, '<path d="M5 12h14m-6-6 6 6-6 6"/>'],
  sort: [S, '<path d="M7 4v16m0 0-3-3m3 3 3-3M17 20V4m0 0-3 3m3-3 3 3"/>'],
  spotify: [S, '<circle cx="12" cy="12" r="9"/><path d="M7.5 9.5c3-1 6.5-.7 9.2.8M8 12.6c2.4-.7 5-.4 7.2.8M8.6 15.5c1.8-.4 3.7-.2 5.3.6"/>'],
  bell: [S, '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0"/>'],
  'bell-on': [F, '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2.2 2.2 0 0 0 4 0" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'],
  wave: [S, '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2"/>'],
  clock: [S, '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'],
  lock: [S, '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'],
};


export function Icon({ name, label, class: cls }) {
  const def = ICONS[name] || ICONS.note;
  return html`<svg viewBox="0 0 24 24" class=${cls || ''} aria-hidden=${label ? undefined : 'true'} role=${label ? 'img' : undefined}
    aria-label=${label || undefined} dangerouslySetInnerHTML=${{ __html: def[1] }} ...${attrs(def[0])}></svg>`;
}

function attrs(str) {
  const out = {};
  str.replace(/([\w-]+)="([^"]*)"/g, (_, k, v) => { out[k] = v; return ''; });
  return out;
}
