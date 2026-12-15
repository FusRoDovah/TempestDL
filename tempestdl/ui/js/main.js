// Starts the interface and refreshes it from the engine's snapshot.

import { call } from './api.js';
import { initEditor } from './editor.js';
import { initIntake } from './intake.js';
import { initPicker } from './picker.js';
import { expandedIds, initQueue, showQueue } from './queue.js';
import { initSettings, showDisk } from './settings.js';
import { initTelemetry, showTelemetry } from './telemetry.js';
import { toast } from './toast.js';

const INTERVAL = 400;

async function refresh() {
  try {
    const data = await call('snapshot', expandedIds());
    showTelemetry(data);
    showQueue(data.jobs);
    showDisk(data.disk);
    data.events.forEach((event) => toast(event.text, event.kind));
  } catch (error) {
    console.error(error);
  }
  setTimeout(refresh, INTERVAL);
}

const boot = await call('boot');
document.getElementById('version-badge').textContent = `GREAT SAGE v${boot.version}`;
initSettings(boot);
initTelemetry();
initIntake();
initQueue();
initEditor();
initPicker();
boot.problems.forEach((text) => toast(text, 'error'));
refresh();
