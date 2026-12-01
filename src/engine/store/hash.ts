const FNV_OFFSET = 0x811c9dc5;
const FNV_PRIME = 0x01000193;
const MIX_SEED = 0x9747b28c;
const MIX_PRIME = 0x5bd1e995;
const SEP = 0x1f;

export class Key {
  a = FNV_OFFSET;
  b = MIX_SEED;

  reset(): this {
    this.a = FNV_OFFSET;
    this.b = MIX_SEED;
    return this;
  }

  add(s: string): this {
    let a = this.a;
    let b = this.b;
    for (let i = 0; i < s.length; i++) {
      const c = s.charCodeAt(i);
      a = Math.imul(a ^ c, FNV_PRIME);
      b = Math.imul(b ^ c, MIX_PRIME);
      b ^= b >>> 13;
    }
    this.a = a;
    this.b = b;
    return this;
  }

  int(n: number): this {
    let a = this.a;
    let b = this.b;
    let v = n >>> 0;
    for (let i = 0; i < 4; i++) {
      const c = v & 0xff;
      a = Math.imul(a ^ c, FNV_PRIME);
      b = Math.imul(b ^ c, MIX_PRIME);
      b ^= b >>> 13;
      v >>>= 8;
    }
    this.a = a;
    this.b = b;
    return this;
  }

  sep(): this {
    this.a = Math.imul(this.a ^ SEP, FNV_PRIME);
    let b = Math.imul(this.b ^ SEP, MIX_PRIME);
    b ^= b >>> 13;
    this.b = b;
    return this;
  }

  of(s: string): this {
    return this.reset().add(s);
  }

  get h1(): number {
    return this.a >>> 0 || 1;
  }

  get h2(): number {
    const b = this.b;
    return (Math.imul(b ^ (b >>> 15), 0x2c1b3c6d) >>> 0) || 1;
  }
}

export function slotsFor(entries: number, fill = 0.6): number {
  let cap = 16;
  while (cap * fill < entries + 1) cap *= 2;
  return cap;
}
