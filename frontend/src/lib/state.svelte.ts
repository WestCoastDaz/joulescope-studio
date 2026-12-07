// App-wide reactive state and the single backend connection.
// Components read `ui` directly and change it through the helpers below.

import type { ChannelInfo, DeviceInfo, DeviceState, MeterMessage, TriggerCondition, TriggerConfig } from './protocol';
import { fmtCurrent, fmtTime } from './format';
import { Client } from './ws';

export type PanelTab = 'meas' | 'markers' | 'trig';

/** A pair of timing markers, shown as e.g. A1 and A2. `b` is null while only
 *  the first marker has been placed. Either marker may be the earlier one. */
export interface MarkerPair {
  id: number;
  label: string;
  a: number;
  b: number | null;
}

/** A trigger condition with a local id for the list. */
export type TriggerCard = TriggerCondition & { id: number };

/** Fixed vertical scale and row height per channel. Autoscale arrives with the timeline engine. */
export interface RowLayout {
  height: number;
  lo: number;
  hi: number;
  range: string;
}

const ANALOG_ROWS: Record<string, RowLayout> = {
  i: { height: 170, lo: -0.0005, hi: 0.0135, range: 'Auto · 0–13.5 mA' },
  v: { height: 100, lo: 3.17, hi: 3.32, range: '3.17–3.32 V' },
  p: { height: 100, lo: -0.002, hi: 0.042, range: '0–42 mW' },
};
const DIGITAL_ROW: RowLayout = { height: 40, lo: -0.15, hi: 1.15, range: '' };

export function rowLayout(ch: ChannelInfo): RowLayout {
  return ANALOG_ROWS[ch.key] ?? DIGITAL_ROW;
}

/** Width of the scrolling window when a capture starts. */
export const LIVE_SPAN_S = 2;
/** The view cannot be zoomed in past this many samples across. */
const MIN_SPAN_SAMPLES = 20;

// Per-browser preferences. Storage can be unavailable (private windows), so
// reads and writes are allowed to fail.
function loadFlag(key: string): boolean {
  try {
    return localStorage.getItem(`joulescope.${key}`) === '1';
  } catch {
    return false;
  }
}
/** How the analog rows show each bin's extremes, as in the official Joulescope UI. */
export type MinMaxMode = 'off' | 'lines' | 'fill1' | 'fill2';
export const MIN_MAX_MODES: { value: MinMaxMode; label: string; hint: string }[] = [
  { value: 'off', label: 'Off', hint: 'Average only' },
  { value: 'lines', label: 'Lines', hint: 'Average, with min and max as lines' },
  { value: 'fill1', label: 'Fill 1', hint: 'Average, with the min to max range shaded' },
  { value: 'fill2', label: 'Fill 2', hint: 'Fill 1 plus a darker band of one standard deviation' },
];
function loadMinMax(): MinMaxMode {
  try {
    const saved = localStorage.getItem('joulescope.minMax');
    return MIN_MAX_MODES.find((m) => m.value === saved)?.value ?? 'fill2';
  } catch {
    return 'fill2';
  }
}
export function setMinMax(mode: MinMaxMode): void {
  ui.minMax = mode;
  try {
    localStorage.setItem('joulescope.minMax', mode);
  } catch {
    // not remembered; nothing else to do
  }
}

function saveFlag(key: string, on: boolean): void {
  try {
    localStorage.setItem(`joulescope.${key}`, on ? '1' : '0');
  } catch {
    // not remembered; nothing else to do
  }
}

export const ui = $state({
  // From the backend: `hello` fills device and channels, `state` messages update dev.
  connected: false,
  device: null as DeviceInfo | null,
  channels: [] as ChannelInfo[],
  dev: null as DeviceState | null,

  /** The visible time window. Change it through the navigation helpers below. */
  view: { t0: 0, t1: LIVE_SPAN_S },
  /** While a capture runs: keep the view pinned to the newest data. */
  follow: true,
  /** Timing marker pairs. The active one drives the Measurements panel. */
  pairs: [] as MarkerPair[],
  activePair: null as number | null,
  nextPairId: 1,

  /** Capture length in seconds chosen in the top bar; 0 means looping. */
  duration: 10,

  /** Hide the GPI rows. Remembered in this browser. */
  hideDigital: loadFlag('hideDigital'),
  hideGrid: loadFlag('hideGrid'),
  minMax: loadMinMax(),

  tab: 'meas' as PanelTab,
  /** Newest multimeter reading; null until the first one after it starts. */
  meter: null as MeterMessage | null,
  /** A problem the backend reported, shown in the status bar for a few seconds. */
  notice: '',
  /** A long operation in progress, such as opening a file; empty when idle. */
  busy: '',

  // The trigger is edited here and sent to the backend on every change.
  triggers: [] as TriggerCard[],
  nextTriggerId: 1,
  combine: 'any' as TriggerConfig['combine'],
  preS: 0.02,
  trigMode: 'single' as TriggerConfig['mode'],
});

