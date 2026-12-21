// The shared Tempest theme, drawn with the web adapter of the tempest-themes package.
// Used only with Look = "Tempest theme"; DL works the same without TempestHome.
// A theme with background art shows it in place of the slime ornaments (setting theme_art).

import { call, request } from './api.js';

const $ = (id) => document.getElementById(id);
let active = false;
let art = true;

/** Draw the theme's background art, or the ornaments when it has none or art is off. */
function showArt(svg) {
  const host = $('motif');
  const on = active && art && !!svg && host.childElementCount > 0;
  host.hidden = !on;
  document.documentElement.dataset.art = on ? 'on' : 'off';
}

async function paint() {
  try {
    const current = await call('theme_current');
    if (!active) return; // switched off while loading
    const svg = art ? current.motif : null;
    const result = window.TempestTheme.apply(current.theme, { motifSvg: svg, motifHost: $('motif') });
    if (result.problems.length) console.warn('Theme problems', result.problems);
    showArt(svg);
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
  $('tempest-art-row').hidden = !on;
  const artChanged = settings.theme_art !== art;
  art = settings.theme_art;
  if (on === active) {
    if (on && artChanged) paint();
    return;
  }
  active = on;
  if (on) { paint(); fillPicker(); } else { $('motif').replaceChildren(); showArt(null); }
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
