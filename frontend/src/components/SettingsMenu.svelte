<script lang="ts">
  import { fmtBytes, fmtDuration, fmtSampleRate } from '../lib/format';
  import { setSettings, ui } from '../lib/state.svelte';

  // Sample rate and memory limit. Both decide how long a capture can be: a
  // capture keeps every sample in memory.
  let { onclose }: { onclose: () => void } = $props();

  const LIMITS_MB = [500, 1000, 2000, 4000, 8000, 16000, 32000, 64000];

  const d = $derived(ui.dev);
  const running = $derived(d?.wave ?? false);
  const rates = $derived(ui.device?.sample_rates ?? []);
  const limitMb = $derived(d?.settings.memory_limit_mb ?? 2000);
  const ram = $derived(d?.memory.ram ?? null);
  // Offer limits up to three quarters of the computer's memory.
  const limits = $derived(
    [...new Set([...LIMITS_MB.filter((mb) => ram === null || mb * 1e6 <= ram * 0.75), limitMb])].sort((a, b) => a - b),
  );
  const fmtLimit = (mb: number) => (mb >= 1000 ? `${mb / 1000} GB` : `${mb} MB`);

  let menu = $state<HTMLDivElement>();
  function onpointerdown(e: PointerEvent) {
    // A click anywhere else closes the menu (the gear button toggles it itself).
    const el = e.target as Node;
    if (!menu?.contains(el) && !menu?.parentElement?.contains(el)) onclose();
  }
  function onkeydown(e: KeyboardEvent) {
    if (e.key === 'Escape') onclose();
  }
</script>

<svelte:window {onpointerdown} {onkeydown} />

<div class="menu" role="dialog" aria-label="Settings" bind:this={menu}>
  <h2>Capture settings</h2>

  <label>
    <span>Sample rate</span>
    <select value={d?.device_rate} disabled={running || !d} onchange={(e) => setSettings({ sample_rate: Number(e.currentTarget.value) })}>
      {#each rates as r (r)}
        <option value={r}>{fmtSampleRate(r)}</option>
      {/each}
    </select>
  </label>
  <p class="note">
    {running ? 'Stop the capture to change the sample rate. ' : ''}Applies from the next capture. A lower rate records longer in the same memory, but
    shows less detail: events shorter than a sample are averaged in.
  </p>

  <label>
    <span>Memory limit</span>
    <select value={limitMb} onchange={(e) => setSettings({ memory_limit_mb: Number(e.currentTarget.value) })}>
      {#each limits as mb (mb)}
        <option value={mb}>{fmtLimit(mb)}</option>
      {/each}
    </select>
  </label>
  <p class="note">The most one capture, or one opened file, may take. Durations that need more are greyed out in the top bar.</p>

  {#if d}
    <dl>
      <div><dt>A capture takes</dt><dd class="mono">{fmtBytes(d.memory.bytes_per_s)} per second</dd></div>
      <div><dt>Longest capture</dt><dd class="mono">{fmtDuration(d.memory.limit / d.memory.bytes_per_s)}</dd></div>
      <div><dt>Looping keeps the last</dt><dd class="mono">{fmtDuration(d.memory.loop_s)}</dd></div>
      <div><dt>Capture on show</dt><dd class="mono">{fmtBytes(d.buffer.used)} of {fmtBytes(d.buffer.cap)} reserved</dd></div>
      {#if ram}
        <div><dt>This computer</dt><dd class="mono">{fmtBytes(ram)} of memory</dd></div>
      {/if}
    </dl>
  {/if}
</div>

<style>
  .menu {
    position: absolute;
    top: 46px;
    right: 0;
    z-index: 20;
    width: 320px;
    box-sizing: border-box;
    padding: 14px;
    border-radius: var(--radius);
    background: var(--panel);
    border: 1px solid var(--border-2);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5);
  }
  h2 {
    margin: 0 0 12px;
    font-size: 13px;
    font-weight: 600;
  }
  label {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
  }
  select {
    height: 28px;
    min-width: 110px;
    padding: 0 6px;
    border-radius: 6px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    font-size: 12px;
  }
  select:disabled {
    color: var(--dim);
  }
  .note {
    margin: 6px 0 14px;
    font-size: 11px;
    line-height: 1.45;
    color: var(--muted);
  }
  dl {
    margin: 0;
    padding-top: 10px;
    border-top: 1px solid var(--border);
  }
  dl div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 3px 0;
    font-size: 12px;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
    text-align: right;
  }
</style>
