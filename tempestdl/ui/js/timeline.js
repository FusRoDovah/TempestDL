// The timeline of the cut panel: waveform, zoom, play position and marking with the mouse.

import { formatTime, SHORTEST } from './segments.js';

const $ = (id) => document.getElementById(id);
const scroller = $('cut-scroll');
const track = $('cut-track');
const canvas = $('cut-canvas');
const playhead = $('cut-playhead');
const markLine = $('cut-mark');

const HANDLE = 8;                 // pixels in which an edge can be grabbed
const FINEST = 100;               // pixels per second at the highest zoom
const RULER = 14;                 // pixels above the waveform
const STEPS = [0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200];
const REMOVED = 'bg-status-error/30 border-status-error';
const KEPT = 'bg-status-complete/30 border-status-complete';

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/** `editor` offers now(), seek(time), add(from, to), select(id) and changed(). */
export function createTimeline(editor) {
  let duration = 1;
  let peaks = [];
  let loudest = 1;
  let zoom = 1;
  let segments = [];
  let selected = null;
  let drag = null;

  const percent = (time) => `${(time / duration) * 100}%`;

  // Drawing --------------------------------------------------------------

  /** Draws only the visible part, so the canvas stays small at any zoom. */
  function draw() {
    const width = scroller.clientWidth;
    const height = track.clientHeight;
    if (!width) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.style.width = `${width}px`;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const c = canvas.getContext('2d');
    c.scale(ratio, ratio);
    const perPixel = duration / track.clientWidth;
    const first = scroller.scrollLeft * perPixel;

    const step = STEPS.find((s) => s / perPixel >= 80) ?? STEPS.at(-1);
    c.font = '10px "Space Mono", monospace';
    for (let n = Math.ceil(first / step); n * step <= first + width * perPixel; n += 1) {
      const x = (n * step - first) / perPixel;
      c.fillStyle = '#3B494C';
      c.fillRect(x, 0, 1, height);
      c.fillStyle = '#849396';
      c.fillText(formatTime(n * step).slice(0, step < 1 ? -1 : -3), x + 4, 10);
    }

    const middle = (height + RULER) / 2;
    const tallest = (height - RULER) / 2 - 2;
    const peakAt = (x) => Math.floor(((first + x * perPixel) / duration) * peaks.length);
    c.fillStyle = '#98D0DA';
    for (let x = 0; peaks.length && x < width; x += 2) {
      let peak = 0;
      const from = peakAt(x);
      for (let i = from; i < Math.min(peaks.length, Math.max(from + 1, peakAt(x + 2))); i += 1) {
        peak = Math.max(peak, peaks[i]);
      }
      const size = Math.max(0.5, (peak / loudest) * tallest);
      c.fillRect(x, middle - size, 1.4, size * 2);
    }
  }

  function setZoom(next, clientX = null) {
    const box = scroller.getBoundingClientRect();
    // Keep the time under the mouse, or else the play position, in its place.
    const share = clientX === null ? editor.now() / duration
      : (scroller.scrollLeft + clientX - box.left) / track.clientWidth;
    const x = clientX === null ? box.width / 2 : clientX - box.left;
    zoom = clamp(next, 1, Math.max(1, (duration * FINEST) / box.width));
    track.style.width = `${zoom * 100}%`;
    scroller.scrollLeft = share * track.clientWidth - x;
    draw();
  }

  scroller.addEventListener('wheel', (event) => {
    event.preventDefault();
    if (event.ctrlKey) setZoom(zoom * (event.deltaY < 0 ? 1.3 : 1 / 1.3), event.clientX);
    else if (zoom > 1) scroller.scrollLeft += event.deltaY || event.deltaX;
    else $('cut-body').scrollTop += event.deltaY;
  }, { passive: false });
  scroller.addEventListener('scroll', draw);
  new ResizeObserver(draw).observe(scroller);

  // Mouse ----------------------------------------------------------------

  function timeAt(event) {
    const box = track.getBoundingClientRect();
    return clamp((event.clientX - box.left) / box.width, 0, 1) * duration;
  }

  /** The segment under the pointer and its edge, if one is close. The selected one wins. */
  function hit(event) {
    const box = track.getBoundingClientRect();
    const x = event.clientX - box.left;
    const at = (time) => (time / duration) * box.width;
    const ordered = [...segments].sort((a, b) => (b.id === selected) - (a.id === selected));
    let best = null;
    for (const segment of ordered) {
      for (const edge of ['start', 'end']) {
        const distance = Math.abs(x - at(segment[edge]));
        if (distance <= HANDLE && (!best || distance < best.distance)) best = { segment, edge, distance };
      }
    }
    const inside = ordered.find((segment) => x > at(segment.start) && x < at(segment.end));
    return best ?? (inside ? { segment: inside, edge: null } : null);
  }

  track.addEventListener('pointerdown', (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    document.activeElement?.blur();
    track.setPointerCapture(event.pointerId);
    const found = hit(event);
    drag = { x: event.clientX, from: timeAt(event), moved: false, segment: found?.segment, edge: found?.edge };
    if (found) {
      drag.start = found.segment.start;
      editor.select(found.segment.id);
      editor.changed();
    }
  });

  track.addEventListener('pointermove', (event) => {
    if (!drag) {
      const found = hit(event);
      track.style.cursor = found?.edge ? 'ew-resize' : found ? 'grab' : 'crosshair';
      return;
    }
    if (!drag.moved && Math.abs(event.clientX - drag.x) < 4) return;
    drag.moved = true;
    const time = timeAt(event);
    const { segment } = drag;
    if (!segment) {
      drag.segment = editor.add(drag.from, time);
      drag.fresh = true;
    } else if (drag.fresh) {
      segment.start = Math.min(drag.from, time, duration - SHORTEST);
      segment.end = Math.max(drag.from, time, segment.start + SHORTEST);
    } else if (drag.edge === 'start') {
      segment.start = clamp(time, 0, segment.end - SHORTEST);
    } else if (drag.edge === 'end') {
      segment.end = clamp(time, segment.start + SHORTEST, duration);
    } else {
      const size = segment.end - segment.start;
      segment.start = clamp(drag.start + time - drag.from, 0, duration - size);
      segment.end = segment.start + size;
    }
    editor.changed();
  });

  track.addEventListener('pointerup', (event) => {
    if (drag && !drag.moved) editor.seek(timeAt(event));
    drag = null;
  });
  track.addEventListener('pointercancel', () => { drag = null; });

  return {
    open(length) {
      duration = length;
      peaks = [];
      zoom = 1;
      drag = null;
      track.style.width = '100%';
      scroller.scrollLeft = 0;
      draw();
    },

    setPeaks(found) {
      peaks = found;
      loudest = peaks.reduce((a, b) => Math.max(a, b), 1);
      draw();
    },

    zoom: (factor) => setZoom(zoom * factor),

    showSegments(all, { selected: current, mark, keep }) {
      segments = all;
      selected = current;
      track.querySelectorAll('[data-block]').forEach((el) => el.remove());
      for (const { id, start, end } of segments) {
        const el = document.createElement('div');
        el.dataset.block = id;
        el.className = `absolute inset-y-0 border-x-2 pointer-events-none ${keep ? KEPT : REMOVED} ${
          id === selected ? 'ring-1 ring-inset ring-dark-on-surface' : ''}`;
        el.style.left = percent(start);
        el.style.width = percent(end - start);
        track.insertBefore(el, playhead);
      }
      markLine.hidden = mark === null;
      markLine.style.left = percent(mark ?? 0);
    },

    showPosition() {
      playhead.style.left = percent(editor.now());
    },

    /** Scroll along while playing. */
    follow() {
      const x = (editor.now() / duration) * track.clientWidth;
      const left = scroller.scrollLeft;
      if (!drag && (x < left || x > left + scroller.clientWidth)) scroller.scrollLeft = x - scroller.clientWidth * 0.1;
    },
  };
}
