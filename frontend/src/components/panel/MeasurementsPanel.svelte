<script lang="ts">
  import { DASH, fmtTime } from '../../lib/format';
  import { ui } from '../../lib/state.svelte';

  // Rows are in place; the values come from the backend in the measurements milestone.
  const stats = [
    'Average current',
    'RMS current',
    'Min current',
    'Max current',
    'Charge',
    'Energy',
    'Average power',
    'Peak power',
  ];
</script>

<div class="card">
  <div class="head">
    <span class="badge">A1 → A2</span>
    <span class="dt mono">{fmtTime(ui.markers.b - ui.markers.a)}</span>
  </div>
  <div class="window mono">{ui.markers.a.toFixed(4)} s → {ui.markers.b.toFixed(4)} s</div>
</div>

<div class="stats">
  {#each stats as k (k)}
    <div class="stat">
      <span class="k">{k}</span>
      <span class="v mono">{DASH}</span>
    </div>
  {/each}
</div>

<div class="card life">
  <div class="k">Battery life, 220 mAh at the full-capture average</div>
  <div class="big mono">{DASH}</div>
</div>

<style>
  .card {
    padding: 12px;
    border-radius: var(--radius);
    background: var(--panel-2);
  }
  .head {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .badge {
    background: var(--marker);
    color: #fff;
    font-weight: 700;
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 4px;
  }
  .dt {
    font-weight: 600;
    font-size: 14px;
  }
  .window {
    font-size: 11px;
    color: var(--muted);
    margin-top: 6px;
  }
  .stats {
    margin-top: 12px;
    display: flex;
    flex-direction: column;
  }
  .stat {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    padding: 8px 2px;
    border-bottom: 1px solid #2a2e33;
  }
  .k {
    color: var(--muted);
    font-size: 12px;
  }
  .v {
    font-size: 13px;
    font-weight: 500;
  }
  .life {
    margin-top: 16px;
  }
  .big {
    font-size: 18px;
    font-weight: 600;
    margin-top: 4px;
  }
</style>
