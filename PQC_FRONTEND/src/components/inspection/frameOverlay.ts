import type { CaptureFrameResponse } from '../../api/pqcApi';

/** Map the backend's frame quad (camera-frame px) onto a canvas showing the video with object-fit: contain. */
export function quadToCanvas(
  quad: ReadonlyArray<readonly [number, number]>,
  frameWh: readonly [number, number],
  canvasW: number,
  canvasH: number,
): Array<readonly [number, number]> {
  const [fw, fh] = frameWh;
  const k = Math.min(canvasW / fw, canvasH / fh);
  const ox = (canvasW - fw * k) / 2;
  const oy = (canvasH - fh * k) / 2;
  return quad.map(([x, y]) => [ox + x * k, oy + y * k] as const);
}

/** Outline colour of the detected frame: green when ready / captured, amber while adjusting, else neutral. */
export function frameColor(state: string): string {
  if (['ready', 'capturing', 'captured'].includes(state)) return '#16A36A';
  if (['adjust', 'partial', 'steady'].includes(state)) return '#F0A83A';
  return '#EEEEEE';
}

/** Draw the detected reference frame (dimmed outside, outlined) over the live video; clears when none. */
export function drawFrameOverlay(canvas: HTMLCanvasElement, st: CaptureFrameResponse | null): void {
  const dpr = window.devicePixelRatio || 1;
  const W = Math.round(canvas.clientWidth * dpr);
  const H = Math.round(canvas.clientHeight * dpr);
  if (canvas.width !== W || canvas.height !== H) {
    canvas.width = W;
    canvas.height = H;
  }
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.clearRect(0, 0, W, H);
  if (!st?.quad || !st.frame_wh) return;
  const P = quadToCanvas(st.quad as Array<[number, number]>, st.frame_wh as [number, number], W, H);
  ctx.save();
  ctx.fillStyle = 'rgba(0,0,0,0.35)';
  ctx.beginPath();
  ctx.rect(0, 0, W, H);
  ctx.moveTo(P[0][0], P[0][1]);
  P.slice(1).forEach(([x, y]) => ctx.lineTo(x, y));
  ctx.closePath();
  ctx.fill('evenodd');
  ctx.strokeStyle = frameColor(st.state);
  ctx.lineWidth = 2.5 * dpr;
  ctx.beginPath();
  ctx.moveTo(P[0][0], P[0][1]);
  P.slice(1).forEach(([x, y]) => ctx.lineTo(x, y));
  ctx.closePath();
  ctx.stroke();
  ctx.restore();
}
