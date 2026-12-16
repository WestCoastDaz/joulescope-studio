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
  /** The pair's own colour, used for its lines, tags and shaded span. */
  color: string;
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

// View preferences (grid, min/max mode, pins, duration, GPI rows) are kept by
// the backend in its settings file, so they survive a restart of the app. They
// are read from each `hello` and sent back one at a time as they change.

/** How the analog rows show each bin's extremes, as in the official Joulescope UI. */
export type MinMaxMode = 'off' | 'lines' | 'fill1' | 'fill2';
export const MIN_MAX_MODES: { value: MinMaxMode; label: string; hint: string }[] = [
  { value: 'off', label: 'Off', hint: 'Average only' },
  { value: 'lines', label: 'Lines', hint: 'Average, with min and max as lines' },
  { value: 'fill1', label: 'Fill 1', hint: 'Average, with the min to max range shaded' },
  { value: 'fill2', label: 'Fill 2', hint: 'Fill 1 plus a darker band of one standard deviation' },
];

/** Which edges of the view hold on to the data while a capture runs, as in the
 *  official Joulescope UI: right follows the newest sample, left stays on the
 *  oldest, both show the whole capture as it grows. */
export type PinSide = 'left' | 'right';

/** Capture lengths offered in the top bar, in seconds. */
export const DURATIONS = [1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600];

function savePref(key: string, value: boolean | number | string): void {
  client.send({ type: 'settings.set', settings: { ui: { [key]: value } } });
}

/** Take up the preferences saved by a previous run. Anything missing or
 *  unrecognised keeps its default. */
function applyPrefs(p: Record<string, unknown>): void {
  if (typeof p.hideDigital === 'boolean') ui.hideDigital = p.hideDigital;
  if (typeof p.hideGrid === 'boolean') ui.hideGrid = p.hideGrid;
  const mode = MIN_MAX_MODES.find((m) => m.value === p.minMax);
  if (mode) ui.minMax = mode.value;
  if (p.tab === 'meas' || p.tab === 'markers' || p.tab === 'trig') ui.tab = p.tab;
  if (typeof p.panelOpen === 'boolean') ui.panelOpen = p.panelOpen;
  if (typeof p.pins === 'string') ui.pins = { left: p.pins.includes('l'), right: p.pins.includes('r') };
  if (typeof p.duration === 'number' && (p.duration === 0 || DURATIONS.includes(p.duration))) ui.duration = p.duration;
}

/** Show one of the right-hand panels, pulling the panel out if it is closed. */
export function setTab(tab: PanelTab): void {
  if (ui.tab !== tab) {
    ui.tab = tab;
    savePref('tab', tab);
  }
  setPanelOpen(true);
}

export function setPanelOpen(open: boolean): void {
  if (ui.panelOpen === open) return;
  ui.panelOpen = open;
  savePref('panelOpen', open);
}

/** A click on the icon rail: the open panel's own icon pushes it back in, any
 *  other pulls that panel out. */
export function railClick(tab: PanelTab): void {
  if (ui.panelOpen && ui.tab === tab) setPanelOpen(false);
  else setTab(tab);
}

export function setMinMax(mode: MinMaxMode): void {
  ui.minMax = mode;
  savePref('minMax', mode);
}

export function saveDuration(): void {
  savePref('duration', ui.duration);
}

