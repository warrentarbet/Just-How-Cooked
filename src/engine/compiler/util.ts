export function wmean(values: ArrayLike<number>, weights: ArrayLike<number>, rows: Iterable<number>): number {
  let s = 0;
  let w = 0;
  for (const r of rows) {
    const v = values[r];
    const k = weights[r];
    if (!(v === v) || !(k > 0)) continue;
    s += v * k;
    w += k;
  }
  return w > 0 ? s / w : NaN;
}

export function mean(values: ArrayLike<number>, rows: Iterable<number>): number {
  let s = 0;
  let n = 0;
  for (const r of rows) {
    const v = values[r];
    if (!(v === v)) continue;
    s += v;
    n++;
  }
  return n ? s / n : NaN;
}

export function nan(n: number): Float32Array {
  return new Float32Array(n).fill(NaN);
}

export function percentileRanks(values: ArrayLike<number>): Float32Array {
  const idx: number[] = [];
  for (let i = 0; i < values.length; i++) if (values[i] === values[i]) idx.push(i);
  idx.sort((a, b) => values[a] - values[b]);
  const out = nan(values.length);
  const n = idx.length;
  let i = 0;
  while (i < n) {
    let j = i;
    while (j + 1 < n && values[idx[j + 1]] === values[idx[i]]) j++;
    const rank = n > 1 ? (i + j) / 2 / (n - 1) : 0.5;
    for (let k = i; k <= j; k++) out[idx[k]] = rank;
    i = j + 1;
  }
  return out;
}

export function push<K, V>(map: Map<K, V[]>, key: K, value: V): void {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

export function clean(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}
