<script lang="ts">
  import MultimeterRow from './components/MultimeterRow.svelte';
  import StatusBar from './components/StatusBar.svelte';
  import TopBar from './components/TopBar.svelte';
  import RightPanel from './components/panel/RightPanel.svelte';
  import Timeline from './components/timeline/Timeline.svelte';
  import { client, ui } from './lib/state.svelte';

  // Fixed layout: top bar, optional multimeter row, timeline beside the right
  // panel, status bar. The connection is opened once and reconnects by itself.
  client.connect();
</script>

<div class="app">
  <TopBar />
  {#if ui.dev?.meter}
    <MultimeterRow />
  {/if}
  <div class="body">
    <Timeline />
    <RightPanel />
  </div>
  <StatusBar />
</div>

<style>
  .app {
    height: 100vh;
    min-height: 760px;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .body {
    flex: 1;
    min-height: 0;
    display: flex; /* no wrapping: a wrapped line grows to its content and pushes the toolbar out of view */
  }
</style>
