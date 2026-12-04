<script lang="ts">
  import { ui } from '../../lib/state.svelte';

  // A single fixed pair for now; adding pairs comes with the markers milestone.
  const markers = $derived([
    { id: 'A1', t: ui.markers.a },
    { id: 'A2', t: ui.markers.b },
  ]);
</script>

<div class="list">
  {#each markers as mk (mk.id)}
    <div class="marker">
      <span class="badge">{mk.id}</span>
      <span class="t mono">{mk.t.toFixed(6)} s</span>
    </div>
  {/each}
  <button type="button" class="add">+ Add marker pair</button>
</div>

<style>
  .list {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .marker {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    border-radius: var(--radius);
    background: var(--panel-2);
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
    flex: 1;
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
