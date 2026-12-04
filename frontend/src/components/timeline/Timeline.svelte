<script lang="ts">
  import type { ViewFrame } from '../../lib/protocol';
  import { client, LIVE_SPAN_S, ui } from '../../lib/state.svelte';
  import ChannelRow from './ChannelRow.svelte';
  import MarkerOverlay from './MarkerOverlay.svelte';
  import TimelineHeader from './TimelineHeader.svelte';
  import TimelineToolbar from './TimelineToolbar.svelte';

  let traceW = $state(0);
  let frame = $state.raw<ViewFrame | null>(null);

  const running = $derived(ui.dev?.wave ?? false);
  const captured = $derived(ui.dev?.captured_s ?? 0);
  // One bin per device pixel of trace width.
  const px = $derived(Math.round(traceW * (window.devicePixelRatio || 1)));

  // Stopped: one request for every channel whenever the view or the size changes.
  $effect(() => {
    if (!ui.connected || running || px <= 0 || ui.channels.length === 0) return;
    if (captured <= 0) {
      frame = null;
      return;
    }
    let stale = false;
    client
      .requestView(
        ui.view.t0,
        ui.view.t1,
        px,
        ui.channels.map((c) => c.id),
      )
      .then((f) => !stale && (frame = f))
      .catch(() => {});
    return () => {
      stale = true;
    };
  });

  // Capturing: ask for the newest window on every animation frame, one request
  // at a time. The backend decides where the window sits, so the view is taken
  // from the reply and the trace and ruler always move together.
  $effect(() => {
    if (!ui.connected || !running || px <= 0 || ui.channels.length === 0) return;
    const ids = ui.channels.map((c) => c.id);
    const width = px;
    let alive = true;
    let busy = false;
    let raf = 0;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      if (busy) return;
      busy = true;
      client
        .requestView(0, LIVE_SPAN_S, width, ids, true)
        .then((f) => {
          if (!alive) return;
          frame = f;
          ui.view = { t0: f.t0, t1: f.t1 };
        })
        .catch(() => {})
        .finally(() => (busy = false));
    };
    raf = requestAnimationFrame(tick);
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
    };
  });
</script>

<main>
  <TimelineHeader />
  <div class="scroll">
    <div class="rows">
      {#each ui.channels as channel (channel.id)}
        <ChannelRow {channel} {frame} />
      {/each}
      <MarkerOverlay bind:width={traceW} />
      {#if ui.connected && !running && captured <= 0}
        <div class="empty">No capture yet. Press Start to record.</div>
      {/if}
    </div>
  </div>
  <TimelineToolbar />
</main>

<style>
  main {
    flex: 999 1 640px;
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .scroll {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }
  .rows {
    position: relative;
    min-height: 100%;
  }
  .empty {
    position: absolute;
    top: 72px;
    left: var(--label-w);
    right: 0;
    text-align: center;
    color: var(--muted);
    pointer-events: none;
  }
</style>
