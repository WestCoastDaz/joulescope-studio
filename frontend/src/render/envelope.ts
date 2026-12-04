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

export function withAlpha(hex: string, alpha: number): string {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgba(${r},${g},${b},${alpha})`;
}
