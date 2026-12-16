<script lang="ts">
  import type { ViewFrame } from '../../lib/protocol';
  import { unpin, addPairAt, beginMeasure, client, cyclePair, dropMarker, moveMarker, removePair, extent, fit, panBy, setView, ui, visibleChannels, zoomAt, zoomBy, type MarkerPair } from '../../lib/state.svelte';
  import ChannelRow from './ChannelRow.svelte';
  import HoverReadout from './HoverReadout.svelte';
  import MarkerOverlay from './MarkerOverlay.svelte';
  import TimelineHeader from './TimelineHeader.svelte';
  import TimelineToolbar from './TimelineToolbar.svelte';

  const LABEL_W = 184; // matches --label-w in theme.css

  let traceW = $state(0);
  let frame = $state.raw<ViewFrame | null>(null);
  let rows = $state<HTMLDivElement>();

  const running = $derived(ui.dev?.wave ?? false);
  const captured = $derived(ui.dev?.captured_s ?? 0);
  // One bin per device pixel of trace width.
  const px = $derived(Math.round(traceW * (window.devicePixelRatio || 1)));

  // ---- Data ----
  // A single loop asks the backend for the current view, one request at a time.
  // While a request is out, the canvases keep drawing the previous frame mapped
  // onto the new view, so panning and zooming respond immediately and sharpen
  // a moment later.
  $effect(() => {
    // Hidden channels are not requested at all.
    const ids = visibleChannels().map((c) => c.id);
    if (!ui.connected || px <= 0 || ids.length === 0) return;
    const width = px;
    let alive = true;
    let busy = false;
    let lastKey = '';
    let raf = 0;

    const tick = () => {
      raf = requestAnimationFrame(tick);
      if (busy) return;
      const d = ui.dev;
      if (!d || d.captured_s <= 0) {
        if (frame) frame = null;
        lastKey = '';
        return;
      }
      const { t0, t1 } = ui.view;
      const span = t1 - t0;
      // Following a running capture: the backend puts the window at the newest
      // sample and we adopt where it landed, so trace and ruler move together.
      const live = d.wave && ui.follow && !ui.pinLeft;
      const key = `${t0}|${t1}|${d.start_s}|${d.captured_s}`;
      if (!live && key === lastKey) return; // nothing changed since the last frame
      lastKey = key;
      busy = true;
      client
        .requestView(live ? 0 : t0, live ? span : t1, width, ids, live)
        .then((f) => {
          if (!alive) return;
          frame = f;
          // Skip the view update if the user zoomed or left follow mode meanwhile.
          const sameSpan = Math.abs(ui.view.t1 - ui.view.t0 - span) <= span * 1e-9;
          if (live && ui.follow && !ui.pinLeft && sameSpan) ui.view = { t0: f.t1 - span, t1: f.t1 };
        })
        .catch(() => (lastKey = ''))
        .finally(() => (busy = false));
    };
    raf = requestAnimationFrame(tick);
    return () => {
      alive = false;
      cancelAnimationFrame(raf);
    };
  });

  // ---- Navigation ----
  /** Pointer position in CSS pixels from the left edge of the trace area. */
  function traceX(e: MouseEvent): number {
    return e.clientX - (rows?.getBoundingClientRect().left ?? 0) - LABEL_W;
  }
  const secondsPerPx = () => (ui.view.t1 - ui.view.t0) / Math.max(1, traceW);

  function onwheel(e: WheelEvent) {
    const x = traceX(e);
    if (x < 0) return; // over the labels: let the channel list scroll
    e.preventDefault();
    const unit = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      panBy(e.deltaX * unit * secondsPerPx()); // sideways scroll pans
    } else {
      const factor = Math.min(4, Math.max(0.25, Math.exp(e.deltaY * unit * 0.002)));
      zoomAt(ui.view.t0 + x * secondsPerPx(), factor);
    }
  }

  /** Time under the pointer, kept inside the capture. */
  function timeAt(e: MouseEvent): number {
    const ext = extent();
    return Math.min(ext.t1, Math.max(ext.t0, ui.view.t0 + traceX(e) * secondsPerPx()));
  }

  // A drag either pans the view or, with shift held, stretches a marker pair.
  let drag: { x: number; t0: number; t1: number } | null = null;
  let measuring: MarkerPair | null = null;
  let dragging = $state(false);
  /** Last pointer position over the traces, for the M key; null when outside. */
  let hover: number | null = null;
  /** Where the pointer is within the trace area, for the value readout. */
  let pointer = $state<{ x: number; y: number } | null>(null);
  let rowsH = $state(0);

  function onpointerdown(e: PointerEvent) {
    if (e.button !== 0 || traceX(e) < 0) return;
    if (e.shiftKey) {
      measuring = beginMeasure(timeAt(e));
    } else {
      drag = { x: e.clientX, t0: ui.view.t0, t1: ui.view.t1 };
      dragging = true;
    }
    rows?.setPointerCapture(e.pointerId);
  }
  function onpointermove(e: PointerEvent) {
    hover = traceX(e) >= 0 ? timeAt(e) : null;
    const x = traceX(e);
    pointer = x >= 0 && x <= traceW ? { x, y: e.clientY - (rows?.getBoundingClientRect().top ?? 0) } : null;
    if (measuring) {
      measuring.b = timeAt(e);
    } else if (drag) {
      const dt = (drag.x - e.clientX) * secondsPerPx();
      if (dt === 0) return;
      unpin();
      setView(drag.t0 + dt, drag.t1 + dt);
    }
  }
  function onpointerup() {
    drag = null;
    measuring = null;
    dragging = false;
  }

  function onkeydown(e: KeyboardEvent) {
    const el = e.target as HTMLElement | null;
    if (e.ctrlKey || e.metaKey || e.altKey || el?.closest('input, select, textarea')) return;
    const span = ui.view.t1 - ui.view.t0;
    const hasData = (ui.dev?.captured_s ?? 0) > 0;
    // Markers go where the pointer is, or mid-view when it is elsewhere.
    const at = hover ?? (ui.view.t0 + ui.view.t1) / 2;
    switch (e.key) {
      case 'f':
      case 'F':
        fit();
        break;
      case '+':
      case '=':
        zoomBy(1 / 3);
        break;
      case '-':
      case '_':
        zoomBy(3);
        break;
      case 'm':
        if (hasData) dropMarker(at);
        break;
      case 'M': // Shift+M (or caps lock): a whole pair at once
        if (hasData) (e.shiftKey ? addPairAt : dropMarker)(at);
        break;
      case '1':
        if (hasData) moveMarker('a', at);
        break;
      case '2':
        if (hasData) moveMarker('b', at);
        break;
      case 'Delete':
      case 'Backspace':
        if (ui.activePair === null) return;
        removePair(ui.activePair);
        break;
      case '[':
        cyclePair(-1);
        break;
      case ']':
        cyclePair(1);
        break;
      case 'ArrowLeft':
        panBy(-0.2 * span);
        break;
      case 'ArrowRight':
        panBy(0.2 * span);
        break;
      default:
        return;
    }
    e.preventDefault();
  }
