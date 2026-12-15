// The download queue: sections, cards and stream lists.
// Cards are created once and then updated, so focus, hover and clicks survive
// the refresh. All text goes through textContent: titles come from the web.

import { request } from './api.js';
import { cutTask } from './editor.js';
import * as fmt from './format.js';
import { confirm, toast } from './toast.js';

const list = document.getElementById('queue-list');
const empty = document.getElementById('queue-empty');
const cards = new Map(); // job id -> { el, job }
const expanded = new Set();

// Full class names, because Tailwind only keeps classes it can find as text.
const LOOK = {
  running: { text: 'text-status-downloading', bg: 'bg-status-downloading', on: 'text-dark-on-primary', dot: 'sync' },
  queued: { text: 'text-status-idle', bg: 'bg-status-idle', on: 'text-dark-on-primary', dot: 'schedule' },
  paused: { text: 'text-dark-outline', bg: 'bg-dark-outline', on: 'text-dark-surface-container-lowest', dot: 'pause' },
  failed: { text: 'text-status-error', bg: 'bg-status-error', on: 'text-dark-on-error', dot: 'priority_high' },
  finished: { text: 'text-status-complete', bg: 'bg-status-complete', on: 'text-dark-on-primary', dot: 'check' },
};
const SECTION_OF = {
  resolving: 'running', running: 'running', queued: 'queued', paused: 'paused', failed: 'failed', done: 'finished',
};
const SECTION_NAMES = { running: 'Running', queued: 'Queued', paused: 'Paused', failed: 'Failed', finished: 'Finished' };

