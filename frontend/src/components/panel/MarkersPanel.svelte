<script lang="ts">
  import { fmtTime } from '../../lib/format';
  import { addPairInView, pairRange, removePair, ui } from '../../lib/state.svelte';

  // Every marker pair. Selecting one makes it the pair the Measurements panel reports on.
</script>

<div class="list">
  {#each ui.pairs as pair (pair.id)}
    {@const range = pairRange(pair)}
    <div class="pair" class:active={pair.id === ui.activePair}>
      <button type="button" class="select" aria-pressed={pair.id === ui.activePair} onclick={() => (ui.activePair = pair.id)}>
        <span class="row">
          <span class="badge">{pair.label}1</span>
          <span class="t mono">{pair.a.toFixed(6)} s</span>
        </span>
        <span class="row">
          <span class="badge">{pair.label}2</span>
          <span class="t mono">{pair.b === null ? 'press M to place' : pair.b.toFixed(6) + ' s'}</span>
        </span>
        {#if range}
          <span class="dt mono">Δt {fmtTime(range.t1 - range.t0)}</span>
        {/if}
      </button>
      <button type="button" class="remove" aria-label="Remove markers {pair.label}1 and {pair.label}2" title="Remove pair" onclick={() => removePair(pair.id)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" /></svg>
      </button>
    </div>
  {/each}
  {#if ui.pairs.length === 0}
    <div class="empty">No markers. Shift-drag on the timeline, press M, or add a pair below.</div>
  {/if}
  <button type="button" class="add" onclick={addPairInView}>+ Add marker pair</button>
</div>

<style>
  .list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .pair {
    display: flex;
    align-items: flex-start;
    border-radius: var(--radius);
    background: var(--panel-2);
    border: 1px solid transparent;
  }
  .pair.active {
    border-color: var(--marker);
  }
  .select {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 10px 12px;
    background: transparent;
    border: 0;
    color: var(--text);
    text-align: left;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .badge {
    background: var(--marker);
    color: #fff;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 4px;
  }
  .t {
    font-size: 13px;
  }
  .dt {
    font-size: 12px;
    color: var(--muted);
  }
  .remove {
    width: 28px;
    height: 28px;
    margin: 6px 6px 0 0;
    border-radius: 6px;
    background: transparent;
    border: 0;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .empty {
    padding: 14px;
    border-radius: var(--radius);
    border: 1px dashed #3a3f46;
    font-size: 12px;
    color: var(--muted);
    text-align: center;
  }
  .add {
    height: 36px;
    border-radius: var(--radius);
    background: transparent;
    color: var(--text);
    border: 1px dashed #4a5058;
    font-size: 12px;
  }
</style>
