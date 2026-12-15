// The cut panel: player, list of segments and saving. The timeline is in timeline.js.
// Nothing is rendered for the preview. The player jumps over removed parts.

import { call, request } from './api.js';
import { closePanel, openPanel } from './panel.js';
import { formatTime, keptParts, length, nextJump, parseTime, SHORTEST, union } from './segments.js';
import { createTimeline } from './timeline.js';
import { confirm, toast } from './toast.js';

const $ = (id) => document.getElementById(id);
const panel = $('cut-panel');
const media = $('cut-media');
const stage = $('cut-stage');
const list = $('cut-list');

const NOTES = {
  copy: 'Cut without quality loss.',
  lossless: 'Cut without quality loss.',
  lossy: 'The audio is encoded again, at high quality.',
  video: 'The video is encoded again so the cuts are exact. That takes a while for long videos.',
};

let file = null;        // what Python told about the open file
let segments = [];      // { id, start, end }
let selected = null;    // id of a segment
let mark = null;        // start of a segment whose end is still missing
let resultMode = false; // plays the result instead of the original
let stopAt = null;      // for listening to a single segment
let opened = 0;         // grows with every open and close, so late answers can be dropped
let nextId = 1;

const keep = () => $('cut-keep').checked;
const separate = () => $('cut-separate').checked;
const parts = () => keptParts(segments, { keep: keep(), separate: separate(), duration: file.duration });
const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const now = () => clamp(media.currentTime || 0, 0, file.duration);

const timeline = createTimeline({
  now,
  seek,
  add,
  select: (id) => { selected = id; },
  changed: showAll,
});

// Opening and closing ----------------------------------------------------

async function open(loading) {
  const about = await loading;
  if (!about) return;
  opened += 1;
  file = about;
  segments = [];
  selected = mark = stopAt = null;
  resultMode = false;
  $('cut-name').textContent = file.name;
  $('cut-name').title = file.name;
  $('cut-note').textContent = `${NOTES[file.method]} Saved next to the original, which stays unchanged.`;
  $('cut-remove').checked = true;
  $('cut-one').checked = true;
  stage.hidden = !file.video;
  $('cut-busy').hidden = true;
  openPanel(panel);
  $('cut-close').focus();
  media.dataset.copy = '';
  media.src = file.url;
  timeline.open(file.duration);
  showAll();
  requestAnimationFrame(() => tick(opened));
  loadWaveform(opened);
}

async function loadWaveform(id) {
  const note = $('cut-wave-note');
  note.hidden = !file.audio;
  if (!file.audio) return;
  const peaks = await call('cut_waveform').catch(() => []);
  if (id !== opened) return;
  note.hidden = true;
  timeline.setPeaks(peaks);
}

/** Some files, e.g. H.265 on many PCs, cannot be played here. Then Python makes a copy. */
async function useCopy() {
  if (!file || media.dataset.copy) return;
  media.dataset.copy = 'yes';
  const id = opened;
  const busy = $('cut-busy');
  busy.textContent = 'Preparing the preview...';
  busy.hidden = false;
  const timer = setInterval(async () => {
    const done = await call('cut_preview_progress').catch(() => 0);
    if (id === opened) busy.textContent = `Preparing the preview... ${Math.floor(done * 100)}%`;
  }, 500);
  try {
    const url = await call('cut_preview');
    if (id === opened) media.src = url;
  } catch (error) {
    if (id === opened) toast(`No preview possible: ${error.message}`, 'error');
  } finally {
    clearInterval(timer);
    if (id === opened) busy.hidden = true;
  }
}

function close() {
  opened += 1;
  file = null;
  media.pause();
  media.removeAttribute('src');
  media.load();
  closePanel(panel);
  request('cut_close');
}

async function askToClose() {
  if (segments.length) {
    const id = opened;
    const sure = await confirm({
      title: 'Discard Segments?',
      text: 'The marked segments have not been saved yet.',
      keep: 'Keep Editing',
      proceed: 'Discard',
    });
    if (!sure || id !== opened) return;
  }
  close();
}

async function save() {
  const button = $('cut-save');
  button.disabled = true;
  try {
    const count = await call('cut_save', parts().map(({ start, end }) => [start, end]), separate());
    close();
    toast(count > 1 ? `Cutting into ${count} files, see the queue` : 'Cutting, see the queue');
  } catch (error) {
    toast(error.message, 'error');
    button.disabled = false;
  }
}

// Playing ----------------------------------------------------------------

const start = () => media.play().catch(() => {}); // a new position can interrupt it

