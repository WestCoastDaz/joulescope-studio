<script lang="ts">
  import { DASH, fmtBytes } from '../lib/format';
  import { ui } from '../lib/state.svelte';

  const statusLine = $derived.by(() => {
    const d = ui.dev;
    if (!ui.connected || !d) return 'Backend disconnected';
    const target = d.fuse.tripped ? 'Target off (fuse)' : d.power ? 'Target on' : 'Target off';
    return `Waveform ${d.wave ? 'running' : 'stopped'} · Meter ${d.meter ? 'running' : 'stopped'} · ${target}`;
  });
</script>

<footer>
  <span>{statusLine}</span>
  <span>Captured {ui.dev ? (ui.dev.captured_s - ui.dev.start_s).toFixed(3) + ' s' : DASH}</span>
  <span>Buffer {ui.dev ? `${fmtBytes(ui.dev.buffer.used)} / ${fmtBytes(ui.dev.buffer.cap)}` : DASH}</span>
  <span>Range {ui.dev?.range ?? DASH}</span>
  <span>Supply {DASH}</span>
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
</style>
