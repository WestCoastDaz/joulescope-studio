<script lang="ts">
  import { addTrigger, clearTriggers, removeTrigger, ui } from '../../lib/state.svelte';

  // The cards are local UI state for now; arming a trigger is a later milestone.
  const count = $derived(ui.triggers.length);
  const summary = $derived(
    count === 0 ? 'Off · free-running capture' : `${count} ${count === 1 ? 'condition' : 'conditions'}`,
  );
</script>

<div class="trigger">
  <div class="summary">
    <span>{summary}</span>
    {#if count > 0}
      <button type="button" class="remove-all" onclick={clearTriggers}>Remove all</button>
    {/if}
  </div>

  {#each ui.triggers as tg (tg.id)}
    <div class="card" style:border-left-color={tg.color}>
      <div class="head">
        <span class="source">{tg.source}</span>
        <button type="button" class="remove" aria-label="Remove trigger {tg.source}" title="Remove trigger" onclick={() => removeTrigger(tg.id)}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" /></svg>
        </button>
      </div>
      <div class="cond mono">{tg.cond}</div>
    </div>
  {/each}

  {#if count === 0}
    <div class="empty">
      <div class="strong">No trigger</div>
      <div class="note">Start records immediately for the set duration.</div>
    </div>
  {/if}

  <div class="add">
    <button type="button" onclick={() => addTrigger({ source: 'GPI1 · SENSOR', cond: 'Falling edge', color: '#f472b6' })}>+ GPI edge</button>
    <button type="button" onclick={() => addTrigger({ source: 'Current', cond: '> 5.0 mA for ≥ 500 µs', color: '#f5a524' })}>+ Current level</button>
  </div>

  {#if count > 0}
    <div class="options">
      <label>
        Combine
        <select>
          <option>Any (OR)</option>
          <option>All (AND)</option>
        </select>
      </label>
      <label>
        Pre-trigger
        <input type="text" class="mono" value="20 ms" />
      </label>
      <label>
        Mode
        <select>
          <option>Single</option>
          <option>Repeat</option>
        </select>
      </label>
    </div>
  {/if}
</div>

<style>
  .trigger {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 26px;
    font-size: 12px;
    color: var(--muted);
  }
  .remove-all {
    height: 26px;
    padding: 0 10px;
    border-radius: 6px;
    background: transparent;
    color: var(--bad);
    border: 1px solid #5a3236;
    font-size: 12px;
  }
  .card {
    padding: 12px;
    border-radius: var(--radius);
    background: var(--panel-2);
    border-left: 3px solid;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .source {
    font-weight: 600;
    flex: 1;
  }
  .remove {
    width: 28px;
    height: 28px;
    border-radius: 6px;
    background: transparent;
    border: 0;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .cond {
    font-size: 12px;
    color: #c9cdd2;
    margin-top: 4px;
  }
  .empty {
    padding: 16px;
    border-radius: var(--radius);
    border: 1px dashed #3a3f46;
    text-align: center;
  }
  .strong {
    font-weight: 600;
  }
  .note {
    font-size: 12px;
    color: var(--muted);
    margin-top: 4px;
  }
  .add {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
  }
  .add button {
    height: 32px;
    padding: 0 12px;
    border-radius: 6px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    font-size: 12px;
  }
  .options {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 6px;
    padding-top: 12px;
    border-top: 1px solid #2a2e33;
  }
  label {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    color: var(--muted);
  }
  select,
  input {
    border-radius: 6px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    padding: 0 8px;
  }
  select {
    height: 30px;
  }
  input {
    width: 90px;
    height: 28px;
    box-sizing: content-box;
    font-family: var(--mono);
  }
</style>
