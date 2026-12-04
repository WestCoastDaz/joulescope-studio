<script lang="ts">
  import type { ViewFrame } from '../../lib/protocol';
  import { client, ui } from '../../lib/state.svelte';
  import ChannelRow from './ChannelRow.svelte';
  import MarkerOverlay from './MarkerOverlay.svelte';
  import TimelineHeader from './TimelineHeader.svelte';
  import TimelineToolbar from './TimelineToolbar.svelte';

  let traceW = $state(0);
  let frame = $state.raw<ViewFrame | null>(null);

  // One request covers every channel, at one bin per device pixel of trace width.
  $effect(() => {
    if (!ui.connected || traceW <= 0 || ui.channels.length === 0) return;
    let stale = false;
    const px = Math.round(traceW * (window.devicePixelRatio || 1));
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
</script>

<main>
  <TimelineHeader />
  <div class="scroll">
    <div class="rows">
      {#each ui.channels as channel (channel.id)}
        <ChannelRow {channel} {frame} />
      {/each}
      <MarkerOverlay bind:width={traceW} />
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
</style>
