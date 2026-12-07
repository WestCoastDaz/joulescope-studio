<script lang="ts">
  import { fmtTimeAt, rulerTicks } from '../../lib/format';
  import type { ViewFrame } from '../../lib/protocol';
  import { centerOn, client, extent, ui } from '../../lib/state.svelte';
  import { autoRange } from '../../render/autoscale';
  import TraceCanvas from './TraceCanvas.svelte';

  // Range label, overview strip (whole capture, current only, with a box marking
  // the visible window) and the time ruler.

  const CURRENT = 0; // channel id drawn in the overview

  const t0 = $derived(ui.view.t0);
  const t1 = $derived(ui.view.t1);
  const running = $derived(ui.dev?.wave ?? false);
  const captured = $derived(ui.dev?.captured_s ?? 0);
  // The strip spans everything the view can reach. While a fixed-length capture
  // runs that is its full planned duration, so the strip fills from the left.
  const ext = $derived(extent());
  const total = $derived(ext.t1 - ext.t0);
  const pct = (t: number) => ((t - t0) / (t1 - t0)) * 100;
  const ticks = $derived(rulerTicks(t0, t1));

  // The viewport box, clipped to the strip.
  const box = $derived.by(() => {
    const left = Math.max(0, (t0 - ext.t0) / total);
    const right = Math.min(1, (t1 - ext.t0) / total);
    return { left: left * 100, width: Math.max(0, right - left) * 100 };
  });

  let stripW = $state(0);
  let overview = $state.raw<ViewFrame | null>(null);
  // Vertical scale of the overview: whatever the whole capture spans.
  const scale = $derived(autoRange(overview, CURRENT, 1e-6) ?? { lo: 0, hi: 0.0135 });

  const LIVE_REFRESH_MS = 100;
  let liveBusy = false;
  let liveLast = 0;

  $effect(() => {
    if (!ui.connected || stripW <= 0 || captured <= 0) {
      overview = null;
      return;
    }
    const px = Math.round(stripW * (window.devicePixelRatio || 1));
    const { t0: from, t1: to } = ext;

    if (running) {
      // `captured` changes 20 times a second; refresh at a steadier, slower pace.
      const now = performance.now();
      if (liveBusy || now - liveLast < LIVE_REFRESH_MS) return;
      liveBusy = true;
      liveLast = now;
      client
        .requestView(from, to, px, [CURRENT])
        .then((f) => ui.dev?.wave && (overview = f))
        .catch(() => {})
        .finally(() => (liveBusy = false));
      return;
    }

    // Stopped: the overview only reloads when the capture or the width changes.
    let stale = false;
    client
      .requestView(from, to, px, [CURRENT])
      .then((f) => !stale && (overview = f))
      .catch(() => {});
    return () => {
      stale = true;
    };
  });

  // Click or drag in the overview to move the view there.
  let strip = $state<HTMLDivElement>();
  let moving = false;

  function jump(e: PointerEvent) {
    const r = strip!.getBoundingClientRect();
    centerOn(ext.t0 + ((e.clientX - r.left) / r.width) * total);
  }
  function onpointerdown(e: PointerEvent) {
    if (e.button !== 0 || captured <= 0) return;
    moving = true;
    strip!.setPointerCapture(e.pointerId);
    jump(e);
  }
  function onpointermove(e: PointerEvent) {
    if (moving) jump(e);
  }
  function onpointerup() {
    moving = false;
  }

  // What the timeline is showing: a file, a capture being recorded, or a finished one.
  const showing = $derived.by(() => {
    const d = ui.dev;
    if (!d) return null;
    if (d.source) return { kind: 'file', text: d.source, title: `Showing file ${d.source}. This is a saved capture, not live.` };
    if (d.captured_s <= d.start_s) return null;
    if (d.wave && !d.armed) return { kind: 'live', text: 'Live', title: 'Recording from the device' };
    return { kind: 'done', text: 'Stopped capture', title: 'Recorded from the device; not live' };
  });
</script>

<div class="header">
  <div class="range {showing?.kind ?? ''}">
    {#if showing}
      <div class="showing" role="status" title={showing.title}>
        {#if showing.kind === 'file'}
          <span class="tag">File</span>
        {:else}
          <span class="dot" aria-hidden="true"></span>
        {/if}
        <span class="name">{showing.text}</span>
      </div>
    {/if}
    <div>{fmtTimeAt(t0, t1 - t0)} – {fmtTimeAt(t1, t1 - t0)} s</div>
  </div>
  <div class="strip" bind:clientWidth={stripW}>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="overview" bind:this={strip} {onpointerdown} {onpointermove} {onpointerup} onpointercancel={onpointerup}>
      <div class="trace">
        <TraceCanvas frame={overview} channelId={CURRENT} t0={ext.t0} t1={ext.t1} lo={scale.lo} hi={scale.hi} color="#f5a524" fillAlpha={0.35} lineWidth={1} pad={0} />
      </div>
      <div class="caption">Overview</div>
      {#if captured > 0}
        <div class="viewport" style:left="{box.left}%" style:width="{box.width}%"></div>
      {/if}
    </div>
    {#each ticks as tk (tk.t)}
      <div class="tick mono" style:left="{pct(tk.t)}%">{tk.label}</div>
    {/each}
  </div>
</div>

<style>
  .header {
    display: flex;
    height: 52px;
    border-bottom: 1px solid var(--border);
    background: var(--strip);
  }
  .range {
    width: var(--label-w);
    flex-shrink: 0;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 3px;
    padding: 0 12px;
    border-right: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
  }
  .range.file {
    background: #1f2a3d;
    box-shadow: inset 3px 0 0 var(--marker);
  }
  .showing {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    font-weight: 600;
    color: var(--text);
  }
  .name {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .tag {
    padding: 1px 5px;
    border-radius: 4px;
    background: var(--marker);
    color: #fff;
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .dot {
    flex-shrink: 0;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--muted);
  }
  .live .dot {
    background: var(--stop);
    animation: pulse 1.2s ease-in-out infinite;
  }
  .live .name {
    color: var(--bad);
  }
  @keyframes pulse {
    50% {
      opacity: 0.35;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .live .dot {
      animation: none;
    }
  }
  .strip {
    flex: 1;
    position: relative;
    overflow: hidden;
  }
  .overview {
    position: absolute;
    left: 0;
    right: 0;
    top: 0;
    height: 22px;
    border-bottom: 1px solid var(--border);
    cursor: pointer;
    touch-action: none;
  }
  .trace {
    position: absolute;
    inset: 3px 0;
  }
  .caption {
    position: absolute;
    top: 3px;
    left: 10px;
    font-size: 11px;
    color: var(--muted);
    pointer-events: none;
  }
  .viewport {
    position: absolute;
    top: 1px;
    bottom: 1px;
    min-width: 4px;
    border-radius: 3px;
    border: 1px solid var(--marker-hi);
    background: rgba(127, 179, 255, 0.18);
    box-sizing: border-box;
    pointer-events: none;
  }
  .tick {
    position: absolute;
    top: 22px;
    bottom: 0;
    border-left: 1px solid #3a3f46;
    padding-left: 5px;
    font-size: 11px;
    color: var(--muted);
    line-height: 30px;
    white-space: nowrap;
    pointer-events: none;
  }
</style>
