<script lang="ts">
  import { DASH, fmtCurrent, fmtPower, fmtVoltage } from '../../lib/format';
  import type { ChannelInfo, ViewFrame } from '../../lib/protocol';
  import { isRunning, rowLayout, ui } from '../../lib/state.svelte';
  import { dataExtent, HeldExtent, niceRange } from '../../render/autoscale';
  import TraceCanvas from './TraceCanvas.svelte';

  let { channel, frame }: { channel: ChannelInfo; frame: ViewFrame | null } = $props();

  const layout = $derived(rowLayout(channel));
  const analog = $derived(channel.kind === 'analog');
  const format = $derived(channel.key === 'i' ? fmtCurrent : channel.key === 'v' ? fmtVoltage : fmtPower);

  // Analog rows scale to what is in view; the layout's range is the fallback
  // before any data arrives. The smallest spans keep noise from filling a row.
  const MIN_SPAN: Record<string, number> = { i: 1e-6, v: 0.01, p: 1e-6 };
  // While a live trace scrolls, the scale is held steady: it grows at once but
  // shrinks only after the data has stayed small for a while. A zoom or a
  // change of display mode starts it again from what is in view.
  const hold = new HeldExtent();
  const scale = $derived.by(() => {
    const meanOnly = ui.minMax === 'off';
    let extent = analog ? dataExtent(frame, channel.id, meanOnly) : null;
    if (!extent) return layout;
    if (isRunning() && ui.follow) {
      const span = ui.pinLeft ? 'all' : (ui.view.t1 - ui.view.t0).toPrecision(6);
      extent = hold.update(extent, performance.now(), `${meanOnly}|${span}`);
    } else {
      hold.reset();
    }
    return niceRange(extent, MIN_SPAN[channel.key] ?? 1e-6);
  });
  const rangeText = $derived(
    scale === layout ? layout.range : `${format(scale.lo)} to ${format(scale.hi)}`,
  );

  // The label shows the average over the visible window.
  const value = $derived.by(() => {
    const mean = frame?.channels.get(channel.id)?.mean;
    if (!mean) return DASH;
    let sum = 0;
    let count = 0;
    for (const m of mean) {
      if (!Number.isNaN(m)) {
        sum += m;
        count++;
      }
    }
    return count ? format(sum / count) : DASH;
  });
</script>

<div class="row" style:height="{layout.height}px">
  <div class="label">
    <span class="strip" style:background={channel.color} aria-hidden="true"></span>
    <div class="text">
      <span class="name">{channel.name}</span>
      {#if analog}
        <span class="value mono" style:color={channel.color}>{value}</span>
        <span class="range">{rangeText}</span>
      {/if}
    </div>
  </div>
  <div class="trace">
    <TraceCanvas
      {frame}
      channelId={channel.id}
      t0={ui.view.t0}
      t1={ui.view.t1}
      lo={scale.lo}
      hi={scale.hi}
      color={channel.color}
      fillAlpha={analog ? 0.18 : 0.22}
      grid={ui.hideGrid ? 'none' : analog ? 'both' : 'time'}
      {format}
      mode={analog ? ui.minMax : 'envelope'}
    />
  </div>
</div>

<style>
  .row {
    display: flex;
    border-bottom: 1px solid var(--row-border);
  }
  .label {
    width: var(--label-w);
    flex-shrink: 0;
    padding: 8px 12px 8px 10px;
    box-sizing: border-box;
    border-right: 1px solid var(--border);
    background: var(--panel);
    display: flex;
    gap: 10px;
    overflow: hidden;
  }
  .strip {
    width: 4px;
    border-radius: 2px;
    flex-shrink: 0;
  }
  .text {
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    min-width: 0;
  }
  .name {
    font-weight: 600;
    font-size: 13px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .value {
    font-size: 15px;
    font-weight: 500;
  }
  .range {
    font-size: 11px;
    color: var(--muted);
  }
  .trace {
    flex: 1;
    position: relative;
    min-width: 0;
  }
</style>
