<script lang="ts">
  import { fmtTime } from '../../lib/format';
  import { MIN_MAX_MODES, setMinMax, type MinMaxMode, activePair, fit, pairRange, togglePin, panBy, toggleDigital, toggleGrid, ui, zoomBy, zoomToMarkers } from '../../lib/state.svelte';

  const span = $derived(ui.view.t1 - ui.view.t0);
  const pair = $derived(activePair());
  const label = $derived(pair?.label ?? 'A');
  // While a capture runs the buttons show what is pinned now; otherwise what
  // the next capture will start with.
  const live = $derived(!!ui.dev && ui.dev.wave && !ui.dev.armed);
  const pinLeft = $derived(live ? ui.pinLeft : ui.pins.left);
  const pinRight = $derived(live ? ui.follow : ui.pins.right);
</script>

<div class="toolbar">
  <div class="group">
    <button type="button" class="icon" aria-label="Zoom out" onclick={() => zoomBy(3)}>−</button>
    <button type="button" class="fit" onclick={fit}>Fit</button>
    <button type="button" class="icon" aria-label="Zoom in" onclick={() => zoomBy(1 / 3)}>+</button>
  </div>
  <div class="group">
    <button type="button" class="icon small" aria-label="Pan left" onclick={() => panBy(-0.4 * span)}>‹</button>
    <button type="button" class="icon small" aria-label="Pan right" onclick={() => panBy(0.4 * span)}>›</button>
  </div>
  <button type="button" class="to-sel" disabled={!pairRange(pair)} onclick={zoomToMarkers}>Zoom to {label}1–{label}2</button>
  <div class="group pins">
    <button type="button" class="pin" aria-pressed={pinLeft} title="Pin left: while capturing, keep the left edge on the oldest data. With both pinned the whole capture stays in view." onclick={() => togglePin('left')}>
      <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 2v10M12 7H5M8 4L5 7l3 3" /></svg>Pin left
    </button>
    <button type="button" class="pin" aria-pressed={pinRight} title="Pin right: while capturing, keep the right edge on the newest data. Panning lets go of both pins." onclick={() => togglePin('right')}>
      Pin right<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2v10M2 7h7M6 4l3 3-3 3" /></svg>
    </button>
  </div>
  <button type="button" class="to-sel" aria-pressed={!ui.hideDigital} onclick={toggleDigital}>{ui.hideDigital ? 'Show GPI' : 'Hide GPI'}</button>
  <button type="button" class="to-sel" aria-pressed={!ui.hideGrid} onclick={toggleGrid}>{ui.hideGrid ? 'Show grid' : 'Hide grid'}</button>
  <label class="to-sel minmax" title="How Current, Voltage and Power show the min and max of each pixel">
    Min/max
    <select value={ui.minMax} onchange={(e) => setMinMax(e.currentTarget.value as MinMaxMode)}>
      {#each MIN_MAX_MODES as m (m.value)}
        <option value={m.value} title={m.hint}>{m.label}</option>
      {/each}
    </select>
  </label>
  <span class="span mono">{fmtTime(span)} / view</span>
  <div class="spacer"></div>
  <span class="hint">Scroll to zoom · Drag to pan · Shift-drag to measure · M for marker · Shift+M for a pair</span>
</div>

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    padding: 8px 12px;
    border-top: 1px solid var(--border);
    background: var(--panel);
  }
  .group {
    display: flex;
    border-radius: 6px;
    overflow: hidden;
    border: 1px solid var(--border-2);
  }
  .group button {
    height: 28px;
    background: var(--panel-2);
    color: var(--text);
    border: 0;
    border-right: 1px solid var(--border-2);
  }
  .group button:last-child {
    border-right: 0;
  }
  .icon {
    width: 32px;
    font-size: 15px;
  }
  .icon.small {
    font-size: 13px;
  }
  .fit {
    padding: 0 12px;
    font-size: 12px;
  }
  .to-sel {
    height: 30px;
    padding: 0 12px;
    border-radius: 6px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    font-size: 12px;
  }
  .minmax {
    display: flex;
    align-items: center;
    gap: 4px;
    box-sizing: border-box;
    padding-right: 4px;
    color: var(--muted);
  }
  .minmax select {
    height: 24px;
    background: transparent;
    color: var(--text);
    border: 0;
    font-size: 12px;
  }
  .to-sel:disabled {
    color: var(--dim);
    cursor: default;
  }
  .pin {
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 0 10px;
    font-size: 12px;
  }
  .group .pin {
    color: var(--muted);
  }
  .group .pin[aria-pressed='true'] {
    background: #24364f;
    color: var(--marker-hi);
  }
  .span {
    font-size: 12px;
    margin-left: 8px;
  }
  .spacer {
    flex: 1;
  }
  .hint {
    font-size: 12px;
    color: var(--dim);
  }
  /* The hint is the first thing to go when the toolbar runs out of room. */
  @media (max-width: 1560px) {
    .hint {
      display: none;
    }
  }
</style>
