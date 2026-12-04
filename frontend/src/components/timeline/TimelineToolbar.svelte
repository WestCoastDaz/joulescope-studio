<script lang="ts">
  import { fmtTime } from '../../lib/format';
  import { ui } from '../../lib/state.svelte';

  // Navigation buttons are laid out but not wired until the timeline engine milestone.
</script>

<div class="toolbar">
  <div class="group">
    <button type="button" class="icon" aria-label="Zoom out">−</button>
    <button type="button" class="fit">Fit</button>
    <button type="button" class="icon" aria-label="Zoom in">+</button>
  </div>
  <div class="group">
    <button type="button" class="icon small" aria-label="Pan left">‹</button>
    <button type="button" class="icon small" aria-label="Pan right">›</button>
  </div>
  <button type="button" class="to-sel">Zoom to A1–A2</button>
  <span class="span mono">{fmtTime(ui.view.t1 - ui.view.t0)} / view</span>
  <div class="spacer"></div>
  <span class="hint">Scroll to zoom · Drag to pan · Shift-drag to measure · M for marker</span>
</div>

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    padding: 8px 12px;
    border-top: 1px solid var(--border);
    background: var(--panel);
  }
  .group {
    display: flex;
    border-radius: 6px;
    overflow: hidden;
    border: 1px solid var(--border-2);
  }
  .group button {
    height: 28px;
    background: var(--panel-2);
    color: var(--text);
    border: 0;
    border-right: 1px solid var(--border-2);
  }
  .group button:last-child {
    border-right: 0;
  }
  .icon {
    width: 32px;
    font-size: 15px;
  }
  .icon.small {
    font-size: 13px;
  }
  .fit {
    padding: 0 12px;
    font-size: 12px;
  }
  .to-sel {
    height: 30px;
    padding: 0 12px;
    border-radius: 6px;
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border-2);
    font-size: 12px;
  }
  .span {
    font-size: 12px;
    margin-left: 8px;
  }
  .spacer {
    flex: 1;
  }
  .hint {
    font-size: 12px;
    color: var(--dim);
  }
</style>
