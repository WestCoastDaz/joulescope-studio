// Number formatting shared by the labels, panels and ruler. Inputs are SI base units.

/** Placeholder for a value that is not available yet. */
export const DASH = '—';

export function fmtCurrent(a: number): string {
  return Math.abs(a) >= 1e-3 ? (a * 1e3).toFixed(3) + ' mA' : (a * 1e6).toFixed(2) + ' µA';
}

export function fmtVoltage(v: number): string {
  return v.toFixed(4) + ' V';
}

export function fmtPower(w: number): string {
  return Math.abs(w) >= 1e-3 ? (w * 1e3).toFixed(2) + ' mW' : (w * 1e6).toFixed(1) + ' µW';
}

const SI_PREFIXES: [number, string][] = [
  [1, ''],
  [1e-3, 'm'],
  [1e-6, 'µ'],
  [1e-9, 'n'],
];

/** A value with an SI prefix and about four significant digits, e.g. 12.34 µC. */
export function fmtSI(value: number, unit: string): string {
  const abs = Math.abs(value);
  const [scale, prefix] = SI_PREFIXES.find(([s]) => abs >= s) ?? SI_PREFIXES[SI_PREFIXES.length - 1];
  const x = value / scale;
  const digits = Math.abs(x) >= 100 ? 1 : Math.abs(x) >= 10 ? 2 : 3;
  return `${x.toFixed(digits)} ${prefix}${unit}`;
}

/** A battery-life estimate in the largest sensible unit. */
export function fmtLife(hours: number): string {
  if (hours >= 24 * 365) return (hours / (24 * 365)).toFixed(1) + ' years';
  if (hours >= 24) return (hours / 24).toFixed(1) + ' days';
  return hours.toFixed(1) + ' h';
}

export function fmtTime(s: number): string {
  if (s >= 1) return s.toFixed(3) + ' s';
  if (s >= 1e-3) return (s * 1e3).toFixed(2) + ' ms';
  return (s * 1e6).toFixed(1) + ' µs';
}

export function fmtBytes(n: number): string {
  if (n >= 1e9) return (n / 1e9).toFixed(1) + ' GB';
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + ' MB';
  return Math.max(1, Math.round(n / 1e3)) + ' kB';
}

/** A capture length such as "30 s", "1 min 56 s" or "1 h 30 min", rounded down to whole units. */
export function fmtDuration(s: number): string {
  if (s < 60) return `${s < 10 ? Math.floor(s * 10) / 10 : Math.floor(s)} s`;
  if (s < 3600) {
    const sec = Math.floor(s % 60);
    return `${Math.floor(s / 60)} min` + (s < 600 && sec ? ` ${sec} s` : '');
  }
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}

export function fmtSampleRate(hz: number): string {
  if (hz >= 1e6) return hz / 1e6 + ' MS/s';
  if (hz >= 1e3) return hz / 1e3 + ' kS/s';
  return hz + ' S/s';
}

/** A time with enough decimals to tell the two ends of a `span`-wide window apart. */
export function fmtTimeAt(t: number, span: number): string {
  const dec = Math.min(7, Math.max(3, Math.ceil(-Math.log10(span)) + 2));
  return t.toFixed(dec);
}

export interface Tick {
  t: number;
  label: string;
}

/** Ruler ticks on a 1-2-5 grid, aiming for about ten across the view. */
export function rulerTicks(t0: number, t1: number): Tick[] {
  const raw = (t1 - t0) / 10;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const dec = Math.max(0, -Math.floor(Math.log10(step)));
  const ticks: Tick[] = [];
  for (let k = Math.ceil(t0 / step); k * step < t1; k++) {
    ticks.push({ t: k * step, label: (k * step).toFixed(dec) + ' s' });
  }
  return ticks;
}
