// The floating message in the lower right corner, and the confirmation dialog.

const $ = (id) => document.getElementById(id);
const box = $('live-toast');
const icon = $('toast-icon');
let timer = 0;

export function toast(text, kind = 'success') {
  const failed = kind === 'error';
  $('toast-message').textContent = text;
  icon.textContent = failed ? 'error' : 'check_circle';
  icon.classList.toggle('text-status-error', failed);
  icon.classList.toggle('text-status-complete', !failed);
  box.classList.toggle('border-status-error', failed);
  box.classList.toggle('border-status-complete', !failed);
  box.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { box.hidden = true; }, failed ? 9000 : 5000);
}

$('dismiss-toast-btn').addEventListener('click', () => { box.hidden = true; });

const dialog = $('cancel-modal');
let answer = null;

function close(confirmed) {
  dialog.hidden = true;
  answer?.(confirmed);
  answer = null;
}

/** Ask before something is thrown away. Resolves to true or false. */
export function confirm({ title, text, keep, proceed }) {
  $('cancel-modal-title').textContent = title;
  $('cancel-modal-desc').textContent = text;
  $('cancel-modal-keep').textContent = keep;
  $('cancel-modal-confirm').textContent = proceed;
  dialog.hidden = false;
  $('cancel-modal-keep').focus();
  return new Promise((resolve) => { answer = resolve; });
}

$('cancel-modal-keep').addEventListener('click', () => close(false));
$('cancel-modal-confirm').addEventListener('click', () => close(true));
dialog.addEventListener('click', (event) => { if (event.target === dialog) close(false); });
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !dialog.hidden) close(false);
});