export const client = new Client({
  onHello(msg) {
    ui.device = msg.device;
    ui.channels = msg.channels;
    ui.dev = msg.state;
    // Adopt the backend's trigger, so a reload or a second window agrees with it.
    const trig = msg.state.trigger;
    ui.triggers = trig.conditions.map((c) => ({ ...c, id: ui.nextTriggerId++ }));
    ui.combine = trig.combine;
    ui.preS = trig.pre_s;
    ui.trigMode = trig.mode;
    const live = msg.state.wave && !msg.state.armed && msg.state.trigger_s === null;
    ui.follow = live; // joined mid-capture: go to the live edge
    if (!live) showAll();
  },
  onState(state) {
    const wasRunning = ui.dev?.wave ?? false;
    const wasArmed = ui.dev?.armed ?? false;
    const replaced = ui.dev !== null && ui.dev.capture_id !== state.capture_id;
    ui.dev = state;
    if (replaced && !wasRunning && !state.wave) {
      // A file was opened: its times have nothing to do with the old markers or view.
      clearPairs();
      ui.follow = false;
      ui.view = extent();
    }
    if (!state.meter) ui.meter = null;
    if (wasArmed && !state.armed && state.wave) {
      // The trigger fired and a new capture replaced the one on show. A
      // triggered capture is drawn on a fixed window that fills from the left.
      // The first one after Start shows the whole planned length; later ones in
      // repeat mode keep the user's view and markers, since the trigger lands
      // at the same time in each.
      ui.follow = false;
      if (freshTrigger) {
        freshTrigger = false;
        clearPairs();
        ui.view = extent();
      }
    }
    if (wasRunning && !state.wave) {
      // Capture ended. Show all of it only if the user never touched the
      // view; if they zoomed or navigated, leave them where they are.
      const span = ui.view.t1 - ui.view.t0;
      const following = ui.follow;
      ui.follow = false;
      if (following && Math.abs(span - LIVE_SPAN_S) < 1e-9) showAll();
      // Zoomed while following: keep that zoom, resting on the newest data.
      else if (following) setView(state.captured_s - span, state.captured_s);
    }
    // A looping capture drops old data, which can carry a parked view out of range.
    if (!ui.follow) setView(ui.view.t0, ui.view.t1);
  },
  onConnection(connected) {
    ui.connected = connected;
    if (!connected) ui.meter = null;
  },
  onMeter(reading) {
    ui.meter = reading;
  },
  onError(message) {
    notify(message);
  },
});
let noticeTimer: ReturnType<typeof setTimeout> | undefined;

/** Show a message in the status bar for a few seconds. */
export function notify(message: string): void {
  ui.notice = message;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => (ui.notice = ''), 8000);
}

// ---- Files ----
// The backend writes and reads the files; the browser's own save and open
// dialogs choose where they go.

/** Must match MAX_CSV_ROWS in backend/files.py. */
export const MAX_CSV_ROWS = 5_000_000;

function download(url: string): void {
  const a = document.createElement('a');
  a.href = url;
  a.download = ''; // the backend names the file
  document.body.append(a);
  a.click();
  a.remove();
}

/** Save the capture on show as a JLS file. */
export function saveCapture(): void {
  download('/api/capture.jls');
}

