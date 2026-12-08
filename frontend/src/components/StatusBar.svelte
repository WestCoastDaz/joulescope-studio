<script lang="ts">
  import { DASH, fmtBytes, fmtVoltage } from '../lib/format';
  import { ui } from '../lib/state.svelte';

  const statusLine = $derived.by(() => {
    const d = ui.dev;
    if (!ui.connected || !d) return 'Backend disconnected';
    if (!d.present) return 'Device unplugged';
    const target = d.fuse.tripped
      ? 'Target off (fuse)'
      : d.power === null
        ? 'Target state unknown'
        : d.power
          ? 'Target on'
          : 'Target off';
    if (d.source && !d.wave) return `Showing file ${d.source} · Meter ${d.meter ? 'running' : 'stopped'} · ${target}`;
    return `Waveform ${d.armed ? 'waiting for trigger' : d.wave ? 'running' : 'stopped'} · Meter ${d.meter ? 'running' : 'stopped'} · ${target}`;
  });
</script>

<footer>
  <span>{statusLine}</span>
  <span>Captured {ui.dev ? (ui.dev.captured_s - ui.dev.start_s).toFixed(3) + ' s' : DASH}</span>
  <span title="Memory the capture on show holds, of what its buffer takes when full. The limit is in Settings.">
    Memory {ui.dev ? `${fmtBytes(ui.dev.buffer.used)} / ${fmtBytes(ui.dev.buffer.cap)}` : DASH}
  </span>
  <span>Range {ui.dev?.range ?? DASH}</span>
  <span>Supply {ui.meter ? fmtVoltage(ui.meter.v) : DASH}</span>
  {#if ui.busy}
    <span role="status">{ui.busy}</span>
  {/if}
  {#if ui.dev && ui.dev.dropped > 0}
    <span class="warn">{ui.dev.dropped} samples lost</span>
  {/if}
  {#if ui.notice}
    <span class="warn" role="alert">{ui.notice}</span>
  {/if}
</footer>

<style>
  footer {
    display: flex;
    flex-wrap: wrap;
    gap: 18px;
    padding: 6px 14px;
    border-top: 1px solid var(--border);
    background: var(--bg);
    font-size: 11px;
    color: var(--dim);
  }
  .warn {
    color: var(--bad);
  }
</style>
