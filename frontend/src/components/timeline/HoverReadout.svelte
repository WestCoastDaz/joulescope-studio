<script lang="ts">
  import { DASH, fmtCurrent, fmtPower, fmtVoltage } from '../../lib/format';
  import type { ChannelInfo, ViewFrame } from '../../lib/protocol';
  import { ui } from '../../lib/state.svelte';

  interface Props {
    frame: ViewFrame | null;
    channels: ChannelInfo[];
    /** Pointer position in CSS pixels within the trace area. */
    x: number;
    y: number;
    /** Size of the trace area. */
    width: number;
    height: number;
  }
  let { frame, channels, x, y, width, height }: Props = $props();

  const FORMAT: Record<string, (v: number) => string> = { i: fmtCurrent, v: fmtVoltage, p: fmtPower };

  const span = $derived(ui.view.t1 - ui.view.t0);
  const t = $derived(ui.view.t0 + (x / Math.max(1, width)) * span);
  // One decimal more than it takes to tell neighbouring pixels apart, up to the microsecond.
  const timeText = $derived(`${t.toFixed(Math.min(6, Math.max(0, Math.ceil(-Math.log10(span / Math.max(1, width))) + 1)))} s`);

  /** The frame's bin under the pointer, or -1 when there is none. */
  const bin = $derived.by(() => {
    if (!frame || frame.nBins === 0) return -1;
    const pos = ((t - frame.t0) / (frame.t1 - frame.t0)) * frame.nBins;
    const k = frame.raw ? Math.round(pos) : Math.floor(pos);
    return k >= 0 && k < frame.nBins ? k : -1;
  });

  const lines = $derived(
    channels.map((ch) => {
      const data = bin < 0 ? undefined : frame?.channels.get(ch.id);
      const lo = data?.min[bin] ?? NaN;
      const hi = data?.max[bin] ?? NaN;
      let value = DASH;
      let range = '';
      if (!Number.isNaN(lo)) {
        if (ch.kind === 'digital') {
          // A pixel that holds both levels changed state within it.
          value = lo === hi ? String(hi) : '0 ↔ 1';
        } else {
          const format = FORMAT[ch.key] ?? String;
          value = format(data?.mean?.[bin] ?? hi);
          if (lo !== hi) range = `${format(lo)} to ${format(hi)}`;
        }
      }
      return { ch, value, range };
    }),
  );

  // Beside the pointer, flipped to stay inside the trace area.
  let box = $state({ w: 0, h: 0 });
  const left = $derived(x + 14 + box.w > width ? Math.max(0, x - 14 - box.w) : x + 14);
  const top = $derived(Math.min(Math.max(0, y + 14), Math.max(0, height - box.h)));
</script>

<div class="cursor" style:left="{x}px" aria-hidden="true"></div>
<div class="tip" style:left="{left}px" style:top="{top}px" bind:offsetWidth={box.w} bind:offsetHeight={box.h} aria-hidden="true">
  <div class="time mono">{timeText}</div>
  {#each lines as line (line.ch.id)}
    <div class="line">
      <span class="swatch" style:background={line.ch.color}></span>
      <span class="name">{line.ch.name}</span>
      <span class="value mono">{line.value}</span>
    </div>
    {#if line.range}
      <div class="range mono">{line.range}</div>
    {/if}
  {/each}
</div>

<style>
  .cursor,
  .tip {
    position: absolute;
    pointer-events: none;
  }
  .cursor {
    top: 0;
    bottom: 0;
    width: 1px;
    background: rgba(231, 233, 236, 0.35);
  }
  .tip {
    z-index: 5;
    min-width: 170px;
    padding: 8px 10px;
    border-radius: var(--radius);
    border: 1px solid var(--border-2);
    background: rgba(31, 34, 38, 0.94);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.4);
    font-size: 12px;
    white-space: nowrap;
  }
  .time {
    margin-bottom: 6px;
    color: var(--muted);
  }
  .line {
    display: flex;
    align-items: center;
    gap: 8px;
    line-height: 1.6;
  }
  .swatch {
    width: 8px;
    height: 8px;
    border-radius: 2px;
    flex-shrink: 0;
  }
  .name {
    flex: 1;
    color: var(--muted);
  }
  .value {
    margin-left: 12px;
    color: var(--text);
  }
  .range {
    margin: -2px 0 2px;
    text-align: right;
    font-size: 10px;
    color: var(--dim);
  }
</style>
