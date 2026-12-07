export interface EnvelopeOptions {
  min: Float32Array;
  max: Float32Array;
  /** Time span covered by the bins, and whether each bin is a single sample. */
  frameT0: number;
  frameT1: number;
  raw: boolean;
  /** Time span mapped onto the canvas width. */
  viewT0: number;
  viewT1: number;
  /** Canvas size and vertical padding, in device pixels. */
  width: number;
  height: number;
  padY: number;
  /** Values mapped to the bottom and top of the padded area. */
  lo: number;
  hi: number;
  stroke: string;
  fill: string;
  lineWidth: number;
}

/** Draw a min/max envelope: a filled band between min and max with an outline.
 *  Runs of NaN bins (no data) are left blank. */
export function drawEnvelope(ctx: CanvasRenderingContext2D, o: EnvelopeOptions): void {
  const n = o.min.length;
  if (n === 0) return;
  const dt = (o.frameT1 - o.frameT0) / n;
  const off = o.raw ? 0 : 0.5; // decimated bins are drawn at their centre
  const sx = o.width / (o.viewT1 - o.viewT0);
  const x0 = (o.frameT0 + off * dt - o.viewT0) * sx;
  const dx = dt * sx;
  const plotH = o.height - 2 * o.padY;
  const sy = plotH / (o.hi - o.lo);
  const y = (v: number) => o.padY + plotH - (v - o.lo) * sy;

  ctx.fillStyle = o.fill;
  ctx.strokeStyle = o.stroke;
  ctx.lineWidth = o.lineWidth;
  ctx.lineJoin = 'round';

  let k = 0;
  while (k < n) {
    if (Number.isNaN(o.max[k])) {
      k++;
      continue;
    }
    const a = k;
    while (k < n && !Number.isNaN(o.max[k])) k++;
    const b = k - 1;

    ctx.beginPath();
    ctx.moveTo(x0 + a * dx, y(o.max[a]));
    for (let j = a + 1; j <= b; j++) ctx.lineTo(x0 + j * dx, y(o.max[j]));
    for (let j = b; j >= a; j--) ctx.lineTo(x0 + j * dx, y(o.min[j]));
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }
}

export interface AnalogOptions extends EnvelopeOptions {
  mean: Float32Array;
  std?: Float32Array;
  /** As in the official Joulescope UI: 'off' draws the average alone, 'lines'
   *  adds min and max as lines, 'fill1' shades min to max instead, and 'fill2'
   *  also shades one standard deviation either side of the average. */
  mode: 'off' | 'lines' | 'fill1' | 'fill2';
  minMaxStroke: string;
  stdFill: string;
  /** Width of the min and max lines, in device pixels. */
  thin: number;
}

/** Draw an analog trace: the average as a line, over the extremes drawn as
 *  `mode` says. Runs of NaN bins (no data) are left blank. */
export function drawAnalog(ctx: CanvasRenderingContext2D, o: AnalogOptions): void {
  const n = o.mean.length;
  if (n === 0) return;
  const dt = (o.frameT1 - o.frameT0) / n;
  const off = o.raw ? 0 : 0.5;
  const sx = o.width / (o.viewT1 - o.viewT0);
  const x0 = (o.frameT0 + off * dt - o.viewT0) * sx;
  const dx = dt * sx;
  const plotH = o.height - 2 * o.padY;
  const sy = plotH / (o.hi - o.lo);
  const y = (v: number) => o.padY + plotH - (v - o.lo) * sy;
  ctx.lineJoin = 'round';

  const line = (a: number, b: number, at: (j: number) => number) => {
    ctx.beginPath();
    ctx.moveTo(x0 + a * dx, y(at(a)));
    for (let j = a + 1; j <= b; j++) ctx.lineTo(x0 + j * dx, y(at(j)));
    ctx.stroke();
  };
  const band = (a: number, b: number, top: (j: number) => number, bottom: (j: number) => number) => {
    ctx.beginPath();
    ctx.moveTo(x0 + a * dx, y(top(a)));
    for (let j = a + 1; j <= b; j++) ctx.lineTo(x0 + j * dx, y(top(j)));
    for (let j = b; j >= a; j--) ctx.lineTo(x0 + j * dx, y(bottom(j)));
    ctx.closePath();
    ctx.fill();
  };
  // A raw frame has one sample per bin, so there are no extremes to show.
  const mode = o.raw ? 'off' : o.mode;
  const std = o.std;

  let k = 0;
  while (k < n) {
    if (Number.isNaN(o.mean[k])) {
      k++;
      continue;
    }
    const a = k;
    while (k < n && !Number.isNaN(o.mean[k])) k++;
    const b = k - 1;

    if (mode === 'lines') {
      ctx.strokeStyle = o.minMaxStroke;
      ctx.lineWidth = o.thin;
      line(a, b, (j) => o.min[j]);
      line(a, b, (j) => o.max[j]);
    } else if (mode !== 'off') {
      ctx.fillStyle = o.fill;
      band(a, b, (j) => o.max[j], (j) => o.min[j]);
      if (mode === 'fill2' && std) {
        // Kept inside min to max, which one deviation can overshoot in a skewed bin.
        ctx.fillStyle = o.stdFill;
        band(
          a,
          b,
          (j) => Math.min(o.mean[j] + std[j], o.max[j]),
          (j) => Math.max(o.mean[j] - std[j], o.min[j]),
        );
      }
    }
    ctx.strokeStyle = o.stroke;
    ctx.lineWidth = o.lineWidth;
    line(a, b, (j) => o.mean[j]);
  }
}

export function withAlpha(hex: string, alpha: number): string {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgba(${r},${g},${b},${alpha})`;
}
