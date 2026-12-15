// Numbers as text.

export function bytes(value) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value.toFixed(unit < 2 || value >= 100 ? 0 : unit > 3 ? 2 : 1)} ${units[unit]}`;
}

export const speed = (value) => (value >= 1e6 || value < 1
  ? `${(value / 1e6).toFixed(1)} MB/s`
  : `${Math.ceil(value / 1e3)} KB/s`);

// Rounded down: 100% is only shown when everything is done.
export const percent = (value, digits = 0) => {
  const factor = 10 ** digits;
  return `${(Math.floor(value * 100 * factor + 1e-9) / factor).toFixed(digits)}%`;
};

export function duration(seconds) {
  if (seconds === null || seconds === undefined) return '--:--';
  const pad = (n) => String(n).padStart(2, '0');
  const hours = Math.floor(seconds / 3600);
  const rest = `${pad(Math.floor(seconds / 60) % 60)}:${pad(Math.floor(seconds) % 60)}`;
  return hours ? `${hours}:${rest}` : rest;
}
