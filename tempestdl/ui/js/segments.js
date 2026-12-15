// Arithmetic for the cut panel. A segment or part is { start, end } in seconds.

/** Sorted, with everything that touches or overlaps joined. */
export function union(segments) {
  const joined = [];
  for (const { start, end } of [...segments].sort((a, b) => a.start - b.start)) {
    const last = joined.at(-1);
    if (last && start <= last.end) last.end = Math.max(last.end, end);
    else joined.push({ start, end });
  }
  return joined;
}

export const SHORTEST = 0.05; // the same limit as in core/cuts.py

/** What stays of the file. */
export function keptParts(segments, { keep, separate, duration }) {
  if (!segments.length) return [];
  if (keep) {
    // As own files, neighbouring songs have to stay apart.
    return separate
      ? segments.map(({ start, end }) => ({ start, end })).sort((a, b) => a.start - b.start)
      : union(segments);
  }
  const parts = [];
  let at = 0;
  for (const { start, end } of [...union(segments), { start: duration, end: duration }]) {
    if (start - at >= SHORTEST) parts.push({ start: at, end: start });
    at = end;
  }
  return parts;
}

export const length = (parts) => parts.reduce((sum, { start, end }) => sum + end - start, 0);

/** Where playback of the result continues: a time to jump to, null to go on, or 'end'. */
export function nextJump(parts, time) {
  for (const { start, end } of parts) {
    if (time < start - 0.01) return start;
    if (time < end - 0.02) return null;
  }
  return 'end';
}

/** 83.456 -> "1:23.46" */
export function formatTime(seconds) {
  const total = Math.round(Math.max(0, seconds) * 100);
  const pad = (n) => String(n).padStart(2, '0');
  const hours = Math.floor(total / 360000);
  const minutes = Math.floor(total / 6000) % 60;
  const rest = `${pad(Math.floor(total / 100) % 60)}.${pad(total % 100)}`;
  return hours ? `${hours}:${pad(minutes)}:${rest}` : `${minutes}:${rest}`;
}

/** "83.4", "1:23.4" or "1:02:03" in seconds, otherwise null. */
export function parseTime(text) {
  const fields = text.trim().replace(',', '.').split(':');
  if (fields.length > 3 || !fields.every((f, i) => (i === fields.length - 1 ? /^\d+(\.\d*)?$/ : /^\d+$/).test(f))) {
    return null;
  }
  return fields.reduce((sum, field) => sum * 60 + Number(field), 0);
}
