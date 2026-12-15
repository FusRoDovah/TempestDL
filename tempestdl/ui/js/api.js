// Calls into Python. Failed calls show a toast and reject.

import { toast } from './toast.js';

const ready = new Promise((resolve) => {
  if (window.pywebview?.api?.boot) resolve();
  else window.addEventListener('pywebviewready', () => resolve(), { once: true });
});

export async function call(name, ...args) {
  await ready;
  const reply = await window.pywebview.api[name](...args);
  if (!reply.ok) throw new Error(reply.error);
  return reply.data;
}

/** Like call(), but reports the problem to the user and returns undefined. */
export async function request(name, ...args) {
  try {
    return await call(name, ...args);
  } catch (error) {
    toast(error.message, 'error');
    return undefined;
  }
}
