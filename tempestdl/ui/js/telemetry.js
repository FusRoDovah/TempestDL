// Header status, total progress, active streams and metrics.

import { request } from './api.js';
import { getSettings } from './settings.js';
import * as fmt from './format.js';

const $ = (id) => document.getElementById(id);
const pills = [...document.querySelectorAll('[data-status-btn]')];
const streamBoxes = [...document.querySelectorAll('.active-stream')];
const pauseButton = $('pause-all-btn');
let state = '';

const LABELS = {
  downloading: 'Magicule Stream Active',
  idle: 'Engine Idle',
  paused: 'Queue Paused',
  complete: 'All Tasks Complete',
};
const PILLS = {
  downloading: ['bg-status-downloading', 'text-dark-on-primary'],
  idle: ['bg-status-idle', 'text-dark-on-primary'],
  paused: ['bg-status-paused', 'text-dark-on-tertiary'],
  complete: ['bg-status-complete', 'text-dark-on-primary'],
};

function showState(next) {
  state = next;
  $('app-shell').dataset.status = next;
  $('total-status-label').textContent = `1. Current Total — ${LABELS[next]}`;
  pills.forEach((pill) => {
    const name = pill.dataset.statusBtn;
    const active = name === next;
    PILLS[name].forEach((cls) => pill.classList.toggle(cls, active));
    pill.classList.toggle('text-dark-on-surface-variant', !active);
    pill.classList.toggle('hover:text-dark-on-surface', !active);
    // Two pills are also commands; the others only report.
    pill.disabled = !((name === 'paused' && next === 'downloading')
      || (name === 'downloading' && next === 'paused')) && !active;
  });
  const paused = next === 'paused';
  pauseButton.disabled = next !== 'downloading' && !paused;
  pauseButton.querySelector('[data-part="icon"]').textContent = paused ? 'play_circle' : 'pause_circle';
  pauseButton.querySelector('[data-part="label"]').textContent = paused ? 'Resume All' : 'Pause All';
}

const toggle = () => request(state === 'paused' ? 'resume_all' : 'pause_all');

export function initTelemetry() {
  pauseButton.addEventListener('click', toggle);
  pills.forEach((pill) => pill.addEventListener('click', () => {
    if (pill.dataset.statusBtn !== state) toggle();
  }));
  $('trigger-toast-btn').addEventListener('click', () => request('test_alert'));
}

export function showTelemetry(data) {
  if (data.state !== state) showState(data.state);
  const { total } = data;
  const settings = getSettings();
  const progress = data.state === 'idle' ? 0 : total.progress;
  $('total-speed').textContent = fmt.speed(total.speed);
  $('total-eta').textContent = { paused: 'PAUSED', complete: 'DONE' }[data.state]
    ?? `ETA ${fmt.duration(total.eta)}`;
  $('total-percent').textContent = fmt.percent(progress, 1);
  $('total-progress-fill').style.width = `${progress * 100}%`;
  $('metric-slots').textContent = `${data.active} / ${settings.max_parallel}`;
  $('metric-transferred').textContent = total.size
    ? `${fmt.bytes(total.downloaded)} / ${fmt.bytes(Math.max(total.size, total.downloaded))}`
    : fmt.bytes(total.downloaded);
  const count = data.jobs.length;
  $('batch-subtitle').textContent = `${count} ${count === 1 ? 'item' : 'items'} in queue · `
    + `${data.active} active ${data.active === 1 ? 'stream' : 'streams'} (limit ${settings.max_parallel}) · `
    + `Rate cap ${settings.rate_value.toFixed(1)} ${settings.rate_unit}`;

  streamBoxes.forEach((box, index) => {
    const stream = data.streams[index];
    const part = (name) => box.querySelector(`[data-part="${name}"]`);
    part('name').textContent = stream
      ? `${index + 2}. Active: ${stream.title}${stream.video ? ' [YT]' : ''}`
      : `${index + 2}. No active stream`;
    const doing = stream?.stage === 'Downloading' ? fmt.speed(stream.speed) : stream?.stage;
    part('info').textContent = stream ? `${doing} · ${fmt.percent(stream.progress)}` : '';
    part('fill').style.width = `${(stream?.progress ?? 0) * 100}%`;
  });
}
