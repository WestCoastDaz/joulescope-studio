<script lang="ts">
  import { fmtBytes, fmtDuration, fmtSampleRate } from '../lib/format';
  import SettingsMenu from './SettingsMenu.svelte';
  import { setTab, DURATIONS, fits, saveDuration, openCapture, saveCapture, clearTriggers, describeTrigger, resetFuse, setPower, startCapture, stopCapture, toggleMeter, ui } from '../lib/state.svelte';

  // Cut/Restore power and fuse Reset change what the target sees, so each is
  // sent only from its own button's click.
  const waveOn = $derived(ui.dev?.wave ?? false);
  const meterOn = $derived(ui.dev?.meter ?? false);
  const usable = $derived(ui.connected && (ui.dev?.present ?? false));
  const powerCut = $derived(ui.dev?.power === false);
  const fuse = $derived(ui.dev?.fuse);
  const fuseTripped = $derived(fuse?.tripped ?? false);
  const powerLine = $derived(
    ui.dev?.power == null
      ? 'Target power state unknown'
      : powerCut
        ? 'Target power is cut'
        : fuseTripped
          ? 'Power path is on, but a tripped fuse has disconnected the target'
          : 'Target power is on',
  );
  const fuseTitle = $derived(
    !fuse ? 'Fuse' : !fuse.supported ? 'No fuse' : fuseTripped ? 'Fuse tripped' : fuse.enabled ? 'Fuse OK' : 'Fuse off',
  );

  const deviceLine = $derived(
    !ui.device
      ? 'Not connected'
      : ui.dev && !ui.dev.present
        ? `SN ${ui.device.serial} · unplugged`
        : `SN ${ui.device.serial} · ${fmtSampleRate(ui.dev?.device_rate ?? ui.device.sample_rate)}`,
  );
  const fuseLine = $derived.by(() => {
    if (!fuse) return '';
    if (!fuse.supported) return 'Needs newer firmware';
    if (fuseTripped && fuse.tripped_names.length) return `Tripped: ${fuse.tripped_names.join(', ')}`;
    if (!fuse.enabled) return 'No fuse armed';
    if (fuse.threshold_a === null || fuse.duration_s === null) return 'Built-in protection';
    const d = fuse.duration_s;
    return `${fuse.threshold_a.toFixed(1)} A for ${d < 1 ? `${Math.round(d * 1000)} ms` : `${d.toFixed(1)} s`}`;
  });

  // Files: not while a capture is being recorded.
  const recording = $derived(waveOn && !(ui.dev?.armed ?? false));
  const hasCapture = $derived(ui.dev ? ui.dev.captured_s > ui.dev.start_s : false);
  let picker = $state<HTMLInputElement>();
  function onpick(): void {
    const file = picker?.files?.[0];
    if (file) void openCapture(file);
    if (picker) picker.value = ''; // so the same file can be opened again
  }

  // Durations: each shows the memory it takes; ones over the limit are disabled.
  const perS = $derived(ui.dev?.memory.bytes_per_s ?? 0);
  const loopS = $derived(ui.dev?.memory.loop_s ?? 0);
  $effect(() => {
    // The sample rate or the limit changed and the chosen length no longer fits.
    if (ui.duration > 0 && !fits(ui.duration)) {
      ui.duration = [...DURATIONS].reverse().find(fits) ?? DURATIONS[0];
      saveDuration();
    }
  });

  let settingsOpen = $state(false);

  const trigChip = $derived.by(() => {
    const t = ui.triggers;
    if (t.length === 0) return 'None';
    if (t.length > 1) return `${t.length} conditions`;
    const d = describeTrigger(t[0]);
    return `${d.source.split(' ·')[0]} · ${d.text}`;
  });
</script>

