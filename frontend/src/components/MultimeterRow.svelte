<script lang="ts">
  import { DASH } from '../lib/format';

  // Readouts stay blank until the multimeter is wired to device statistics.
  const readouts = [
    { k: 'Current', color: '#f5a524' },
    { k: 'Voltage', color: '#38bdf8' },
    { k: 'Power', color: '#a78bfa' },
    { k: 'Charge', color: '#94a3b8' },
    { k: 'Energy', color: '#94a3b8' },
  ];
</script>

<div class="row">
  {#each readouts as r (r.k)}
    <div class="readout" style:border-top-color={r.color}>
      <div class="k">{r.k}</div>
      <div class="v mono">{DASH}</div>
    </div>
  {/each}
</div>

<style>
  .row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    padding: 10px 14px;
    background: var(--strip);
    border-bottom: 1px solid var(--border);
  }
  .readout {
    flex: 1 1 150px;
    padding: 8px 14px;
    border-radius: var(--radius);
    background: var(--card);
    border-top: 3px solid;
  }
  .k {
    font-size: 11px;
    color: var(--muted);
    font-weight: 500;
  }
  .v {
    font-size: 22px;
    font-weight: 500;
    margin-top: 2px;
  }
</style>
