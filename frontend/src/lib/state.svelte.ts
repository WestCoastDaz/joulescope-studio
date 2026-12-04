// App-wide reactive state and the single backend connection.
// Components read `ui` directly and change it through the helpers below.

import type { ChannelInfo, DeviceInfo, DeviceState } from './protocol';
import { Client } from './ws';

export type PanelTab = 'meas' | 'markers' | 'trig';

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

export const ui = $state({
  // From the backend: `hello` fills device and channels, `state` messages update dev.
  connected: false,
  device: null as DeviceInfo | null,
  channels: [] as ChannelInfo[],
  dev: null as DeviceState | null,

  // The mockup's default view and marker pair. Navigation and dragging come later.
  view: { t0: 4.1915, t1: 4.2215 },
  markers: { a: 4.2, b: 4.213 },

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
  },
  onState(state) {
    ui.dev = state;
  },
  onConnection(connected) {
    ui.connected = connected;
  },
});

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
