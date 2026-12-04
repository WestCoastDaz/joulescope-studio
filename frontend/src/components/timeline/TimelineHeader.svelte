<script lang="ts">
  import { rulerTicks } from '../../lib/format';
  import type { ViewFrame } from '../../lib/protocol';
  import { client, ui } from '../../lib/state.svelte';
  import TraceCanvas from './TraceCanvas.svelte';

  // Range label, overview strip (whole capture, current only, with a box marking
  // the visible window) and the time ruler.

  const CURRENT = 0; // channel id drawn in the overview

  const t0 = $derived(ui.view.t0);
  const t1 = $derived(ui.view.t1);
  const captured = $derived(ui.dev?.captured_s ?? 0);
  const pct = (t: number) => ((t - t0) / (t1 - t0)) * 100;
  const ticks = $derived(rulerTicks(t0, t1));

  let stripW = $state(0);
  let overview = $state.raw<ViewFrame | null>(null);

  // The overview shows the whole capture, so it only reloads when that changes.
  $effect(() => {
    if (!ui.connected || stripW <= 0 || captured <= 0) {
      overview = null;
      return;
    }
    let stale = false;
    const px = Math.round(stripW * (window.devicePixelRatio || 1));
    client
      .requestView(0, captured, px, [CURRENT])
      .then((f) => !stale && (overview = f))
      .catch(() => {});
    return () => {
      stale = true;
    };
  });
</script>

<div class="header">
  <div class="range">{t0.toFixed(4)} – {t1.toFixed(4)} s</div>
  <div class="strip" bind:clientWidth={stripW}>
    <div class="overview">
      <div class="trace">
        <TraceCanvas frame={overview} channelId={CURRENT} t0={0} t1={captured} lo={0} hi={0.0135} color="#f5a524" fillAlpha={0.35} lineWidth={1} pad={0} />
      </div>
      <div class="caption">Overview</div>
      {#if captured > 0}
        <div class="viewport" style:left="{(t0 / captured) * 100}%" style:width="{((t1 - t0) / captured) * 100}%"></div>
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
    align-items: center;
    padding: 0 12px;
    border-right: 1px solid var(--border);
    font-size: 12px;
    color: var(--muted);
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
  }
</style>
