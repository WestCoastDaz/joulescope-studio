import type { ViewFrame } from '../lib/protocol';

/** Round up to 1, 2 or 5 times a power of ten. */
export function niceStep(x: number): number {
  const p = 10 ** Math.floor(Math.log10(x));
  const m = x / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}

export interface Range {
  lo: number;
  hi: number;
}

/** The lowest and highest value a channel reaches in a frame, or null with no data. */
export function dataExtent(frame: ViewFrame | null, channelId: number, meanOnly = false): Range | null {
  let data = frame?.channels.get(channelId);
  if (!data) return null;
  if (meanOnly && data.mean) data = { ...data, min: data.mean, max: data.mean };
  let lo = Infinity;
  let hi = -Infinity;
  for (let k = 0; k < data.min.length; k++) {
    const a = data.min[k];
    if (Number.isNaN(a)) continue;
    if (a < lo) lo = a;
    if (data.max[k] > hi) hi = data.max[k];
  }
  return lo > hi ? null : { lo, hi };
}

/** A vertical range around an extent, with its ends on round numbers. */
export function niceRange(extent: Range, minSpan: number): Range {
  const step = niceStep(Math.max(extent.hi - extent.lo, minSpan) / 4);
  const lo = Math.floor(extent.lo / step) * step;
  let hi = Math.ceil(extent.hi / step) * step;
  if (hi - lo < step) hi = lo + step;
  // A little headroom so the trace never touches the row's edge.
  const pad = (hi - lo) * 0.04;
  return { lo: lo - pad, hi: hi + pad };
}

/**
 * Vertical range that fits a channel's envelope in a frame.
 * Returns null when the frame has no data for the channel.
 */
export function autoRange(
  frame: ViewFrame | null,
  channelId: number,
  minSpan: number,
  /** Fit the average alone, for when the extremes are not drawn. */
  meanOnly = false,
): Range | null {
  const extent = dataExtent(frame, channelId, meanOnly);
  return extent && niceRange(extent, minSpan);
}

/** How long the data must stay small before a held scale closes in on it. */
export const SHRINK_AFTER_MS = 2000;
/** "Small" means the data spans less than this share of the held extent. */
export const SHRINK_BELOW = 0.5;

/**
 * Keeps a scale steady while a live trace scrolls. The extent grows at once
 * when the data outgrows it, so nothing is ever clipped, but it only shrinks
 * after the data has stayed well inside it for a while. Without this the scale
 * jumps each time a pulse scrolls into or out of the window.
 */
export class HeldExtent {
  private held: Range | null = null;
  private smallSince: number | null = null;
  private key = '';

  reset(): void {
    this.held = null;
    this.smallSince = null;
  }

  /** `key` names the view; a different key starts again from the data. */
  update(extent: Range, nowMs: number, key = ''): Range {
    if (key !== this.key) {
      this.key = key;
      this.reset();
    }
    const held = this.held;
    if (!held) return (this.held = { ...extent });
    held.lo = Math.min(held.lo, extent.lo);
    held.hi = Math.max(held.hi, extent.hi);
    if (extent.hi - extent.lo >= (held.hi - held.lo) * SHRINK_BELOW) {
      this.smallSince = null;
    } else if (this.smallSince === null) {
      this.smallSince = nowMs;
    } else if (nowMs - this.smallSince >= SHRINK_AFTER_MS) {
      this.held = { ...extent };
      this.smallSince = null;
    }
    return this.held!;
  }
}
