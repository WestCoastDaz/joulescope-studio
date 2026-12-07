<script lang="ts">
  import { addTrigger, clearTriggers, describeTrigger, removeTrigger, sendTrigger, ui } from '../../lib/state.svelte';

  // Each condition is edited in place. Every change is sent to the backend at
  // once and takes effect at the next Start.
  const count = $derived(ui.triggers.length);
  const armed = $derived(ui.dev?.armed ?? false);
  const summary = $derived(
    count === 0
      ? 'Off · free-running capture'
      : armed
        ? 'Armed · waiting for trigger'
        : `${count} ${count === 1 ? 'condition' : 'conditions'}`,
  );
  const gpis = $derived(ui.channels.filter((c) => c.kind === 'digital'));
  const colorOf = (key: string) => ui.channels.find((c) => c.key === key)?.color ?? '#9aa1aa';

  /** Read a number field in display units; keep the old value if it is not a number. */
  function num(e: Event, scale: number, min: number, old: number): number {
    const v = parseFloat((e.currentTarget as HTMLInputElement).value);
    return Number.isFinite(v) && v * scale >= min ? v * scale : old;
  }
  // Display values are rounded so 0.005 A shows as 5, not 5.000000000001.
  const show = (v: number, scale: number) => String(+(v / scale).toPrecision(6));
</script>

<div class="trigger">
  <div class="summary">
    <span class:armed>{summary}</span>
    {#if count > 0}
      <button type="button" class="remove-all" onclick={clearTriggers}>Remove all</button>
    {/if}
  </div>

  {#each ui.triggers as tg (tg.id)}
    {@const d = describeTrigger(tg)}
    <div class="card" style:border-left-color={colorOf(tg.kind === 'gpi_edge' ? `gpi${tg.gpi}` : 'i')}>
      <div class="head">
        <span class="source">{d.source}</span>
        <button type="button" class="remove" aria-label="Remove trigger {d.source} {d.text}" title="Remove trigger" onclick={() => removeTrigger(tg.id)}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" /></svg>
        </button>
      </div>
      <div class="cond mono">{d.text}</div>
      <div class="fields">
        {#if tg.kind === 'gpi_edge'}
          <select aria-label="Input" bind:value={tg.gpi} onchange={sendTrigger}>
            {#each gpis as ch, k (ch.id)}
              <option value={k}>{ch.name}</option>
            {/each}
          </select>
          <select aria-label="Edge" bind:value={tg.edge} onchange={sendTrigger}>
            <option value="rising">Rising</option>
            <option value="falling">Falling</option>
          </select>
        {:else}
          <select aria-label="Direction" bind:value={tg.direction} onchange={sendTrigger}>
            <option value="above">Above</option>
            <option value="below">Below</option>
          </select>
          <label class="unit">
            <input type="number" step="any" aria-label="Level in milliamps" value={show(tg.level_a, 1e-3)} onchange={(e) => ((tg.level_a = num(e, 1e-3, -Infinity, tg.level_a)), sendTrigger())} />
            mA
          </label>
          <label class="unit">
            for ≥
            <input type="number" step="any" min="0" aria-label="Minimum time in microseconds" value={show(tg.min_s, 1e-6)} onchange={(e) => ((tg.min_s = num(e, 1e-6, 0, tg.min_s)), sendTrigger())} />
            µs
          </label>
        {/if}
      </div>
    </div>
  {/each}

  {#if count === 0}
    <div class="empty">
      <div class="strong">No trigger</div>
      <div class="note">Start records immediately for the set duration.</div>
    </div>
  {/if}

  <div class="add">
    <button type="button" onclick={() => addTrigger({ kind: 'gpi_edge', gpi: 0, edge: 'rising' })}>+ GPI edge</button>
    <button type="button" onclick={() => addTrigger({ kind: 'current_level', direction: 'above', level_a: 0.005, min_s: 0.0005 })}>+ Current level</button>
  </div>

  {#if count > 0}
    <div class="options">
      <label>
        Combine
        <select bind:value={ui.combine} onchange={sendTrigger}>
          <option value="any">Any (OR)</option>
          <option value="all">All (AND)</option>
        </select>
      </label>
      <label>
        Pre-trigger
        <span class="unit">
          <input type="number" step="any" min="0" aria-label="Pre-trigger in milliseconds" value={show(ui.preS, 1e-3)} onchange={(e) => ((ui.preS = num(e, 1e-3, 0, ui.preS)), sendTrigger())} />
          ms
        </span>
      </label>
      <label>
        Mode
        <select bind:value={ui.trigMode} onchange={sendTrigger}>
          <option value="single">Single</option>
          <option value="repeat">Repeat</option>
        </select>
      </label>
      <p class="note">Start arms the trigger. The capture keeps the pre-trigger time before it and runs for the set duration. Changes apply from the next Start.</p>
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
    width: 64px;
    height: 28px;
    box-sizing: content-box;
    font-family: var(--mono);
  }
  .fields {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 10px;
  }
  .unit {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    justify-content: flex-start;
  }
  .armed {
    color: var(--trig);
    font-weight: 600;
  }
  p.note {
    margin: 0;
    line-height: 1.4;
  }
</style>
