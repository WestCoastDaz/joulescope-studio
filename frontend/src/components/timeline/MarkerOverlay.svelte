<script lang="ts">
  import { ui } from '../../lib/state.svelte';

  // The overlay spans exactly the trace area (everything right of the labels), so
  // its width is also what the timeline uses to decide how many bins to request.
  let { width = $bindable(0) }: { width?: number } = $props();

  // Marker positions as a percentage of the visible window.
  const pct = (t: number) => ((t - ui.view.t0) / (ui.view.t1 - ui.view.t0)) * 100;
  const a = $derived(pct(ui.markers.a));
  const b = $derived(pct(ui.markers.b));
  const visible = (p: number) => p >= 0 && p <= 100;
</script>

<div class="overlay" bind:clientWidth={width}>
  {#if b > 0 && a < 100}
    <div class="selection" style:left="{Math.max(0, a)}%" style:width="{Math.min(100, b) - Math.max(0, a)}%"></div>
  {/if}
  {#if visible(a)}
    <div class="marker" style:left="{a}%"><span>A1</span></div>
  {/if}
  {#if visible(b)}
    <div class="marker" style:left="{b}%"><span>A2</span></div>
  {/if}
</div>

<style>
  .overlay {
    position: absolute;
    top: 0;
    bottom: 0;
    left: var(--label-w);
    right: 0;
    pointer-events: none;
    overflow: hidden;
  }
  .selection {
    position: absolute;
    top: 0;
    bottom: 0;
    background: rgba(127, 179, 255, 0.08);
  }
  .marker {
    position: absolute;
    top: 0;
    bottom: 0;
    border-left: 2px solid var(--marker-hi);
  }
  .marker span {
    position: absolute;
    top: 4px;
    left: -2px;
    background: var(--marker);
    color: #fff;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 0 4px 4px 0;
  }
</style>
