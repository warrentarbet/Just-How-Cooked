export const MAGIC = "JHCTAPE\n";
export const FORMAT_VERSION = 2;
export const OLDEST_READABLE = 1;
export const HEADER_BYTES = 64;
export const HEADER_BYTES_V1 = 48;
export const FLAG_LIVE = 1;
export const LITTLE_ENDIAN = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;

export const TYPES = ["u8", "i8", "u16", "i16", "u32", "i32", "f32", "f64", "bytes"] as const;
export type SectionType = (typeof TYPES)[number];

export type Col = Uint8Array | Int8Array | Uint16Array | Int16Array | Uint32Array | Int32Array | Float32Array | Float64Array;

export const WIDTH: Record<SectionType, number> = { u8: 1, i8: 1, u16: 2, i16: 2, u32: 4, i32: 4, f32: 4, f64: 8, bytes: 1 };

export function typeOf(col: Col): SectionType {
  if (col instanceof Uint8Array) return "u8";
  if (col instanceof Int8Array) return "i8";
  if (col instanceof Uint16Array) return "u16";
  if (col instanceof Int16Array) return "i16";
  if (col instanceof Uint32Array) return "u32";
  if (col instanceof Int32Array) return "i32";
  if (col instanceof Float32Array) return "f32";
  return "f64";
}

export function view(type: SectionType, buffer: ArrayBufferLike, offset: number, count: number): Col {
  switch (type) {
    case "u8":
    case "bytes":
      return new Uint8Array(buffer, offset, count);
    case "i8":
      return new Int8Array(buffer, offset, count);
    case "u16":
      return new Uint16Array(buffer, offset, count);
    case "i16":
      return new Int16Array(buffer, offset, count);
    case "u32":
      return new Uint32Array(buffer, offset, count);
    case "i32":
      return new Int32Array(buffer, offset, count);
    case "f32":
      return new Float32Array(buffer, offset, count);
    case "f64":
      return new Float64Array(buffer, offset, count);
  }
}

export function make(type: SectionType, count: number): Col {
  return view(type, new ArrayBuffer(count * WIDTH[type]), 0, count);
}

export const pad8 = (n: number): number => (n + 7) & ~7;

export type Section = { name: string; type: SectionType; offset: number; bytes: number; count: number };

export type Header = {
  version: number;
  flags: number;
  seq: number;
  created: number;
  rows: number;
  sections: number;
  directoryBytes: number;
  metaBytes: number;
  crc: number;
  dataBytes: number;
  schema: number;
  headerBytes: number;
};

export class SnapshotError extends Error {
  code: "magic" | "version" | "truncated" | "checksum" | "layout" | "endian";
  constructor(code: SnapshotError["code"], message: string) {
    super(message);
    this.code = code;
  }
}

export function readHeader(buf: Uint8Array): Header {
  if (!LITTLE_ENDIAN) throw new SnapshotError("endian", "snapshots are little-endian");
  if (buf.length < HEADER_BYTES_V1) throw new SnapshotError("truncated", "shorter than a header");
  for (let i = 0; i < MAGIC.length; i++) if (buf[i] !== MAGIC.charCodeAt(i)) throw new SnapshotError("magic", "not a snapshot");
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const version = dv.getUint32(8, true);
  if (version < OLDEST_READABLE || version > FORMAT_VERSION) throw new SnapshotError("version", `format version ${version} is not readable by version ${FORMAT_VERSION}`);
  const base = {
    version,
    flags: dv.getUint32(12, true),
    seq: dv.getFloat64(16, true),
    created: dv.getFloat64(24, true),
    rows: dv.getUint32(32, true),
    sections: dv.getUint32(36, true),
    directoryBytes: dv.getUint32(40, true),
    metaBytes: dv.getUint32(44, true),
  };
  if (version === 1) return { ...base, crc: 0, dataBytes: 0, schema: 1, headerBytes: HEADER_BYTES_V1 };
  if (buf.length < HEADER_BYTES) throw new SnapshotError("truncated", "shorter than a header");
  return { ...base, crc: dv.getUint32(48, true), dataBytes: dv.getUint32(52, true), schema: dv.getUint32(56, true), headerBytes: HEADER_BYTES };
}

export function writeHeader(out: Uint8Array, h: Omit<Header, "version" | "headerBytes">): void {
  const dv = new DataView(out.buffer, out.byteOffset, out.byteLength);
  for (let i = 0; i < MAGIC.length; i++) out[i] = MAGIC.charCodeAt(i);
  dv.setUint32(8, FORMAT_VERSION, true);
  dv.setUint32(12, h.flags, true);
  dv.setFloat64(16, h.seq, true);
  dv.setFloat64(24, h.created, true);
  dv.setUint32(32, h.rows, true);
  dv.setUint32(36, h.sections, true);
  dv.setUint32(40, h.directoryBytes, true);
  dv.setUint32(44, h.metaBytes, true);
  dv.setUint32(48, h.crc, true);
  dv.setUint32(52, h.dataBytes, true);
  dv.setUint32(56, h.schema, true);
  dv.setUint32(60, 0, true);
}