<header>
  <button type="button" class="wave" class:on={waveOn} aria-pressed={waveOn} disabled={!usable} onclick={waveOn ? stopCapture : startCapture}>
    {#if waveOn}
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><rect width="12" height="12" rx="2" fill="currentColor" /></svg>Stop
    {:else}
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 0.5L11.5 6L2 11.5Z" fill="currentColor" /></svg>Start
    {/if}
  </button>
  <button type="button" class="meter" class:on={meterOn} aria-pressed={meterOn} disabled={!usable} onclick={toggleMeter}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 18a8 8 0 1 1 16 0" /><path d="M12 18l4-6" /></svg>
    {meterOn ? 'Stop multimeter' : 'Start multimeter'}
  </button>

  <div class="divider" aria-hidden="true"></div>

  <div class="chip device">
    <span class="dot" class:off={!usable} aria-hidden="true"></span>
    <div class="two-line">
      <span class="title">{ui.device?.model ?? 'No device'}{ui.device?.sim ? ' (sim)' : ''}</span>
      <span class="sub">{deviceLine}</span>
    </div>
  </div>
  <label class="chip duration">
    Duration
    <select bind:value={ui.duration} disabled={waveOn} onchange={saveDuration}>
      {#each DURATIONS as s (s)}
        <option value={s} disabled={!fits(s)}>{fmtDuration(s)}{perS ? ` · ${fmtBytes(s * perS)}` : ''}</option>
      {/each}
      <option value={0} disabled={ui.triggers.length > 0}>Looping{loopS ? ` · last ${fmtDuration(loopS)}` : ''}</option>
    </select>
  </label>

  <div class="chip trigger">
    <button type="button" class="open" onclick={() => setTab('trig')}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M3 18h6V6h6v12h6" /></svg>
      <span class="muted">Trigger</span><span class="strong">{trigChip}</span>
    </button>
    {#if ui.triggers.length > 0}
      <button type="button" class="clear" aria-label="Remove all triggers" title="Remove all triggers" onclick={clearTriggers}>×</button>
    {/if}
  </div>

  <div class="chip files">
    <button type="button" disabled={!ui.connected || waveOn || ui.busy !== ''} title="Open a JLS file" onclick={() => picker?.click()}>Open</button>
    <button type="button" disabled={!ui.connected || recording || !hasCapture} title="Save this capture as a JLS file" onclick={saveCapture}>Save</button>
    <input bind:this={picker} type="file" accept=".jls" hidden onchange={onpick} />
  </div>

  <div class="spacer"></div>

  <div class="chip fuse" class:tripped={fuseTripped}>
    <span class="dot" class:bad={fuseTripped} class:off={!fuseTripped && !fuse?.enabled} aria-hidden="true"></span>
    <div class="two-line">
      <span class="title">{fuseTitle}</span>
      <span class="sub">{fuseLine}</span>
    </div>
    <button type="button" class="reset" disabled={!usable || !fuseTripped} onclick={resetFuse}>Reset</button>
  </div>
  <!-- The dot shows the present state; the label is what a click will do. -->
  <button type="button" class="power" class:cut={powerCut} aria-pressed={powerCut} disabled={!usable} title={powerLine} onclick={() => setPower(powerCut)}>
    <span class="dot" class:bad={powerCut || fuseTripped} class:off={ui.dev?.power == null} aria-hidden="true"></span>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="M12 2v10M6.3 6.3a8 8 0 1 0 11.4 0" /></svg>
    {powerCut ? 'Restore power' : 'Cut power'}
  </button>
  <div class="settings-wrap">
    <button type="button" class="settings" title="Sample rate and memory limit" aria-expanded={settingsOpen} onclick={() => (settingsOpen = !settingsOpen)}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" /></svg>Settings
    </button>
    {#if settingsOpen}
      <SettingsMenu onclose={() => (settingsOpen = false)} />
    {/if}
  </div>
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
  .meter:disabled,
  .power:disabled {
    opacity: 0.5;
    cursor: default;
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
  .files {
    overflow: hidden;
  }
  .files button {
    height: 100%;
    padding: 0 12px;
    background: transparent;
    border: 0;
    color: var(--text);
    font-size: 12px;
    font-weight: 500;
  }
  .files button + button {
    border-left: 1px solid var(--border-2);
  }
  .files button:disabled {
    color: var(--dim);
    cursor: default;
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
  .power.cut .dot {
    background: #fff;
  }
  .settings-wrap {
    position: relative;
  }
  .settings[aria-expanded='true'] {
    border-color: var(--marker);
  }
  .settings {
    display: flex;
    align-items: center;
    height: 40px;
    border-radius: var(--radius);
    gap: 7px;
    padding: 0 12px;
    font-size: 12px;
    font-weight: 500;
    background: var(--panel-2);
    border: 1px solid var(--border-2);
    color: var(--text);
  }
</style>