function play(result) {
  if (!media.paused && resultMode === result) {
    media.pause();
    return;
  }
  const stays = union(parts());
  if (result && !stays.length) return;
  resultMode = result;
  stopAt = null;
  if (result && nextJump(stays, now()) === 'end') media.currentTime = stays[0].start;
  else if (!result && now() >= file.duration - 0.05) media.currentTime = 0;
  start();
}

/** A kept segment itself, or how it sounds around a removed one. */
function listen({ start: from, end }) {
  resultMode = !keep() && parts().length > 0;
  seek(resultMode ? from - 3 : from);
  stopAt = resultMode ? Math.min(file.duration, end + 3) : end;
  start();
}

function seek(time) {
  stopAt = null;
  media.currentTime = clamp(time, 0, file.duration);
}

/** Runs before every repaint while the panel is open. */
function tick(id) {
  if (id !== opened || !file) return;
  if (!media.paused && !media.seeking) {
    if (stopAt !== null && media.currentTime >= stopAt) {
      media.pause();
      stopAt = null;
    } else if (resultMode && segments.length) {
      const jump = nextJump(union(parts()), media.currentTime);
      if (jump === 'end') media.pause();
      else if (jump !== null) media.currentTime = jump;
    }
    timeline.follow();
  }
  timeline.showPosition();
  $('cut-time').textContent = `${formatTime(now())} / ${formatTime(file.duration)}`;
  $('cut-play-icon').textContent = !media.paused && !resultMode ? 'pause' : 'play_arrow';
  $('cut-result-icon').textContent = !media.paused && resultMode ? 'pause' : 'play_circle';
  requestAnimationFrame(() => tick(id));
}

// Segments ---------------------------------------------------------------

function add(from, to) {
  const first = clamp(Math.min(from, to), 0, file.duration);
  const last = clamp(Math.max(from, to), 0, file.duration);
  if (last - first < SHORTEST) return null;
  const segment = { id: nextId, start: first, end: last };
  nextId += 1;
  segments.push(segment);
  selected = segment.id;
  return segment;
}

function remove(id) {
  segments = segments.filter((segment) => segment.id !== id);
  if (selected === id) selected = null;
  showAll();
}

function setEdge(segment, edge, time) {
  if (edge === 'start') segment.start = clamp(time, 0, segment.end - SHORTEST);
  else segment.end = clamp(time, segment.start + SHORTEST, file.duration);
}

function markStart() {
  mark = now();
  showAll();
}

function markEnd() {
  if (mark === null) toast('Set the start of the segment first', 'error');
  else if (!add(mark, now())) toast('The segment is too short', 'error');
  else mark = null;
  showAll();
}

// List and summary -------------------------------------------------------

const SMALL = 'inline-flex items-center justify-center w-8 h-8 shrink-0 rounded bg-dark-surface-container-high border';
const symbol = (name, size) => `<span class="material-symbols-outlined ${size}" aria-hidden="true">${name}</span>`;
const EDGE = (edge) => `
  <input data-edge="${edge}" type="text" spellcheck="false" autocomplete="off" aria-label="Segment ${edge}" class="w-24 px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest text-dark-on-surface border border-dark-outline-variant font-mono text-mono-md focus:border-status-downloading focus:ring-1 focus:ring-status-downloading focus:outline-none">
  <button type="button" data-here="${edge}" title="Set ${edge} to the play position" aria-label="Set ${edge} to the play position" class="${SMALL} border-dark-outline-variant hover:border-status-downloading">${symbol('my_location', 'text-body-md')}</button>`;
const ROW = `
  <span data-part="number" class="w-6 shrink-0 font-mono text-mono-md"></span>
  ${EDGE('start')}
  <span class="text-dark-on-surface-variant" aria-hidden="true">–</span>
  ${EDGE('end')}
  <span data-part="length" title="Length" class="flex-1 text-right font-mono text-mono-sm text-dark-on-surface-variant tabular-nums"></span>
  <button type="button" data-part="listen" title="Listen" aria-label="Listen" class="${SMALL} border-dark-outline-variant hover:border-status-downloading">${symbol('hearing', 'text-headline-md')}</button>
  <button type="button" data-part="delete" title="Delete segment" aria-label="Delete segment" class="${SMALL} border-status-error text-status-error hover:bg-status-error/10">${symbol('delete', 'text-headline-md')}</button>`;

