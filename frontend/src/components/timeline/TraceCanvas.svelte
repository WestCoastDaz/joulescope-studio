<script lang="ts">
  import type { ViewFrame } from '../../lib/protocol';
  import { drawEnvelope, withAlpha } from '../../render/envelope';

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
  }
  let { frame, channelId, t0, t1, lo, hi, color, fillAlpha = 0.18, lineWidth = 1.5, pad = 4 }: Props = $props();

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

    const data = frame?.channels.get(channelId);
    if (!frame || !data) return;
    drawEnvelope(ctx, {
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
    });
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
