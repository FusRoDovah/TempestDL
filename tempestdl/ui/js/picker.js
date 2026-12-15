// Choosing playlists of a Spotify profile. All text goes through textContent.

import { call } from './api.js';
import { closePanel, openPanel } from './panel.js';
import { toast } from './toast.js';

const $ = (id) => document.getElementById(id);
const panel = $('picker-panel');
const list = $('picker-list');
const search = $('picker-search');
const all = $('picker-all');

let rows = []; // { playlist, el, box }
let front = false;

const ROW = `
  <input type="checkbox" class="shrink-0 rounded-sm bg-dark-surface-container-lowest border-dark-outline text-status-downloading focus:ring-status-downloading focus:ring-offset-0">
  <span class="w-10 h-10 shrink-0 rounded bg-dark-surface-container-high flex items-center justify-center overflow-hidden">
    <span class="material-symbols-outlined text-dark-on-surface-variant" aria-hidden="true">queue_music</span>
  </span>
  <span class="flex flex-col min-w-0">
    <span data-part="name" class="truncate text-body-md text-dark-on-surface"></span>
    <span data-part="owner" class="truncate text-body-sm text-dark-on-surface-variant"></span>
  </span>`;

function createRow(playlist) {
  const el = document.createElement('label');
  el.className = 'flex items-center gap-gutter-md p-gutter-sm rounded border border-dark-outline-variant bg-dark-surface-container-low cursor-pointer hover:border-status-downloading';
  el.innerHTML = ROW;
  const box = el.querySelector('input');
  const name = el.querySelector('[data-part="name"]');
  const owner = el.querySelector('[data-part="owner"]');
  name.textContent = playlist.name;
  name.title = playlist.name;
  owner.textContent = `by ${playlist.owner}`;
  owner.hidden = !playlist.owner;
  if (/^https:\/\//.test(playlist.image)) {
    const image = new Image();
    image.className = 'w-full h-full object-cover';
    image.alt = '';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    const place = el.children[1];
    image.addEventListener('error', () => image.remove());
    image.addEventListener('load', () => { place.firstElementChild.hidden = true; });
    image.src = playlist.image;
    place.append(image);
  }
  box.addEventListener('change', update);
  return { playlist, el, box };
}

const visible = () => rows.filter(({ el }) => !el.hidden);
const chosen = () => rows.filter(({ box }) => box.checked);

function update() {
  const shown = visible();
  const marked = shown.filter(({ box }) => box.checked).length;
  const count = chosen().length;
  all.checked = shown.length > 0 && marked === shown.length;
  all.indeterminate = marked > 0 && marked < shown.length;
  all.disabled = !shown.length;
  $('picker-none').hidden = shown.length > 0;
  $('picker-count').textContent = `${count} of ${rows.length} selected`;
  $('picker-queue').disabled = !count;
}

function filter() {
  const text = search.value.trim().toLowerCase();
  rows.forEach(({ playlist, el }) => {
    el.hidden = !`${playlist.name} ${playlist.owner}`.toLowerCase().includes(text);
  });
  update();
}

function close() {
  closePanel(panel);
  rows = [];
  list.replaceChildren();
}

async function queue() {
  const items = chosen().map(({ playlist }) => [playlist.url, playlist.name]);
  $('picker-queue').disabled = true;
  try {
    await call('add_playlists', items, front);
    close();
    toast(`Added ${items.length} ${items.length === 1 ? 'playlist' : 'playlists'} to the queue`);
  } catch (error) {
    toast(error.message, 'error');
    update();
  }
}

/** Show the playlists of a profile. Rejects if it cannot be read. */
export async function pickPlaylists(url, toFront) {
  const profile = await call('profile', url);
  front = toFront;
  rows = profile.playlists.map(createRow);
  list.replaceChildren(...rows.map(({ el }) => el));
  $('picker-name').textContent = profile.name;
  search.value = '';
  openPanel(panel);
  list.scrollTop = 0;
  filter();
  search.focus();
}

export function initPicker() {
  search.addEventListener('input', filter);
  all.addEventListener('change', () => {
    visible().forEach(({ box }) => { box.checked = all.checked; });
    update();
  });
  $('picker-close').addEventListener('click', close);
  $('picker-queue').addEventListener('click', queue);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) close();
  });
}