/** Open a JLS file, replacing the capture on show. */
export async function openCapture(file: File): Promise<void> {
  ui.busy = `Opening ${file.name}…`;
  try {
    const res = await fetch(`/api/capture?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      notify(`Could not open ${file.name}: ${body.detail ?? res.statusText}`);
      return;
    }
    const notes: string[] = [];
    if (body.truncated) notes.push(`only the first ${(body.samples / body.sample_rate).toFixed(0)} s were loaded`);
    if (body.missing?.length) notes.push(`no ${body.missing.join(', ')} in the file`);
    if (notes.length) notify(`${file.name}: ${notes.join('; ')}`);
  } catch {
    notify(`Could not open ${file.name}: the backend did not answer`);
  } finally {
    ui.busy = '';
  }
}

/** Samples a CSV export of the active pair would hold; 0 without a complete pair. */
export function csvRows(): number {
  const r = pairRange(activePair());
  return r && ui.dev ? Math.round((r.t1 - r.t0) * ui.dev.sample_rate) : 0;
}

/** Export the raw samples between the active pair's markers as CSV. */
export function exportCsv(): void {
  const r = pairRange(activePair());
  if (!r) return;
  if (csvRows() > MAX_CSV_ROWS) {
    notify(`CSV export is limited to ${MAX_CSV_ROWS.toLocaleString()} samples; move the markers closer together`);
    return;
  }
  download(`/api/export.csv?t0=${r.t0}&t1=${r.t1}`);
}

// ---- Channels ----

/** The channels drawn in the timeline, in order. */
export function visibleChannels(): ChannelInfo[] {
  return ui.hideDigital ? ui.channels.filter((c) => c.kind !== 'digital') : ui.channels;
}

export function toggleDigital(): void {
  ui.hideDigital = !ui.hideDigital;
  saveFlag('hideDigital', ui.hideDigital);
}

export function toggleGrid(): void {
  ui.hideGrid = !ui.hideGrid;
  saveFlag('hideGrid', ui.hideGrid);
}

// ---- Device controls ----

export function toggleMeter(): void {
  client.send({ type: ui.dev?.meter ? 'meter.stop' : 'meter.start' });
}

// The two functions below change what the target sees. Call them only from a
// button's click handler: never from an effect, a timer or a reconnect.

/** Connect or disconnect the target. */
export function setPower(on: boolean): void {
  client.send({ type: 'power.set', on });
}

/** Clear a tripped fuse, which reconnects the target. */
export function resetFuse(): void {
  client.send({ type: 'fuse.reset' });
}

// ---- Capture control ----

/** Set by Start with a trigger: the next capture to arrive is the first of its run. */
let freshTrigger = false;

export function startCapture(): void {
  if (ui.triggers.length > 0) {
    // Armed: the previous capture stays on show, with its markers, until the trigger fires.
    freshTrigger = true;
    client.send({ type: 'capture.start', duration_s: ui.duration || 10 });
    return;
  }
  clearPairs(); // marker times belong to the capture being replaced
  ui.follow = true;
  ui.view = { t0: 0, t1: LIVE_SPAN_S };
  client.send({ type: 'capture.start', duration_s: ui.duration || null });
}

export function stopCapture(): void {
  client.send({ type: 'capture.stop' });
}

// ---- Navigation ----

/** The time range the view may cover: the retained capture, or, while a
 *  fixed-length capture is running, its whole planned length. */
export function extent(): { t0: number; t1: number } {
  const d = ui.dev;
  if (!d) return { t0: 0, t1: LIVE_SPAN_S };
  const end = d.wave && d.duration_s !== null ? d.duration_s : d.captured_s;
  return end > d.start_s ? { t0: d.start_s, t1: end } : { t0: 0, t1: LIVE_SPAN_S };
}

function minSpan(): number {
  return MIN_SPAN_SAMPLES / (ui.dev?.sample_rate ?? ui.device?.sample_rate ?? 1e6);
}

function isRunning(): boolean {
  return ui.dev?.wave ?? false;
}

/** Set the view, limiting the zoom and keeping the window inside the extent. */
export function setView(t0: number, t1: number): void {
  const ext = extent();
  const span = Math.min(ext.t1 - ext.t0, Math.max(minSpan(), t1 - t0));
  const start = Math.min(ext.t1 - span, Math.max(ext.t0, t0));
  if (start !== ui.view.t0 || start + span !== ui.view.t1) ui.view = { t0: start, t1: start + span };
}

function showAll(): void {
  ui.view = extent();
}

/** Zoom by `factor` (below 1 zooms in) keeping time `t` under the cursor. */
export function zoomAt(t: number, factor: number): void {
  const { t0, t1 } = ui.view;
  if (ui.follow && isRunning()) {
    // Following the live edge: change the span and stay pinned to the newest data.
    const ext = extent();
    const span = Math.min(ext.t1 - ext.t0, Math.max(minSpan(), (t1 - t0) * factor));
    ui.view = { t0: t1 - span, t1 };
    return;
  }
  setView(t - (t - t0) * factor, t + (t1 - t) * factor);
}

export function zoomBy(factor: number): void {
  zoomAt((ui.view.t0 + ui.view.t1) / 2, factor);
}

/** Move the view by `dt` seconds. Navigating away stops following a live capture. */
export function panBy(dt: number): void {
  ui.follow = false;
  setView(ui.view.t0 + dt, ui.view.t1 + dt);
}

/** Centre the view on `t`, keeping the zoom. */
export function centerOn(t: number): void {
  const half = (ui.view.t1 - ui.view.t0) / 2;
  ui.follow = false;
  setView(t - half, t + half);
}

export function fit(): void {
  ui.follow = false;
  showAll();
}

/** Frame the active marker pair with some margin on each side. */
export function zoomToMarkers(): void {
  const r = pairRange(activePair());
  if (!r) return;
  const half = ((r.t1 - r.t0) * 1.6) / 2 || minSpan();
  ui.follow = false;
  setView((r.t0 + r.t1) / 2 - half, (r.t0 + r.t1) / 2 + half);
}

/** Return to following the newest data of a running capture. */
export function followLive(): void {
  ui.follow = true;
}

// ---- Timing markers ----

export function activePair(): MarkerPair | undefined {
  return ui.pairs.find((p) => p.id === ui.activePair);
}

/** The pair's two times in order, or null if it is missing or incomplete. */
export function pairRange(pair: MarkerPair | undefined): { t0: number; t1: number } | null {
  if (!pair || pair.b === null) return null;
  return { t0: Math.min(pair.a, pair.b), t1: Math.max(pair.a, pair.b) };
}

function addPair(a: number, b: number | null): MarkerPair {
  // Labels run A, B, C ... and start over once every pair has been removed.
  const used = new Set(ui.pairs.map((p) => p.label));
  let n = 0;
  while (used.has(pairLabel(n))) n++;
  const id = ui.nextPairId++;
  ui.pairs.push({ id, label: pairLabel(n), a, b });
  ui.activePair = id;
  return ui.pairs[ui.pairs.length - 1];
}

function pairLabel(n: number): string {
  const letter = String.fromCharCode(65 + (n % 26));
  return n < 26 ? letter : letter + Math.floor(n / 26);
}

/** Add a pair across the middle of the view (the panel's "Add marker pair"). */
export function addPairInView(): void {
  const { t0, t1 } = ui.view;
  addPair(t0 + 0.4 * (t1 - t0), t0 + 0.6 * (t1 - t0));
}

/** Shift-drag: put the active pair's first marker at `t` (making a pair if there
 *  is none) and return it so the drag can move the second marker. */
export function beginMeasure(t: number): MarkerPair {
  const pair = activePair();
  if (!pair) return addPair(t, t);
  pair.a = t;
  pair.b = t;
  return pair;
}

/** The M key: the first press places a new pair's first marker, the next press
 *  places its second. */
export function dropMarker(t: number): void {
  const last = ui.pairs[ui.pairs.length - 1];
  if (last && last.b === null) {
    last.b = t;
    ui.activePair = last.id;
  } else {
    addPair(t, null);
  }
}

export function removePair(id: number): void {
  ui.pairs = ui.pairs.filter((p) => p.id !== id);
  if (ui.activePair === id) ui.activePair = ui.pairs[ui.pairs.length - 1]?.id ?? null;
}

export function clearPairs(): void {
  ui.pairs = [];
  ui.activePair = null;
}

// ---- Triggers ----

/** Send the trigger as edited to the backend. It applies from the next Start. */
export function sendTrigger(): void {
  client.send({
    type: 'trigger.set',
    conditions: ui.triggers.map(({ id: _id, ...cond }) => cond),
    combine: ui.combine,
    pre_s: ui.preS,
    mode: ui.trigMode,
  });
}

export function addTrigger(cond: TriggerCondition): void {
  ui.triggers.push({ ...cond, id: ui.nextTriggerId++ });
  if (ui.duration === 0) ui.duration = 10; // a triggered capture has a fixed length
  ui.tab = 'trig';
  sendTrigger();
}

export function removeTrigger(id: number): void {
  ui.triggers = ui.triggers.filter((t) => t.id !== id);
  sendTrigger();
}

export function clearTriggers(): void {
  ui.triggers = [];
  sendTrigger();
}

/** One line for a condition, such as "GPI1 · SENSOR ↓" or "Current > 5 mA for ≥ 500 µs". */
export function describeTrigger(cond: TriggerCondition): { source: string; text: string } {
  if (cond.kind === 'gpi_edge') {
    const ch = ui.channels.find((c) => c.key === `gpi${cond.gpi}`);
    return { source: ch?.name ?? `GPI${cond.gpi}`, text: cond.edge === 'rising' ? 'Rising edge' : 'Falling edge' };
  }
  const level = `${cond.direction === 'above' ? '>' : '<'} ${fmtCurrent(cond.level_a)}`;
  return { source: 'Current', text: cond.min_s > 0 ? `${level} for ≥ ${fmtTime(cond.min_s)}` : level };
}
