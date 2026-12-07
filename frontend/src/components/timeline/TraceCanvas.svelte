<script lang="ts">
  import { rulerTicks } from '../../lib/format';
  import type { ViewFrame } from '../../lib/protocol';
  import { niceStep } from '../../render/autoscale';
  import { drawAnalog, drawEnvelope, withAlpha } from '../../render/envelope';

  interface Props {
    frame: ViewFrame | null;
    channelId: number;
    /** Time span mapped onto the canvas width. */
    t0: number;
    t1: number;
    /** Values at the bottom and top of the plot. */
    lo: number;
    hi: number;
    color: string;
    fillAlpha?: number;
    lineWidth?: number;
    /** Vertical padding in CSS pixels. */
    pad?: number;
    /** Grid lines behind the trace: at the ruler's ticks ('time'), or those plus labelled value lines ('both'). */
    grid?: 'none' | 'time' | 'both';
    /** 'envelope' is the plain min/max band. The others draw the average, with the extremes as chosen. */
    mode?: 'envelope' | 'off' | 'lines' | 'fill1' | 'fill2';
    /** Labels the value lines. */
    format?: (v: number) => string;
  }
  let { frame, channelId, t0, t1, lo, hi, color, fillAlpha = 0.18, lineWidth = 1.5, pad = 4, grid = 'none', mode = 'envelope', format }: Props = $props();

  const GRID = 'rgba(255, 255, 255, 0.07)';
  const GRID_ZERO = 'rgba(255, 255, 255, 0.2)';
  const GRID_TEXT = 'rgba(154, 161, 170, 0.75)';

  function drawGrid(ctx: CanvasRenderingContext2D, w: number, h: number, dpr: number): void {
    const line = Math.max(1, Math.round(dpr));
    ctx.fillStyle = GRID;
    if (t1 > t0) {
      for (const tk of rulerTicks(t0, t1)) {
        ctx.fillRect(Math.round(((tk.t - t0) / (t1 - t0)) * w), 0, line, h);
      }
    }
    if (grid !== 'both' || !(hi > lo)) return;
    // About one value line per 40 px of row height, on round numbers.
    const step = niceStep((hi - lo) / Math.max(2, Math.floor(h / dpr / 40)));
    const plotH = h - 2 * pad * dpr;
    ctx.font = `${10 * dpr}px 'JetBrains Mono Variable', 'JetBrains Mono', ui-monospace, monospace`;
    ctx.textBaseline = 'bottom';
    for (let k = Math.ceil(lo / step); k * step <= hi; k++) {
      const y = Math.round(pad * dpr + plotH - ((k * step - lo) / (hi - lo)) * plotH);
      ctx.fillStyle = k === 0 ? GRID_ZERO : GRID;
      ctx.fillRect(0, y, w, line);
      if (format && y > 13 * dpr) {
        ctx.fillStyle = GRID_TEXT;
        ctx.fillText(format(k * step), 4 * dpr, y - 1 * dpr);
      }
    }
  }

  let canvas = $state<HTMLCanvasElement>();
  let size = $state({ w: 0, h: 0 });

  // Track the CSS size; the canvas fills its positioned parent.
  $effect(() => {
    const el = canvas;
    if (!el) return;
    const ro = new ResizeObserver(() => (size = { w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  });

  // Redraw whenever the size, the frame or the scales change. The backing store
  // is sized in device pixels so traces stay sharp on high-DPI displays.
  $effect(() => {
    const el = canvas;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.round(size.w * dpr);
    const h = Math.round(size.h * dpr);
    if (!el || !w || !h) return;
    if (el.width !== w) el.width = w;
    if (el.height !== h) el.height = h;
    const ctx = el.getContext('2d')!;
    ctx.clearRect(0, 0, w, h);
    if (grid !== 'none') drawGrid(ctx, w, h, dpr);

    const data = frame?.channels.get(channelId);
    if (!frame || !data) return;
    const options = {
      min: data.min,
      max: data.max,
      frameT0: frame.t0,
      frameT1: frame.t1,
      raw: frame.raw,
      viewT0: t0,
      viewT1: t1,
      width: w,
      height: h,
      padY: pad * dpr,
      lo,
      hi,
      stroke: color,
      fill: withAlpha(color, fillAlpha),
      lineWidth: lineWidth * dpr,
    };
    if (mode === 'envelope' || !data.mean) {
      drawEnvelope(ctx, options);
    } else {
      drawAnalog(ctx, {
        ...options,
        mean: data.mean,
        std: data.std,
        mode,
        minMaxStroke: withAlpha(color, 0.55),
        stdFill: withAlpha(color, 0.3),
        thin: Math.max(1, dpr),
      });
    }
  });
</script>

<canvas bind:this={canvas} aria-hidden="true"></canvas>

<style>
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: block;
  }
</style>
