// Two-way binding between [data-setting] controls and the Python settings.

import { request } from './api.js';
import { bytes } from './format.js';
import { initTempest, tempestLook } from './tempest.js';

const $ = (id) => document.getElementById(id);
const controls = [...document.querySelectorAll('[data-setting]')];
const modeButtons = [...document.querySelectorAll('[data-stream-mode]')];
let current = {};

const isSwitch = (el) => el.getAttribute('role') === 'switch';
const trimEnd = (path) => path.replace(/[\\/]+$/, '');

function show(el, value) {
  if (isSwitch(el)) el.setAttribute('aria-checked', String(value));
  else if (el.type === 'checkbox') el.checked = value;
  else if (el !== document.activeElement || el.tagName === 'SELECT') el.value = value;
}

function apply(settings) {
  current = settings;
  tempestLook(settings);
  controls.forEach((el) => show(el, settings[el.dataset.setting]));

  modeButtons.forEach((btn) => {
    const active = btn.dataset.streamMode === settings.stream_mode;
    btn.setAttribute('aria-pressed', String(active));
    btn.classList.toggle('bg-dark-surface-container-high', active);
    btn.classList.toggle('text-neon-violet', active);
    btn.classList.toggle('text-dark-on-surface-variant', !active);
    btn.classList.toggle('hover:text-dark-on-surface', !active);
  });

  $('advanced-conv-panel').hidden = !settings.advanced;
  showRate(settings.rate_value);
  $('rate-min-label').textContent = `1 ${settings.rate_unit}`;
  $('rate-max-label').textContent = `100 ${settings.rate_unit}`;
  $('sim-limit-value').textContent = settings.max_parallel;
  $('sim-dec').disabled = settings.max_parallel <= 1;
  $('sim-inc').disabled = settings.max_parallel >= 8;

  $('metric-folder').textContent = settings.playlist_folder ? 'Own Folder' : 'Flat Folder';
  $('path-preview').textContent = trimEnd(settings.music_dir)
    + (settings.playlist_folder ? '/<Playlist>/' : '/');
  $('split-preview').lastElementChild.textContent = settings.split_audio
    ? `${trimEnd(settings.video_dir)}/Audio` : 'Disabled';
  for (const id of ['path-preview', 'split-preview']) $(id).title = $(id).textContent.trim();
  $('quality-badge').textContent = `${settings.audio_quality} · ${settings.video_quality}`;
}

function showRate(value) {
  const text = Number(value).toFixed(1);
  $('rate-limit-value').textContent = text;
  $('metric-rate').textContent = `${text} ${current.rate_unit}`;
}

async function save(key, value) {
  const updated = await request('set_setting', key, value);
  apply(updated ?? current); // a rejected value jumps back
}

export function showDisk(disk) {
  document.querySelectorAll('[data-disk]').forEach((el) => {
    const free = disk[el.dataset.disk];
    el.textContent = free === null || free === undefined ? 'Drive not found' : `${bytes(free)} free`;
    const low = free === null || free < 5e9;
    el.classList.toggle('text-status-error', low);
    el.classList.toggle('text-status-complete', !low);
  });
}

export const getSettings = () => current;

export function initSettings({ settings, choices }) {
  controls.filter((el) => el.tagName === 'SELECT' && !el.options.length).forEach((el) => {
    choices[el.dataset.setting].forEach((name) => el.add(new Option(name, name)));
  });
  initTempest();
  apply(settings);

  controls.forEach((el) => {
    const key = el.dataset.setting;
    if (isSwitch(el)) el.addEventListener('click', () => save(key, !current[key]));
    else if (el.type === 'checkbox') el.addEventListener('change', () => save(key, el.checked));
    else if (el.type === 'range') {
      el.addEventListener('input', () => showRate(el.value));
      el.addEventListener('change', () => save(key, Number(el.value)));
    } else {
      el.addEventListener('change', () => save(key, el.value));
      el.addEventListener('keydown', (e) => { if (e.key === 'Enter') el.blur(); });
    }
  });
  modeButtons.forEach((btn) => btn.addEventListener('click',
    () => save('stream_mode', btn.dataset.streamMode)));
  $('sim-dec').addEventListener('click', () => save('max_parallel', current.max_parallel - 1));
  $('sim-inc').addEventListener('click', () => save('max_parallel', current.max_parallel + 1));
  document.querySelectorAll('[data-browse]').forEach((btn) => btn.addEventListener('click', async () => {
    const updated = await request('choose_folder', btn.dataset.browse);
    if (updated) apply(updated);
  }));
  $('clickable-path-box').addEventListener('click', () => {
    $('target-location-input').scrollIntoView({ block: 'center' });
    $('target-location-input').focus();
  });
}
