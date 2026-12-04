// App-wide reactive state and the single backend connection.
// Components read `ui` directly and change it through the helpers below.

import type { ChannelInfo, DeviceInfo, DeviceState } from './protocol';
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

export interface TriggerCard {
  id: number;
  source: string;
  cond: string;
  color: string;
}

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

  tab: 'meas' as PanelTab,
  meterOpen: true,

  // UI-only until the trigger milestone: nothing here reaches the backend.
  triggers: [] as TriggerCard[],
  nextTriggerId: 1,
});

export const client = new Client({
  onHello(msg) {
    ui.device = msg.device;
    ui.channels = msg.channels;
    ui.dev = msg.state;
    ui.follow = msg.state.wave; // joined mid-capture: go to the live edge
    if (!msg.state.wave) showAll();
  },
  onState(state) {
    const wasRunning = ui.dev?.wave ?? false;
    ui.dev = state;
    if (wasRunning && !state.wave) {
      // Capture ended. If the user was watching it live, show all of it;
      // if they had navigated somewhere, leave them there.
      if (ui.follow) showAll();
      ui.follow = false;
    }
    // A looping capture drops old data, which can carry a parked view out of range.
    if (!ui.follow) setView(ui.view.t0, ui.view.t1);
  },
  onConnection(connected) {
    ui.connected = connected;
  },
});

// ---- Capture control ----

export function startCapture(): void {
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
  return MIN_SPAN_SAMPLES / (ui.device?.sample_rate ?? 1e6);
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

// ---- Triggers (local only) ----

export function addTrigger(card: Omit<TriggerCard, 'id'>): void {
  ui.triggers.push({ ...card, id: ui.nextTriggerId++ });
  ui.tab = 'trig';
}

export function removeTrigger(id: number): void {
  ui.triggers = ui.triggers.filter((t) => t.id !== id);
}

export function clearTriggers(): void {
  ui.triggers = [];
}
