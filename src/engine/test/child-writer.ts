import path from "node:path";
import { LiveFile, TableWriter, journal, writeAtomic } from "../store";

const [mode, dir, sizeArg] = process.argv.slice(2);
const size = Number(sizeArg) || 200_000;

function snapshot(generation: number): Uint8Array {
  const data = new Uint32Array(size);
  data.fill(generation);
  const w = new TableWriter("kill", { rows: size, seq: generation, meta: { generation } });
  w.col("v", data);
  return w.encode();
}

if (mode === "snapshot") {
  let generation = 1;
  process.send?.("ready");
  for (;;) {
    writeAtomic(path.join(dir, "kill.tape"), snapshot(generation), { sync: false });
    generation++;
  }
} else if (mode === "journal") {
  const j = journal(path.join(dir, "kill.tapej"), 1);
  let n = 0;
  process.send?.("ready");
  const pad = "x".repeat(900);
  const tick = (): void => {
    for (let i = 0; i < 200; i++) j.add(["row", n++, pad]);
    j.flush();
    setImmediate(tick);
  };
  tick();
} else if (mode === "live") {
  const f = new LiveFile(path.join(dir, "live.tape"), 1);
  let total = 0;
  f.load(1, (t) => {
    total = Number(t.meta.total) || 0;
  }, (row) => {
    total += Number(row[1]) || 0;
  });
  process.send?.({ total });
  let n = 0;
  const tick = (): void => {
    for (let i = 0; i < 50; i++) {
      f.add(["add", 1]);
      total += 1;
      n++;
    }
    f.log.flush();
    if (n % 500 === 0) {
      const at = total;
      f.saveSync((seq) => new TableWriter("live", { live: true, seq, meta: { total: at } }).encode());
    }
    setImmediate(tick);
  };
  tick();
}
