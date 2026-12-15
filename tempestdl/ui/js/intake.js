// URL field, source tabs and the two queue buttons.

import { call } from './api.js';
import { pickPlaylists } from './picker.js';
import { toast } from './toast.js';

const input = document.getElementById('url-input');
const buttons = [document.getElementById('queue-url-btn'), document.getElementById('queue-next-btn')];
const tabs = [...document.querySelectorAll('[data-mode-tab]')];
let mode = 'music';

function setMode(next) {
  mode = next;
  tabs.forEach((tab) => {
    const active = tab.dataset.modeTab === mode;
    tab.setAttribute('aria-selected', String(active));
    for (const name of ['bg-dark-surface-container-high', 'text-dark-on-surface', 'border', 'status-accent-border']) {
      tab.classList.toggle(name, active);
    }
    tab.classList.toggle('text-dark-on-surface-variant', !active);
  });
}

/** Pick the fitting tab for a link. music.youtube.com means music. */
function detect(url) {
  if (/open\.spotify\.com|^spotify:|music\.youtube\.com/.test(url)) return 'music';
  if (/youtube\.com|youtu\.be/.test(url)) return 'youtube';
  return null;
}

async function submit(front) {
  const url = input.value.trim();
  if (!url) {
    input.focus();
    return;
  }
  buttons.forEach((btn) => { btn.disabled = true; });
  try {
    if (await call('add', url, mode, front) === 'profile') {
      toast('Reading the profile...');
      await pickPlaylists(url, front);
      input.value = '';
      return;
    }
    input.value = '';
    toast(front ? 'Added to the front of the queue' : 'Added to the download queue');
  } catch (error) {
    toast(error.message, 'error');
  } finally {
    buttons.forEach((btn) => { btn.disabled = false; });
  }
}

export function initIntake() {
  setMode(mode);
  tabs.forEach((tab) => tab.addEventListener('click', () => setMode(tab.dataset.modeTab)));
  // Only a new link switches the tab, so a manual choice stays.
  input.addEventListener('input', () => {
    const found = detect(input.value.trim());
    if (found && input.dataset.detected !== input.value) setMode(found);
    input.dataset.detected = input.value;
  });
  input.addEventListener('keydown', (event) => { if (event.key === 'Enter') submit(false); });
  buttons[0].addEventListener('click', () => submit(false));
  buttons[1].addEventListener('click', () => submit(true));
}