</script>

<svelte:window {onkeydown} />

<main>
  <TimelineHeader />
  <div class="scroll">
    <!-- Mouse navigation; every action also has a key and a toolbar button. -->
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="rows" class:dragging bind:this={rows} {onwheel} {onpointerdown} {onpointermove} {onpointerup} onpointercancel={onpointerup} bind:clientHeight={rowsH} onpointerleave={() => ((hover = null), (pointer = null))}>
      {#each visibleChannels() as channel (channel.id)}
        <ChannelRow {channel} {frame} />
      {/each}
      <MarkerOverlay bind:width={traceW} />
      {#if pointer && frame && !dragging}
        <div class="readout">
          <HoverReadout {frame} channels={visibleChannels()} x={pointer.x} y={pointer.y} width={traceW} height={rowsH} />
        </div>
      {/if}
      {#if ui.dev?.armed}
        <div class="armed" role="status">Waiting for trigger…</div>
      {/if}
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
    cursor: grab;
    touch-action: none;
    user-select: none;
  }
  .rows.dragging {
    cursor: grabbing;
  }
  .readout {
    position: absolute;
    top: 0;
    bottom: 0;
    left: var(--label-w);
    right: 0;
    overflow: hidden; /* the readout must never make the channel list scroll */
    pointer-events: none;
  }
  .armed {
    position: absolute;
    top: 8px;
    left: calc(var(--label-w) + 50%);
    transform: translateX(calc(-50% - var(--label-w) / 2));
    padding: 4px 12px;
    border-radius: 999px;
    background: var(--trig);
    color: #17191c;
    font-size: 12px;
    font-weight: 600;
    pointer-events: none;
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