export const ui = $state({
  // From the backend: `hello` fills device and channels, `state` messages update dev.
  connected: false,
  device: null as DeviceInfo | null,
  channels: [] as ChannelInfo[],
  dev: null as DeviceState | null,

  /** The visible time window. Change it through the navigation helpers below. */
  view: { t0: 0, t1: LIVE_SPAN_S },
  /** While a capture runs: the right edge is pinned to the newest data. */
  follow: true,
  /** While a capture runs: the left edge is pinned to the oldest data. */
  pinLeft: false,
  /** The pins each capture starts with. */
  pins: { left: false, right: true },
  /** Timing marker pairs. The active one drives the Measurements panel. */
  pairs: [] as MarkerPair[],
  activePair: null as number | null,
  nextPairId: 1,

  /** Capture length in seconds chosen in the top bar; 0 means looping. */
  duration: 10,

  /** Hide the GPI rows. */
  hideDigital: false,
  hideGrid: false,
  minMax: 'fill2' as MinMaxMode,

  tab: 'meas' as PanelTab,
  /** Whether the right-hand panel is pulled out; closed leaves just its icon rail. */
  panelOpen: true,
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
    applyPrefs(msg.state.settings.ui);
    // Adopt the backend's trigger, so a reload or a second window agrees with it.
    const trig = msg.state.trigger;
    ui.triggers = trig.conditions.map((c) => ({ ...c, id: ui.nextTriggerId++ }));
    ui.combine = trig.combine;
    ui.preS = trig.pre_s;
    ui.trigMode = trig.mode;
    const live = msg.state.wave && !msg.state.armed && msg.state.trigger_s === null;
    // Joined mid-capture: take up the pins.
    ui.follow = live && ui.pins.right;
    ui.pinLeft = live && ui.pins.left;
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
      unpin();
      ui.view = extent();
    }
    if (!state.meter) ui.meter = null;
    if (wasArmed && !state.armed && state.wave) {
      // The trigger fired and a new capture replaced the one on show. A
      // triggered capture is drawn on a fixed window that fills from the left.
      // The first one after Start shows the whole planned length; later ones in
      // repeat mode keep the user's view and markers, since the trigger lands
      // at the same time in each.
      unpin();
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
      const both = following && ui.pinLeft;
      unpin();
      if (both || (following && Math.abs(span - LIVE_SPAN_S) < 1e-9)) showAll();
      // Zoomed while following: keep that zoom, resting on the newest data.
      else if (following) setView(state.captured_s - span, state.captured_s);
    }
    if (state.wave && !state.armed && ui.pinLeft) {
      // Left edge pinned: with the right pinned too the view is everything
      // held so far; otherwise it keeps its width and the data fills it.
      const span = ui.follow ? Math.max(minSpan(), state.captured_s - state.start_s) : ui.view.t1 - ui.view.t0;
      if (ui.view.t0 !== state.start_s || ui.view.t1 !== state.start_s + span) {
        ui.view = { t0: state.start_s, t1: state.start_s + span };
      }
    } else if (!ui.follow) {
      // A looping capture drops old data, which can carry a parked view out of range.
      setView(ui.view.t0, ui.view.t1);
    }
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

// ---- Settings ----

/** Change settings the backend keeps: memory limit, sample rate, battery capacity. */
export function setSettings(settings: { memory_limit_mb?: number; sample_rate?: number; battery_mah?: number }): void {
  client.send({ type: 'settings.set', settings });
}

/** Whether a capture of `seconds` fits in the memory limit at the present sample rate. */
export function fits(seconds: number): boolean {
  const m = ui.dev?.memory;
  return !m || seconds * m.bytes_per_s <= m.limit;
}

// ---- Channels ----

/** The channels drawn in the timeline, in order. */
export function visibleChannels(): ChannelInfo[] {
  return ui.hideDigital ? ui.channels.filter((c) => c.kind !== 'digital') : ui.channels;
}

export function toggleDigital(): void {
  ui.hideDigital = !ui.hideDigital;
  savePref('hideDigital', ui.hideDigital);
}

export function toggleGrid(): void {
  ui.hideGrid = !ui.hideGrid;
  savePref('hideGrid', ui.hideGrid);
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
  ui.follow = ui.pins.right;
  ui.pinLeft = ui.pins.left;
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

export function isRunning(): boolean {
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
  // Both edges pinned leaves no room to zoom, so zooming lets go of the left.
  if (ui.follow && ui.pinLeft && isRunning()) ui.pinLeft = false;
  if (ui.pinLeft && isRunning()) {
    // Left edge pinned: change the width and stay on the oldest data.
    const most = ui.dev?.duration_s ?? ui.dev?.memory.loop_s ?? Infinity;
    ui.view = { t0, t1: t0 + Math.min(most, Math.max(minSpan(), (t1 - t0) * factor)) };
    return;
  }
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

/** Let go of both edges: the view stays where the user puts it. */
export function unpin(): void {
  ui.follow = false;
  ui.pinLeft = false;
}

/** Pin or release one edge of the view. Applies now if a capture is running,
 *  and to every capture started from now on. */
export function togglePin(side: PinSide): void {
  const d = ui.dev;
  const running = !!d && d.wave && !d.armed;
  if (side === 'right') {
    ui.pins.right = running ? !ui.follow : !ui.pins.right;
    if (running) ui.follow = ui.pins.right;
  } else {
    ui.pins.left = running ? !ui.pinLeft : !ui.pins.left;
    if (running) ui.pinLeft = ui.pins.left;
  }
  savePref('pins', (ui.pins.left ? 'l' : '') + (ui.pins.right ? 'r' : ''));
}

/** Move the view by `dt` seconds. Navigating away releases the pins of a live capture. */
export function panBy(dt: number): void {
  unpin();
  setView(ui.view.t0 + dt, ui.view.t1 + dt);
}

/** Centre the view on `t`, keeping the zoom. */
export function centerOn(t: number): void {
  const half = (ui.view.t1 - ui.view.t0) / 2;
  unpin();
  setView(t - half, t + half);
}

export function fit(): void {
  unpin();
  showAll();
}

/** Frame the active marker pair with some margin on each side. */
export function zoomToMarkers(): void {
  const r = pairRange(activePair());
  if (!r) return;
  const half = ((r.t1 - r.t0) * 1.6) / 2 || minSpan();
  unpin();
  setView((r.t0 + r.t1) / 2 - half, (r.t0 + r.t1) / 2 + half);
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

/** One colour per pair letter, chosen to stand apart from each other and from
 *  the channel colours, and dark enough for white text. They repeat after F. */
export const PAIR_COLORS = ['#3b82f6', '#d6409f', '#0f9d8a', '#e5611a', '#8b5cf6', '#5c9a1f'];

function addPair(a: number, b: number | null): MarkerPair {
  // Labels run A, B, C ... and start over once every pair has been removed.
  const used = new Set(ui.pairs.map((p) => p.label));
  let n = 0;
  while (used.has(pairLabel(n))) n++;
  const id = ui.nextPairId++;
  ui.pairs.push({ id, label: pairLabel(n), color: PAIR_COLORS[n % PAIR_COLORS.length], a, b });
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

/** Shift+M: a whole pair centred on `t`, a fifth of the view wide. */
export function addPairAt(t: number): void {
  const half = 0.1 * (ui.view.t1 - ui.view.t0);
  const ext = extent();
  const clamp = (x: number) => Math.min(ext.t1, Math.max(ext.t0, x));
  addPair(clamp(t - half), clamp(t + half));
}

/** The 1 and 2 keys: move that marker of the active pair to `t`. With no pair
 *  yet, 1 starts one; 2 also places a second marker that is still missing. */
export function moveMarker(which: 'a' | 'b', t: number): void {
  const pair = activePair();
  if (pair) pair[which] = t;
  else if (which === 'a') addPair(t, null);
}

/** The [ and ] keys: make the next or previous pair the active one. */
export function cyclePair(step: 1 | -1): void {
  const n = ui.pairs.length;
  if (n === 0) return;
  const i = ui.pairs.findIndex((p) => p.id === ui.activePair);
  ui.activePair = ui.pairs[(i + step + n) % n].id;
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
  setTab('trig');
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
