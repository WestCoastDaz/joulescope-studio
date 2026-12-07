<script lang="ts">
  import { DASH, fmtCurrent, fmtPower, fmtSI, fmtVoltage } from '../lib/format';
  import { ui } from '../lib/state.svelte';

  // Shown while the multimeter runs. Current, voltage and power are averages
  // over the last half second; charge and energy count from when it started.
  const m = $derived(ui.meter);
  const readouts = $derived([
    { k: 'Current', color: '#f5a524', v: m ? fmtCurrent(m.i) : DASH },
    { k: 'Voltage', color: '#38bdf8', v: m ? fmtVoltage(m.v) : DASH },
    { k: 'Power', color: '#a78bfa', v: m ? fmtPower(m.p) : DASH },
    { k: 'Charge', color: '#94a3b8', v: m ? fmtSI(m.charge, 'C') : DASH },
    { k: 'Energy', color: '#94a3b8', v: m ? fmtSI(m.energy, 'J') : DASH },
  ]);
</script>

<div class="row">
  {#each readouts as r (r.k)}
    <div class="readout" style:border-top-color={r.color}>
      <div class="k">{r.k}</div>
      <div class="v mono">{r.v}</div>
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
