<script lang="ts">
  import { fmtSampleRate, fmtTime } from '../lib/format';
  import { clearTriggers, startCapture, stopCapture, ui } from '../lib/state.svelte';

  // Power and fuse reset are inert for now: they reflect backend state but send
  // nothing. Target-affecting actions will always need a click.
  const waveOn = $derived(ui.dev?.wave ?? false);
  const powerCut = $derived(ui.dev ? !ui.dev.power : false);
  const fuse = $derived(ui.dev?.fuse);
  const fuseTripped = $derived(fuse?.tripped ?? false);

  const deviceLine = $derived(
    ui.device ? `SN ${ui.device.serial} · ${fmtSampleRate(ui.device.sample_rate)}` : 'Not connected',
  );
  const fuseLine = $derived(fuse ? `${fuse.threshold_a.toFixed(1)} A for ${fmtTime(fuse.duration_s).replace('.00', '')}` : '');

  const trigChip = $derived.by(() => {
    const t = ui.triggers;
    if (t.length === 0) return 'None';
    if (t.length === 1) return `${t[0].source.split(' ·')[0]} · ${t[0].cond}`;
    return `${t.length} conditions`;
  });
</script>

<header>
  <button type="button" class="wave" class:on={waveOn} aria-pressed={waveOn} disabled={!ui.connected} onclick={waveOn ? stopCapture : startCapture}>
    {#if waveOn}
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><rect width="12" height="12" rx="2" fill="currentColor" /></svg>Stop
    {:else}
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 0.5L11.5 6L2 11.5Z" fill="currentColor" /></svg>Start
    {/if}
  </button>
  <button type="button" class="meter" class:on={ui.meterOpen} aria-pressed={ui.meterOpen} onclick={() => (ui.meterOpen = !ui.meterOpen)}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 18a8 8 0 1 1 16 0" /><path d="M12 18l4-6" /></svg>
    {ui.meterOpen ? 'Stop multimeter' : 'Start multimeter'}
  </button>

  <div class="divider" aria-hidden="true"></div>

  <div class="chip device">
    <span class="dot" class:off={!ui.connected} aria-hidden="true"></span>
    <div class="two-line">
      <span class="title">{ui.device?.model ?? 'No device'}{ui.device?.sim ? ' (sim)' : ''}</span>
      <span class="sub">{deviceLine}</span>
    </div>
  </div>
  <label class="chip duration">
    Duration
    <select bind:value={ui.duration} disabled={waveOn}>
      <option value={10}>10 s</option>
      <option value={60}>1 min</option>
      <!-- Needs the ring buffer from the timeline-engine milestone. -->
      <option disabled>Looping</option>
    </select>
  </label>

  <div class="chip trigger">
    <button type="button" class="open" onclick={() => (ui.tab = 'trig')}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M3 18h6V6h6v12h6" /></svg>
      <span class="muted">Trigger</span><span class="strong">{trigChip}</span>
    </button>
    {#if ui.triggers.length > 0}
      <button type="button" class="clear" aria-label="Remove all triggers" title="Remove all triggers" onclick={clearTriggers}>×</button>
    {/if}
  </div>

  <div class="spacer"></div>

  <div class="chip fuse" class:tripped={fuseTripped}>
    <span class="dot" class:bad={fuseTripped} aria-hidden="true"></span>
    <div class="two-line">
      <span class="title">Fuse {fuseTripped ? 'tripped' : 'OK'}</span>
      <span class="sub">{fuseLine}</span>
    </div>
    <button type="button" class="reset" disabled={!fuseTripped}>Reset</button>
  </div>
  <button type="button" class="power" class:cut={powerCut} aria-pressed={powerCut}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="M12 2v10M6.3 6.3a8 8 0 1 0 11.4 0" /></svg>
    {powerCut ? 'Restore power' : 'Cut power'}
  </button>
  <button type="button" class="settings" aria-label="Settings">
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1" /></svg>
  </button>
</header>

<style>
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }
  header > button,
  .chip {
    display: flex;
    align-items: center;
    height: 40px;
    border-radius: var(--radius);
  }
  .wave {
    gap: 10px;
    padding: 0 20px;
    border: 0;
    background: var(--go);
    color: #fff;
    font-weight: 600;
    font-size: 14px;
  }
  .wave.on {
    background: var(--stop);
  }
  .wave:disabled {
    opacity: 0.5;
    cursor: default;
  }
  .meter {
    gap: 8px;
    padding: 0 14px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    font-weight: 500;
  }
  .meter.on {
    background: #2a3140;
    border-color: #4b6a9b;
  }
  .divider {
    width: 1px;
    height: 26px;
    background: var(--border);
    margin: 0 4px;
  }
  .chip {
    background: var(--panel-2);
  }
  .device {
    gap: 10px;
    padding: 0 12px;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--ok);
  }
  .dot.off {
    background: var(--muted);
  }
  .dot.bad {
    background: var(--bad);
  }
  .two-line {
    display: flex;
    flex-direction: column;
    line-height: 1.2;
  }
  .title {
    font-weight: 600;
    font-size: 12px;
  }
  .sub {
    font-size: 11px;
    color: var(--muted);
  }
  .duration {
    gap: 6px;
    padding: 0 4px 0 12px;
    color: var(--muted);
    font-size: 12px;
  }
  .duration select {
    height: 30px;
    background: transparent;
    color: var(--text);
    border: 0;
    padding: 0 6px;
  }
  .trigger {
    overflow: hidden;
  }
  .trigger button {
    height: 100%;
    background: transparent;
    border: 0;
  }
  .trigger .open {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0 12px;
    color: var(--text);
    font-size: 12px;
  }
  .trigger .clear {
    width: 32px;
    border-left: 1px solid var(--border-2);
    color: var(--muted);
    font-size: 16px;
  }
  .muted {
    color: var(--muted);
  }
  .strong {
    font-weight: 600;
  }
  .spacer {
    flex: 1;
  }
  .fuse {
    gap: 8px;
    padding: 0 12px;
    border: 1px solid transparent;
  }
  .fuse.tripped {
    background: #3a2326;
    border-color: var(--stop);
  }
  .reset {
    margin-left: 6px;
    height: 26px;
    padding: 0 10px;
    border-radius: 6px;
    background: #31363c;
    color: var(--text);
    border: 0;
    font-size: 12px;
  }
  .reset:disabled {
    color: var(--dim);
    cursor: default;
  }
  .power {
    gap: 8px;
    padding: 0 14px;
    background: var(--panel-2);
    color: #fff;
    border: 1px solid var(--border-2);
    font-weight: 600;
  }
  .power.cut {
    background: var(--stop);
    border-color: var(--stop);
  }
  .settings {
    width: 40px;
    justify-content: center;
    background: transparent;
    border: 0;
    color: var(--muted);
  }
</style>
