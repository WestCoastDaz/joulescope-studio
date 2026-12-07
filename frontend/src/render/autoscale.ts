import type { ViewFrame } from '../lib/protocol';

/** Round up to 1, 2 or 5 times a power of ten. */
export function niceStep(x: number): number {
  const p = 10 ** Math.floor(Math.log10(x));
  const m = x / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}

/**
 * Vertical range that fits a channel's envelope in a frame. The ends sit on
 * round numbers so the scale holds still while the data moves a little.
 * Returns null when the frame has no data for the channel.
 */
export function autoRange(
  frame: ViewFrame | null,
  channelId: number,
  minSpan: number,
  /** Fit the average alone, for when the extremes are not drawn. */
  meanOnly = false,
): { lo: number; hi: number } | null {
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
  if (lo > hi) return null;
  const step = niceStep(Math.max(hi - lo, minSpan) / 4);
  lo = Math.floor(lo / step) * step;
  hi = Math.ceil(hi / step) * step;
  if (hi - lo < step) hi = lo + step;
  // A little headroom so the trace never touches the row's edge.
  const pad = (hi - lo) * 0.04;
  return { lo: lo - pad, hi: hi + pad };
}
