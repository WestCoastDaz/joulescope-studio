// Wire types for the backend WebSocket. The spec is docs/protocol.md.

export const PROTOCOL_VERSION = 1;

export interface DeviceInfo {
  model: string;
  serial: string;
  sample_rate: number;
  sim: boolean;
  /** Sample rates the device can be set to, highest first. */
  sample_rates: number[];
}

export interface ChannelInfo {
  id: number;
  key: string;
  name: string;
  kind: 'analog' | 'digital';
  unit: string;
  color: string;
}

export type TriggerCondition =
  | { kind: 'gpi_edge'; gpi: number; edge: 'rising' | 'falling' }
  | { kind: 'current_level'; direction: 'above' | 'below'; level_a: number; min_s: number };

export interface TriggerConfig {
  conditions: TriggerCondition[];
  combine: 'any' | 'all';
  /** How much history to keep before the trigger, in seconds. */
  pre_s: number;
  mode: 'single' | 'repeat';
}

export interface DeviceState {
  /** True from Start to Stop, including while waiting for a trigger. */
  wave: boolean;
  /** Waiting for the trigger; the capture on show is the previous one. */
  armed: boolean;
  /** Where the trigger sits in the capture; null if it was not triggered. */
  trigger_s: number | null;
  /** The trigger the next Start will use. */
  trigger: TriggerConfig;
  meter: boolean;
  /** False once a real device has been unplugged. */
  present: boolean;
  /** Whether the target is connected; null if the instrument has not said. */
  power: boolean | null;
  fuse: {
    /** False on firmware too old to have a fuse. */
    supported: boolean;
    /** Whether any fuse is armed. */
    enabled: boolean;
    /** Whether the instrument's own range or max fuse is armed. */
    builtin: boolean;
    tripped: boolean;
    /** Which fuses have tripped, such as "max fuse". */
    tripped_names: string[];
    /** Trip threshold in amperes and time constant in seconds of the armed
     *  user-configured fuse; null when only the built-in fuses are armed. */
    threshold_a: number | null;
    duration_s: number | null;
  };
  /** Current range mode: auto, off, manual or unknown. */
  range: string;
  /** Samples filled in for data lost on the way from the device. */
  dropped: number;
  /** Changes whenever a different capture goes on show. */
  capture_id: number;
  /** File name when the capture was opened from a file, else null. */
  source: string | null;
  /** Sample rate of the capture on show; an opened file may differ from the device. */
  sample_rate: number;
  /** Oldest time still held. Above zero once a looping capture has wrapped. */
  start_s: number;
  /** Time of the newest sample, counted from the start of the capture. */
  captured_s: number;
  /** Length a fixed capture will reach; null for a looping capture. */
  duration_s: number | null;
  /** Average current over the whole capture so far; null before the first sample. */
  avg_current_a: number | null;
  /** Bytes the capture on show holds, and bytes its buffer takes when full. */
  buffer: { used: number; cap: number };
  /** Sample rate the next capture will use. */
  device_rate: number;
  settings: { memory_limit_mb: number; battery_mah: number; /** View preferences kept between runs. */ ui: Record<string, boolean | number | string> };
  memory: {
    /** Most bytes one capture may take. */
    limit: number;
    /** Bytes a capture takes per second at `device_rate`. */
    bytes_per_s: number;
    /** How much a looping capture keeps at these settings, in seconds. */
    loop_s: number;
    /** RAM in the computer running the backend; null if unknown. */
    ram: number | null;
  };
}

export interface HelloMessage {
  type: 'hello';
  protocol: number;
  device: DeviceInfo;
  channels: ChannelInfo[];
  state: DeviceState;
}

export interface StateMessage {
  type: 'state';
  state: DeviceState;
}

export interface ErrorMessage {
  type: 'error';
  req: number | null;
  code: string;
  message: string;
}

/** Exact measurements over [t0, t1), the range actually used after rounding to
 *  samples and clipping to the capture. Values are null when `n` is 0. */
export interface StatsResult {
  type: 'stats.result';
  req: number;
  t0: number;
  t1: number;
  n: number;
  i_avg: number | null;
  i_rms: number | null;
  i_min: number | null;
  i_max: number | null;
  /** Coulombs. */
  charge: number | null;
  /** Joules. */
  energy: number | null;
  p_avg: number | null;
  p_max: number | null;
}

/** One multimeter update: averages over the last half second, and charge and
 *  energy since the multimeter started. */
export interface MeterMessage {
  type: 'meter';
  i: number;
  v: number;
  p: number;
  charge: number;
  energy: number;
}

export type ServerMessage = HelloMessage | StateMessage | ErrorMessage | StatsResult | MeterMessage;

export interface ChannelData {
  kind: 'analog' | 'digital';
  min: Float32Array;
  max: Float32Array;
  mean?: Float32Array; // analog only
  std?: Float32Array; // analog only: standard deviation of the samples in each bin
}

/** Envelopes for [t0, t1). Bin k spans dt = (t1 - t0) / nBins starting at t0 + k*dt;
 *  when `raw` is set it is the single sample at that instant. Empty bins are NaN. */
export interface ViewFrame {
  req: number;
  t0: number;
  t1: number;
  nBins: number;
  raw: boolean;
  channels: Map<number, ChannelData>;
}

const MAGIC = 0x3156534a; // "JSV1" read as a little-endian u32
const HEADER_BYTES = 32;
const FLAG_RAW = 1;

export function decodeView(buf: ArrayBuffer): ViewFrame {
  const dv = new DataView(buf);
  if (buf.byteLength < HEADER_BYTES || dv.getUint32(0, true) !== MAGIC) {
    throw new Error('not a view frame');
  }
  const req = dv.getUint32(4, true);
  const t0 = dv.getFloat64(8, true);
  const t1 = dv.getFloat64(16, true);
  const nBins = dv.getUint32(24, true);
  const nCh = dv.getUint16(28, true);
  const flags = dv.getUint16(30, true);

  // The header and channel table are multiples of 4 bytes, so the planes can be
  // viewed in place as Float32Array (little-endian hosts only, which is all of them).
  let offset = HEADER_BYTES + nCh * 4;
  const plane = () => {
    const p = new Float32Array(buf, offset, nBins);
    offset += nBins * 4;
    return p;
  };
  const channels = new Map<number, ChannelData>();
  for (let c = 0; c < nCh; c++) {
    const id = dv.getUint8(HEADER_BYTES + c * 4);
    const analog = dv.getUint8(HEADER_BYTES + c * 4 + 1) === 0;
    channels.set(
      id,
      analog
        ? { kind: 'analog', min: plane(), max: plane(), mean: plane(), std: plane() }
        : { kind: 'digital', min: plane(), max: plane() },
    );
  }
  return { req, t0, t1, nBins, raw: (flags & FLAG_RAW) !== 0, channels };
}