function createRow(id) {
  const row = document.createElement('div');
  row.dataset.row = id;
  row.innerHTML = ROW;
  const segment = () => segments.find((item) => item.id === id);
  row.addEventListener('pointerdown', () => { selected = id; showAll(); });
  row.querySelectorAll('[data-edge]').forEach((input) => {
    input.addEventListener('keydown', (event) => { if (event.key === 'Enter') input.blur(); });
    input.addEventListener('change', () => {
      const time = parseTime(input.value);
      if (time === null) toast('Please enter a time like 1:23.5', 'error');
      else setEdge(segment(), input.dataset.edge, time);
      input.dataset.shown = '';
      showAll();
    });
  });
  row.querySelectorAll('[data-here]').forEach((button) => button.addEventListener('click', () => {
    setEdge(segment(), button.dataset.here, now());
    showAll();
  }));
  row.querySelector('[data-part="listen"]').addEventListener('click', () => listen(segment()));
  row.querySelector('[data-part="delete"]').addEventListener('click', () => remove(id));
  return row;
}

function showList() {
  const rows = new Map([...list.children].map((row) => [Number(row.dataset.row), row]));
  for (const [id, row] of rows) if (!segments.some((segment) => segment.id === id)) row.remove();
  [...segments].sort((a, b) => a.start - b.start).forEach((segment, index) => {
    const row = rows.get(segment.id) ?? createRow(segment.id);
    if (list.children[index] !== row) list.insertBefore(row, list.children[index] ?? null);
    row.className = `flex items-center gap-gutter-sm p-gutter-sm rounded border bg-dark-surface-container-low ${
      segment.id === selected ? 'border-status-downloading' : 'border-dark-outline-variant'}`;
    row.querySelector('[data-part="number"]').textContent = String(index + 1).padStart(2, '0');
    row.querySelector('[data-part="length"]').textContent = formatTime(segment.end - segment.start);
    row.querySelectorAll('[data-edge]').forEach((input) => {
      const text = formatTime(segment[input.dataset.edge]);
      if (input.dataset.shown === text) return; // keeps what is being typed
      input.dataset.shown = text;
      input.value = text;
    });
  });
  $('cut-empty').hidden = segments.length > 0;
}

function showAll() {
  const stays = parts();
  const files = separate() ? stays.length : Math.min(1, stays.length);
  timeline.showSegments(segments, { selected, mark, keep: keep() });
  showList();
  $('cut-summary').textContent = !segments.length ? 'No segment marked yet'
    : !stays.length ? 'Nothing would be left of the file'
      : `Result: ${formatTime(length(stays))} in ${files} ${files === 1 ? 'file' : 'files'}`;
  $('cut-save').disabled = !stays.length;
  $('cut-result').disabled = !stays.length;
}

// Keys -------------------------------------------------------------------

function onKey(event) {
  if (!file || !$('cancel-modal').hidden || event.ctrlKey || event.altKey || event.metaKey) return;
  if (event.key === 'Escape') {
    event.stopPropagation(); // otherwise it would also answer the question
    askToClose();
    return;
  }
  if (event.target.closest?.('input') || (event.key === ' ' && event.target.closest?.('button'))) return;
  const step = event.shiftKey ? 0.1 : 2;
  const action = {
    ' ': () => play(false),
    p: () => play(true),
    i: markStart,
    o: markEnd,
    ArrowLeft: () => seek(now() - step),
    ArrowRight: () => seek(now() + step),
    Delete: () => remove(selected),
  }[event.key.length === 1 ? event.key.toLowerCase() : event.key];
  if (!action) return;
  event.preventDefault();
  action();
}

// Public -----------------------------------------------------------------

export const cutTask = (id) => open(request('cut_open_task', id));

export function initEditor() {
  const actions = {
    'cut-file-btn': () => open(request('cut_open_file')),
    'cut-close': askToClose,
    'cut-save': save,
    'cut-play': () => play(false),
    'cut-result': () => play(true),
    'cut-start': markStart,
    'cut-end': markEnd,
    'cut-zoom-in': () => timeline.zoom(2),
    'cut-zoom-out': () => timeline.zoom(0.5),
  };
  for (const [id, action] of Object.entries(actions)) $(id).addEventListener('click', action);
  for (const id of ['cut-remove', 'cut-keep', 'cut-one', 'cut-separate']) $(id).addEventListener('change', showAll);
  media.addEventListener('error', () => { if (file && media.getAttribute('src')) useCopy(); });
  media.addEventListener('loadedmetadata', () => { if (file?.video && !media.videoWidth) useCopy(); });
  stage.addEventListener('click', () => play(resultMode));
  // After a mouse click the keys should work, not press the same button again.
  panel.addEventListener('click', (event) => {
    if (event.detail) event.target.closest('button, input[type="radio"]')?.blur();
  });
  // Capturing: an Escape that hides the confirmation dialog must not count here as well.
  document.addEventListener('keydown', onKey, true);
}