const icon = (name, cls = 'text-headline-md') =>
  `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;
const action = (name, symbol, label, cls) => `
  <button type="button" data-action="${name}" aria-label="${label}" title="${label}" class="inline-flex items-center justify-center w-8 h-8 rounded bg-dark-surface-container-high border ${cls}">${icon(symbol)}</button>`;
const NEUTRAL = 'border-dark-outline-variant text-dark-on-surface';

const CARD = `
  <div class="flex items-start justify-between gap-gutter-md">
    <div class="flex items-start gap-gutter-md flex-1 min-w-0">
      <div data-part="badge" class="w-10 h-10 rounded bg-dark-surface-container-high border border-dark-outline-variant flex items-center justify-center shrink-0">
        <span data-part="icon" class="material-symbols-outlined" aria-hidden="true"></span>
      </div>
      <div class="flex flex-col gap-gutter-xs min-w-0">
        <div class="flex flex-wrap items-center gap-gutter-sm">
          <h4 data-part="title" class="font-title text-title-md break-words min-w-0"></h4>
          <span data-part="tag" class="px-gutter-sm py-0.5 rounded-full bg-dark-surface-container-high text-label-sm font-mono"></span>
        </div>
        <p data-part="detail" class="font-mono text-mono-sm break-words"></p>
      </div>
    </div>
    <div class="flex items-center gap-gutter-sm shrink-0 ml-auto">
      <span data-part="info" class="font-mono text-mono-sm tabular-nums"></span>
      <button type="button" data-action="streams" class="inline-flex items-center gap-gutter-xs px-gutter-sm py-1 rounded bg-dark-surface-container-high border border-dark-outline-variant text-label-sm text-dark-on-surface-variant hover:border-status-downloading" aria-expanded="false">
        <span data-part="streams-label"></span>
        <span data-part="streams-arrow" class="material-symbols-outlined text-body-md" aria-hidden="true">expand_more</span>
      </button>
      ${action('pause', 'pause', 'Pause', `${NEUTRAL} hover:border-status-paused`)}
      ${action('resume', 'play_arrow', 'Resume', `${NEUTRAL} hover:border-status-downloading`)}
      ${action('retry', 'refresh', 'Retry failed', `${NEUTRAL} hover:border-status-downloading`)}
      ${action('cut', 'content_cut', 'Cut segments', `${NEUTRAL} hover:border-status-downloading`)}
      ${action('open', 'folder_open', 'Open folder', `${NEUTRAL} hover:border-status-complete hover:text-status-complete`)}
      ${action('remove', 'close', 'Cancel download', 'border-status-error text-status-error hover:bg-status-error/10')}
    </div>
  </div>
  <div data-part="progress" class="flex items-center gap-gutter-md py-1 px-2.5">
    <div class="relative flex-1 h-2 rounded-full bg-dark-surface-container-lowest">
      <div data-part="fill" class="h-full rounded-full transition-all duration-300"></div>
      <span data-part="dot" class="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-5 h-5 rounded-full flex items-center justify-center shadow transition-all duration-300">
        <span data-part="dot-icon" class="material-symbols-outlined text-body-sm" aria-hidden="true"></span>
      </span>
    </div>
    <span data-part="percent" class="font-mono text-mono-sm tabular-nums w-12 text-right"></span>
  </div>
  <div data-part="streams" hidden class="pl-gutter-lg pt-gutter-xs pr-gutter-sm border-t border-dark-outline-variant/40 flex flex-col gap-gutter-xs max-h-64 overflow-y-auto tempest-scroll"></div>`;

function setText(el, text) {
  if (el.textContent !== text) el.textContent = text;
}

/** Replace the colour classes a previous state left behind. */
function setLook(el, ...classes) {
  const wanted = classes.filter(Boolean);
  if (el.dataset.look === wanted.join(' ')) return;
  if (el.dataset.look) el.classList.remove(...el.dataset.look.split(' '));
  if (wanted.length) el.classList.add(...wanted);
  el.dataset.look = wanted.join(' ');
}

// Sections --------------------------------------------------------------

const sections = Object.fromEntries(Object.keys(SECTION_NAMES).map((key) => {
  const el = document.createElement('div');
  el.className = 'flex flex-col gap-gutter-sm';
  el.hidden = true;
  el.innerHTML = `
    <button type="button" class="w-full flex flex-col items-start cursor-pointer" aria-expanded="true">
      <span class="w-full flex items-center gap-gutter-sm">
        <span data-part="name" class="text-label-sm font-mono uppercase tracking-wider ${LOOK[key].text}"></span>
        <span class="flex-1 h-px bg-dark-outline-variant"></span>
      </span>
      ${icon('expand_more', `fold-arrow text-body-md transition-transform duration-state-change ${LOOK[key].text}`)}
    </button>
    <div data-part="items" class="flex flex-col gap-gutter-md"></div>`;
  const button = el.querySelector('button');
  const items = el.querySelector('[data-part="items"]');
  button.addEventListener('click', () => {
    items.hidden = !items.hidden;
    button.setAttribute('aria-expanded', String(!items.hidden));
    button.querySelector('.fold-arrow').classList.toggle('rotate-180', items.hidden);
  });
  list.append(el);
  return [key, { el, items, name: el.querySelector('[data-part="name"]') }];
}));

// Cards -----------------------------------------------------------------

function createCard(id) {
  const el = document.createElement('article');
  el.innerHTML = CARD;
  const card = { el, job: null, parts: {}, actions: {} };
  el.querySelectorAll('[data-part]').forEach((part) => { card.parts[part.dataset.part] = part; });
  el.querySelectorAll('[data-action]').forEach((btn) => {
    card.actions[btn.dataset.action] = btn;
    btn.addEventListener('click', () => ACTIONS[btn.dataset.action](card.job));
  });
  cards.set(id, card);
  return card;
}

const ACTIONS = {
  pause: (job) => request('pause', job.id),
  resume: (job) => request('resume', job.id),
  retry: (job) => request('retry', job.id),
  open: (job) => request('open_folder', job.id),
  cut: (job) => {
    if (job.file) {
      cutTask(job.file);
      return;
    }
    expanded.add(job.id);
    toast('Choose a file from the list with the scissors next to it');
  },
  streams: (job) => {
    if (!expanded.delete(job.id)) expanded.add(job.id);
  },
  remove: async (job) => {
    const done = job.state === 'done';
    const confirmed = await confirm(done ? {
      title: 'Remove from List?',
      text: `Remove "${job.title}" from the list? The downloaded files stay on your disk.`,
      keep: 'Keep in List',
      proceed: 'Remove',
    } : job.mode === 'cut' ? {
      title: 'Cancel Cut?',
      text: `Cancel cutting "${job.title}"? The original file stays unchanged.`,
      keep: 'Keep Cutting',
      proceed: 'Cancel Cut',
    } : {
      title: 'Cancel Download?',
      text: `Cancel "${job.title}" and discard partial files? Files that are already finished stay on your disk.`,
      keep: 'Keep Downloading',
      proceed: 'Cancel Download',
    });
    if (!confirmed) return;
    await request('remove', job.id);
    toast(done ? 'Removed from the list'
      : `${job.mode === 'cut' ? 'Cut' : 'Download'} cancelled and removed from the queue`);
  },
};

function cardIcon(job, section) {
  if (section === 'failed') return job.network ? 'wifi_off' : 'warning';
  if (job.mode === 'cut') return 'content_cut';
  if (job.mode === 'youtube') return 'smart_display';
  return job.playlist ? 'queue_music' : 'music_note';
}

function tagText(job, section) {
  if (job.state === 'resolving') return 'Reading link';
  if (section === 'failed') return job.network ? 'Network Disconnected' : 'Failed';
  if (section === 'paused') return `Paused · ${job.quality}`;
  if (section === 'finished') return `Complete · ${job.quality}`;
  return job.quality;
}

function detailText(job, section) {
  if (section === 'failed') {
    const count = job.count > 1 ? `${job.failed} of ${job.count} failed · ` : '';
    return `Error: ${count}${job.error}`;
  }
  if (job.notice) return job.notice;
  if (!job.folder) return 'Fetching title and tracks...';
  const progress = job.count > 1 && section !== 'finished' ? ` · ${job.done}/${job.count} files` : '';
  return `Folder: ${job.folder}${progress}`;
}

function infoText(job, section) {
  if (job.state === 'resolving' || section === 'queued') return '';
  if (section === 'running') {
    if (job.speed >= 1) return `${fmt.speed(job.speed)} · ${fmt.duration(job.eta)}`;
    return job.stage || 'Working';
  }
  if (job.mode === 'cut') return '';
  if (section === 'finished') return job.downloaded ? fmt.bytes(job.downloaded) : 'Already there';
  return job.size ? `${fmt.bytes(job.downloaded)} / ${fmt.bytes(job.size)}` : '';
}

function streamInfo(stream) {
  switch (stream.state) {
    case 'done': return stream.note ? `Done · ${stream.note}` : '100% · Done';
    case 'failed': return stream.error;
    case 'running': return `${fmt.percent(stream.progress)} · ${
      stream.stage === 'Downloading' ? fmt.speed(stream.speed) : stream.stage || 'Pausing'}`;
    default: return stream.progress ? `${fmt.percent(stream.progress)} · Waiting` : 'Waiting';
  }
}

function streamColor(stream) {
  if (stream.state === 'done') return 'text-status-complete';
  if (stream.state === 'failed') return 'text-status-error';
  if (stream.state === 'queued') return 'text-dark-outline';
  return stream.video ? 'text-status-downloading' : 'text-neon-violet';
}

function showStreams(box, streams) {
  while (box.children.length > streams.length) box.lastElementChild.remove();
  streams.forEach((stream, index) => {
    let row = box.children[index];
    if (!row) {
      row = document.createElement('div');
      row.className = 'flex items-center justify-between gap-gutter-md font-mono text-mono-sm shrink-0';
      row.innerHTML = '<span class="truncate flex-1"></span><span class="tabular-nums truncate shrink-0 max-w-[60%]"></span>'
        + '<button type="button" title="Cut segments" aria-label="Cut segments" class="inline-flex shrink-0 text-dark-on-surface-variant hover:text-status-downloading">'
        + `${icon('content_cut', 'text-body-md')}</button>`;
      row.children[2].addEventListener('click', (event) => cutTask(event.currentTarget.dataset.task));
      box.append(row);
    }
    const [name, info, cut] = row.children;
    cut.dataset.task = stream.id;
    cut.hidden = stream.state !== 'done';
    setText(name, `${String(index + 1).padStart(2, '0')}. ${stream.name}`);
    name.title = stream.match ? `YouTube source: ${stream.match}` : stream.name;
    setText(info, streamInfo(stream));
    info.title = info.textContent;
    setLook(info, streamColor(stream));
    setLook(name, stream.state === 'running' ? 'text-dark-on-surface' : 'text-dark-on-surface-variant');
  });
}

function showCard(card, job, section) {
  const { el, parts, actions } = card;
  const look = LOOK[section];
  const gray = section === 'paused';
  const failed = section === 'failed';
  card.job = job;

  el.className = 'p-gutter-md rounded-md border flex flex-col gap-gutter-sm '
    + (gray ? 'bg-dark-surface-container-lowest border-dark-outline-variant/60'
      : `bg-dark-surface-container ${failed ? 'border-status-error/60' : 'border-dark-outline-variant'}`);

  setText(parts.icon, cardIcon(job, section));
  // Finished items keep the icon they had while running.
  const typeLook = job.mode === 'youtube' ? 'text-neon-violet' : 'text-status-downloading';
  setLook(parts.icon, section === 'running' || section === 'finished' ? typeLook : look.text);
  setText(parts.title, job.title + (job.playlist && job.mode === 'music' ? ` (${job.count} Tracks)` : ''));
  setLook(parts.title, gray || failed ? look.text : 'text-dark-on-surface');
  setText(parts.tag, tagText(job, section));
  setLook(parts.tag, look.text);
  setText(parts.detail, detailText(job, section));
  setLook(parts.detail, gray || failed ? look.text : 'text-dark-on-surface-variant');
  setText(parts.info, infoText(job, section));
  setLook(parts.info, gray || section === 'finished' ? look.text : 'text-dark-on-surface');

  const width = `${job.progress * 100}%`;
  parts.progress.hidden = !job.count;
  parts.fill.style.width = width;
  parts.dot.style.left = width;
  setLook(parts.fill, look.bg);
  setLook(parts.dot, look.bg, look.on);
  setText(parts['dot-icon'], failed && job.network ? 'wifi_off' : look.dot);
  parts['dot-icon'].classList.toggle('spin', section === 'running');
  setText(parts.percent, fmt.percent(job.progress));
  setLook(parts.percent, section === 'running' || section === 'queued' ? 'text-dark-on-surface' : look.text);

  const open = expanded.has(job.id);
  actions.streams.hidden = !job.count;
  actions.streams.setAttribute('aria-expanded', String(open));
  setText(parts['streams-label'], `Streams (${job.count})`);
  parts['streams-arrow'].classList.toggle('rotate-180', open);
  parts.streams.hidden = !open || !job.streams;
  if (job.streams) showStreams(parts.streams, job.streams);

  actions.pause.hidden = section !== 'running' && section !== 'queued';
  actions.resume.hidden = section !== 'paused';
  actions.retry.hidden = section !== 'failed';
  actions.cut.hidden = !job.done || (section !== 'finished' && !failed);
  actions.open.hidden = section !== 'finished' && !(failed && job.done);
  const removeLabel = section === 'finished' ? 'Remove from list' : 'Cancel download';
  setText(actions.remove.firstElementChild, section === 'finished' ? 'delete' : 'close');
  actions.remove.title = removeLabel;
  actions.remove.setAttribute('aria-label', removeLabel);
}

// Public ----------------------------------------------------------------

export const expandedIds = () => [...expanded];

export function initQueue() {
  document.getElementById('clear-done-btn').addEventListener('click', async () => {
    const count = await request('clear_finished');
    if (count) toast(`Cleared ${count} finished ${count === 1 ? 'download' : 'downloads'} from the queue`);
  });
}

export function showQueue(jobs) {
  const present = new Set(jobs.map((job) => job.id));
  for (const [id, card] of cards) {
    if (!present.has(id)) {
      card.el.remove();
      cards.delete(id);
      expanded.delete(id);
    }
  }
  const position = Object.fromEntries(Object.keys(sections).map((key) => [key, 0]));
  for (const job of jobs) {
    const key = SECTION_OF[job.state];
    const card = cards.get(job.id) ?? createCard(job.id);
    showCard(card, job, key);
    const { items } = sections[key];
    const here = items.children[position[key]];
    if (here !== card.el) items.insertBefore(card.el, here ?? null);
    position[key] += 1;
  }
  for (const [key, { el, name }] of Object.entries(sections)) {
    el.hidden = position[key] === 0;
    setText(name, `${SECTION_NAMES[key]} (${position[key]})`);
  }
  empty.hidden = jobs.length > 0;
  setText(document.getElementById('queue-count-label'), `${jobs.length} ${jobs.length === 1 ? 'item' : 'items'}`);
  document.getElementById('clear-done-btn').disabled = position.finished === 0;
}
