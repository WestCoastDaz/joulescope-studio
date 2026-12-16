<script lang="ts">
  import { railClick, ui, type PanelTab } from '../../lib/state.svelte';
  import MarkersPanel from './MarkersPanel.svelte';
  import MeasurementsPanel from './MeasurementsPanel.svelte';
  import TriggerPanel from './TriggerPanel.svelte';

  // A drawer on the right edge. The icon rail is always there; clicking an icon
  // pulls that panel out, and clicking the open panel's icon pushes it back in.
  // `icon` is an SVG path on a 24 x 24 grid.
  const tabs: { id: PanelTab; label: string; icon: string }[] = [
    { id: 'meas', label: 'Measurements', icon: 'M3 6h18M3 12h18M3 18h18M8 3v6M16 9v6M11 15v6' },
    { id: 'markers', label: 'Timing markers', icon: 'M6 3v18M18 3v18M6 7h6l-2 3 2 3H6' },
    { id: 'trig', label: 'Trigger', icon: 'M3 18h6V6h6v12h6' },
  ];
  const title = $derived(tabs.find((t) => t.id === ui.tab)!.label);
</script>

<aside>
  <div class="drawer" class:open={ui.panelOpen} inert={!ui.panelOpen}>
  <div class="panel">
    <div class="title">
      {title}
      <button type="button" class="close" aria-label="Close panel" title="Close panel" onclick={() => railClick(ui.tab)}>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
      </button>
    </div>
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
  </div>
  <nav aria-label="Panels">
    {#each tabs as tab (tab.id)}
      <button type="button" class:active={ui.panelOpen && ui.tab === tab.id} aria-label={tab.label} aria-expanded={ui.panelOpen && ui.tab === tab.id} title={ui.panelOpen && ui.tab === tab.id ? `Close ${tab.label}` : tab.label} onclick={() => railClick(tab.id)}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d={tab.icon} /></svg>
      </button>
    {/each}
  </nav>
</aside>

<style>
  aside {
    --panel-w: 308px;
    flex: 0 0 auto;
    display: flex;
    min-height: 0;
    border-left: 1px solid var(--border);
    background: var(--panel);
  }
  /* The drawer's width slides between nothing and the panel's width; the
     panel inside keeps its full width so its contents do not reflow. */
  .drawer {
    width: 0;
    overflow: hidden;
    visibility: hidden;
    transition: width 0.16s ease, visibility 0s 0.16s;
  }
  .drawer.open {
    width: var(--panel-w);
    visibility: visible;
    transition: width 0.16s ease;
  }
  @media (prefers-reduced-motion: reduce) {
    .drawer,
    .drawer.open {
      transition: none;
    }
  }
  .panel {
    width: var(--panel-w);
    height: 100%;
    display: flex;
    flex-direction: column;
  }
  .title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 9px 8px 7px 16px;
    font-weight: 600;
    font-size: 14px;
    border-bottom: 1px solid var(--border);
  }
  .close {
    width: 28px;
    height: 28px;
    border-radius: 6px;
    border: 0;
    background: transparent;
    color: var(--muted);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .close:hover {
    background: var(--panel-2);
    color: var(--text);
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
