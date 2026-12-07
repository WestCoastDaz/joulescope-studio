<script lang="ts">
  import { DASH, fmtCurrent, fmtLife, fmtPower, fmtSI, fmtTime, fmtTimeAt } from '../../lib/format';
  import type { StatsResult } from '../../lib/protocol';
  import { MAX_CSV_ROWS, activePair, client, csvRows, exportCsv, pairRange, ui } from '../../lib/state.svelte';

  /** Battery capacity used for the life estimate. A setting later. */
  const BATTERY_AH = 0.22;

  const pair = $derived(activePair());
  const range = $derived(pairRange(pair));

  // ---- Statistics for the active pair ----
  // The backend computes these exactly from the raw samples. Dragging a marker
  // changes the range on every pointer move, so only one request is out at a
  // time and the newest range waits its turn.
  let stats = $state.raw<StatsResult | null>(null);
  let busy = false;
  let queued: { t0: number; t1: number } | null = null;
  let lastKey = '';

  function request(t0: number, t1: number) {
    if (busy) {
      queued = { t0, t1 };
      return;
    }
    busy = true;
    client
      .requestStats(t0, t1)
      .then((s) => (stats = s))
      .catch(() => (lastKey = ''))
      .finally(() => {
        busy = false;
        const next = queued;
        queued = null;
        if (next) request(next.t0, next.t1);
      });
  }

  $effect(() => {
    const d = ui.dev;
    if (!range || !ui.connected || !d) {
      stats = null;
      lastKey = '';
      return;
    }
    // While a capture runs, a range reaching the live edge gains samples, and a
    // looping capture can drop samples from its start; both need a refresh.
    const growing = d.wave && range.t1 > d.captured_s - 0.2 ? d.captured_s : 0;
    // In repeat mode each trigger replaces the capture under the same markers.
    const key = `${range.t0}|${range.t1}|${growing}|${d.start_s}|${d.wave}|${d.armed}`;
    if (key === lastKey) return;
    lastKey = key;
    request(range.t0, range.t1);
  });

  const csvCount = $derived(csvRows());

  const show = (v: number | null | undefined, fmt: (x: number) => string) => (v == null ? DASH : fmt(v));

  const rows = $derived([
    { k: 'Average current', v: show(stats?.i_avg, fmtCurrent) },
    { k: 'RMS current', v: show(stats?.i_rms, fmtCurrent) },
    { k: 'Min current', v: show(stats?.i_min, fmtCurrent) },
    { k: 'Max current', v: show(stats?.i_max, fmtCurrent) },
    { k: 'Charge', v: show(stats?.charge, (x) => fmtSI(x, 'C')) },
    { k: 'Energy', v: show(stats?.energy, (x) => fmtSI(x, 'J')) },
    { k: 'Average power', v: show(stats?.p_avg, fmtPower) },
    { k: 'Peak power', v: show(stats?.p_max, fmtPower) },
  ]);

  // Capacity divided by the average current over the whole capture, in hours.
  const life = $derived.by(() => {
    const avg = ui.dev?.avg_current_a;
    return avg != null && avg > 0 ? fmtLife(BATTERY_AH / avg) : DASH;
  });
</script>

{#if pair && range}
  <div class="card">
    <div class="head">
      <span class="badge">{pair.label}1 → {pair.label}2</span>
      <span class="dt mono">{fmtTime(range.t1 - range.t0)}</span>
    </div>
    <div class="window mono">
      {fmtTimeAt(range.t0, range.t1 - range.t0 || 1)} s → {fmtTimeAt(range.t1, range.t1 - range.t0 || 1)} s
    </div>
    <div class="export">
      <button type="button" disabled={csvCount === 0 || csvCount > MAX_CSV_ROWS} onclick={exportCsv}>Export CSV</button>
      <span class="rows">{csvCount > MAX_CSV_ROWS ? `Too long: ${csvCount.toLocaleString()} samples` : `${csvCount.toLocaleString()} samples`}</span>
    </div>
  </div>
{:else}
  <div class="hint">
    <div class="strong">{pair ? `${pair.label}1 placed` : 'No markers'}</div>
    <div class="note">
      {pair ? 'Press M again to place the second marker.' : 'Shift-drag on the timeline to measure a range, or press M to drop markers.'}
    </div>
  </div>
{/if}

<div class="stats">
  {#each rows as st (st.k)}
    <div class="stat">
      <span class="k">{st.k}</span>
      <span class="v mono">{st.v}</span>
    </div>
  {/each}
</div>

<div class="card life">
  <div class="k">Battery life, {BATTERY_AH * 1000} mAh at the full-capture average</div>
  <div class="big mono">{life}</div>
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
  .export {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-top: 10px;
  }
  .export button {
    height: 28px;
    padding: 0 10px;
    border-radius: 6px;
    background: #31363c;
    color: var(--text);
    border: 0;
    font-size: 12px;
  }
  .export button:disabled {
    color: var(--dim);
    cursor: default;
  }
  .rows {
    font-size: 11px;
    color: var(--muted);
  }
  .hint {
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
