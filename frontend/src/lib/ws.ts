import {
  decodeView,
  type DeviceState,
  type HelloMessage,
  type MeterMessage,
  type ServerMessage,
  type StatsResult,
  type ViewFrame,
} from './protocol';

/** A request waiting for its reply: a view frame or a JSON result. */
interface Pending {
  resolve: (reply: any) => void;
  reject: (err: Error) => void;
}

export interface ClientHandlers {
  onHello: (msg: HelloMessage) => void;
  onState: (state: DeviceState) => void;
  onConnection: (connected: boolean) => void;
  onMeter: (reading: MeterMessage) => void;
  /** An error the backend reported that no request was waiting for. */
  onError: (message: string) => void;
}

const RECONNECT_MS = 1000;

/** WebSocket client: JSON control messages, binary view frames matched by `req`. */
export class Client {
  private ws: WebSocket | null = null;
  private nextReq = 1;
  private pending = new Map<number, Pending>();

  constructor(private handlers: ClientHandlers) {}

  /** Open the socket. It reconnects by itself after a drop, and the backend
   *  sends a fresh `hello` each time, so callers only need to call this once. */
  connect(): void {
    // Same origin as the page: the Vite dev server proxies /ws to the backend.
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${scheme}://${location.host}/ws`);
    ws.binaryType = 'arraybuffer';
    this.ws = ws;

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) this.onBinary(ev.data);
      else this.onJson(JSON.parse(ev.data as string) as ServerMessage);
    };
    ws.onclose = () => {
      this.ws = null;
      this.handlers.onConnection(false);
      for (const p of this.pending.values()) p.reject(new Error('connection closed'));
      this.pending.clear();
      setTimeout(() => this.connect(), RECONNECT_MS);
    };
  }

  /** Send a control message that has no direct reply. Dropped if not connected. */
  send(msg: { type: string; [key: string]: unknown }): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(msg));
  }

  /** Ask for per-pixel envelopes of [t0, t1). Resolves with the matching binary
   *  frame, or rejects on a backend error or a dropped connection.
   *  With `live`, only the span matters: the backend places the window at the
   *  newest sample and the frame's t0/t1 say where it ended up. */
  requestView(t0: number, t1: number, px: number, channels: number[], live = false): Promise<ViewFrame> {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error('not connected'));
    const req = this.nextReq;
    // req is a u32 on the wire; wrap around and skip 0.
    this.nextReq = (this.nextReq + 1) >>> 0 || 1;
    return new Promise((resolve, reject) => {
      this.pending.set(req, { resolve, reject });
      ws.send(JSON.stringify({ type: 'view.request', req, t0, t1, px, channels, live }));
    });
  }

  /** Ask for exact measurements over [t0, t1). */
  requestStats(t0: number, t1: number): Promise<StatsResult> {
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error('not connected'));
    const req = this.nextReq;
    this.nextReq = (this.nextReq + 1) >>> 0 || 1;
    return new Promise((resolve, reject) => {
      this.pending.set(req, { resolve, reject });
      ws.send(JSON.stringify({ type: 'stats.request', req, t0, t1 }));
    });
  }

  private onBinary(buf: ArrayBuffer): void {
    const frame = decodeView(buf);
    const p = this.pending.get(frame.req);
    this.pending.delete(frame.req);
    p?.resolve(frame);
  }

  private onJson(msg: ServerMessage): void {
    switch (msg.type) {
      case 'hello':
        this.handlers.onHello(msg);
        this.handlers.onConnection(true);
        break;
      case 'state':
        this.handlers.onState(msg.state);
        break;
      case 'stats.result': {
        const p = this.pending.get(msg.req);
        this.pending.delete(msg.req);
        p?.resolve(msg);
        break;
      }
      case 'meter':
        this.handlers.onMeter(msg);
        break;
      case 'error': {
        const p = msg.req == null ? undefined : this.pending.get(msg.req);
        if (p) {
          this.pending.delete(msg.req!);
          p.reject(new Error(`${msg.code}: ${msg.message}`));
        } else {
          console.error('backend error', msg);
          this.handlers.onError(msg.message);
        }
        break;
      }
    }
  }
}
