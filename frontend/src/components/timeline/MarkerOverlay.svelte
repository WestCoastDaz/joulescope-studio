<script lang="ts">
  import { extent, ui, type MarkerPair } from '../../lib/state.svelte';

  // The overlay spans exactly the trace area (everything right of the labels), so
  // its width is also what the timeline uses to decide how many bins to request.
  let { width = $bindable(0) }: { width?: number } = $props();

  let overlay = $state<HTMLDivElement>();

  // Marker positions as a percentage of the visible window.
  const pct = (t: number) => ((t - ui.view.t0) / (ui.view.t1 - ui.view.t0)) * 100;
  const visible = (p: number) => p >= 0 && p <= 100;

  /** Where the capture's trigger fired, as a percentage; null if it had none. */
  const trigAt = $derived(ui.dev?.trigger_s == null ? null : pct(ui.dev.trigger_s));

  /** Everything needed to draw one pair. */
  const drawn = $derived(
    ui.pairs.map((pair) => {
      const a = pct(pair.a);
      const b = pair.b === null ? null : pct(pair.b);
      const lo = b === null ? a : Math.min(a, b);
      const hi = b === null ? a : Math.max(a, b);
      return {
        pair,
        a,
        b,
        active: pair.id === ui.activePair,
        // Shaded span between the two markers, clipped to the window.
        band: b !== null && hi > 0 && lo < 100 ? { left: Math.max(0, lo), width: Math.min(100, hi) - Math.max(0, lo) } : null,
      };
    }),
  );

  // ---- Dragging a marker ----
  // Only the markers take pointer input; the rest of the overlay lets it fall
  // through to the timeline for panning and zooming.
  let drag: { pair: MarkerPair; which: 'a' | 'b' } | null = null;

  function timeAt(e: PointerEvent): number {
    const r = overlay!.getBoundingClientRect();
    const t = ui.view.t0 + ((e.clientX - r.left) / r.width) * (ui.view.t1 - ui.view.t0);
    const ext = extent();
    return Math.min(ext.t1, Math.max(ext.t0, t));
  }

  function onpointerdown(e: PointerEvent, pair: MarkerPair, which: 'a' | 'b') {
    if (e.button !== 0) return;
    e.stopPropagation(); // do not start a pan underneath
    ui.activePair = pair.id;
    drag = { pair, which };
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  }
  function onpointermove(e: PointerEvent) {
    if (drag) drag.pair[drag.which] = timeAt(e);
  }
  function onpointerup() {
    drag = null;
  }
</script>

<div class="overlay" bind:this={overlay} bind:clientWidth={width}>
  {#if trigAt !== null && visible(trigAt)}
    <div class="trig" style:left="{trigAt}%"><span>T</span></div>
  {/if}
  {#each drawn as d (d.pair.id)}
    {#if d.band}
      <div class="band" class:active={d.active} style:--c={d.pair.color} style:left="{d.band.left}%" style:width="{d.band.width}%"></div>
    {/if}
    {#each [['a', d.a, 1], ['b', d.b, 2]] as const as [which, at, n] (which)}
      {#if at !== null && visible(at)}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div
          class="marker"
          class:active={d.active}
          style:--c={d.pair.color}
          style:left="{at}%"
          onpointerdown={(e) => onpointerdown(e, d.pair, which)}
          {onpointermove}
          {onpointerup}
          onpointercancel={onpointerup}
        >
          <span>{d.pair.label}{n}</span>
        </div>
      {/if}
    {/each}
  {/each}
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
  .trig {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 0;
    border-left: 1px dashed var(--trig);
  }
  .trig span {
    position: absolute;
    bottom: 4px;
    left: 0;
    background: var(--trig);
    color: #17191c;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 0 4px 4px 0;
  }
  .band {
    position: absolute;
    top: 0;
    bottom: 0;
    background: color-mix(in srgb, var(--c) 7%, transparent);
  }
  .band.active {
    background: color-mix(in srgb, var(--c) 13%, transparent);
  }
  /* A 10 px wide grab strip centred on the 2 px line. */
  .marker {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 10px;
    margin-left: -5px;
    pointer-events: auto;
    cursor: ew-resize;
    touch-action: none;
    opacity: 0.6;
  }
  .marker.active {
    opacity: 1;
  }
  .marker::before {
    content: '';
    position: absolute;
    top: 0;
    bottom: 0;
    left: 4px;
    width: 2px;
    background: color-mix(in srgb, var(--c) 65%, white);
  }
  .marker span {
    position: absolute;
    top: 4px;
    left: 4px;
    background: var(--c);
    color: #fff;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 0 4px 4px 0;
    white-space: nowrap;
  }
</style>
