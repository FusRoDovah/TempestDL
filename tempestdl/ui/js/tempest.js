// The shared Tempest theme, drawn with the web adapter of the tempest-themes package.
// Used only with Look = "Tempest theme"; DL works the same without TempestHome.

import { call, request } from './api.js';

const $ = (id) => document.getElementById(id);
let active = false;

async function paint() {
  try {
    const current = await call('theme_current');
    if (!active) return; // switched off while loading
    const result = window.TempestTheme.apply(current.theme);
    if (result.problems.length) console.warn('Theme problems', result.problems);
  } catch (problem) {
    console.warn(problem);
  }
}

async function fillPicker() {
  const looks = await request('tempest_themes');
  if (!looks) return;
  const pick = $('tempest-theme-select');
  pick.replaceChildren(new Option(`Follow global (${looks.globalName})`, ''),
    ...looks.themes.map((one) => new Option(one.name, one.id)));
  pick.value = looks.own ?? '';
  pick.disabled = looks.mode === 'global';
  pick.title = pick.disabled ? 'TempestHome is set to use one theme for every app' : '';
}

/** Called with the settings whenever they change. */
export function tempestLook(settings) {
  const on = settings.look === 'Tempest theme';
  document.documentElement.dataset.theme = on ? 'tempest' : 'classic';
  $('tempest-theme-row').hidden = !on;
  if (on === active) return;
  active = on;
  if (on) { paint(); fillPicker(); }
}

export function initTempest() {
  $('tempest-theme-select').addEventListener('change', async (event) => {
    await request('set_tempest_theme', event.target.value || null);
    fillPicker();
    if (active) paint();
  });
}

// Python calls this when the shared theme settings changed, in DL or in any other Tempest app.
window.tempestThemeChanged = () => { if (active) { paint(); fillPicker(); } };
