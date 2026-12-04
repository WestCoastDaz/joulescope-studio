<script lang="ts">
  import { ui, type PanelTab } from '../../lib/state.svelte';
  import MarkersPanel from './MarkersPanel.svelte';
  import MeasurementsPanel from './MeasurementsPanel.svelte';
  import TriggerPanel from './TriggerPanel.svelte';

  // One panel at a time, chosen from the icon rail on the right edge.
  // `icon` is an SVG path on a 24 x 24 grid.
  const tabs: { id: PanelTab; label: string; icon: string }[] = [
    { id: 'meas', label: 'Measurements', icon: 'M3 6h18M3 12h18M3 18h18M8 3v6M16 9v6M11 15v6' },
    { id: 'markers', label: 'Timing markers', icon: 'M6 3v18M18 3v18M6 7h6l-2 3 2 3H6' },
    { id: 'trig', label: 'Trigger', icon: 'M3 18h6V6h6v12h6' },
  ];
  const title = $derived(tabs.find((t) => t.id === ui.tab)!.label);
</script>

<aside>
  <div class="panel">
    <div class="title">{title}</div>
    <div class="content">
      {#if ui.tab === 'meas'}
        <MeasurementsPanel />
      {:else if ui.tab === 'markers'}
        <MarkersPanel />
      {:else}
        <TriggerPanel />
      {/if}
    </div>
  </div>
  <nav aria-label="Panels">
    {#each tabs as tab (tab.id)}
      <button type="button" class:active={ui.tab === tab.id} aria-label={tab.label} aria-pressed={ui.tab === tab.id} title={tab.label} onclick={() => (ui.tab = tab.id)}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d={tab.icon} /></svg>
      </button>
    {/each}
  </nav>
</aside>

<style>
  aside {
    flex: 1 1 320px;
    max-width: 360px;
    min-width: 300px;
    display: flex;
    min-height: 0;
    border-left: 1px solid var(--border);
    background: var(--panel);
  }
  .panel {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }
  .title {
    padding: 14px 16px 10px;
    font-weight: 600;
    font-size: 14px;
    border-bottom: 1px solid var(--border);
  }
  .content {
    flex: 1;
    overflow-y: auto;
    padding: 14px 16px;
  }
  nav {
    width: 52px;
    flex-shrink: 0;
    border-left: 1px solid var(--border);
    background: var(--strip);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    padding-top: 10px;
  }
  nav button {
    width: 40px;
    height: 40px;
    border-radius: var(--radius);
    border: 0;
    background: transparent;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  nav button.active {
    background: #2f3540;
    color: var(--marker-hi);
  }
</style>
