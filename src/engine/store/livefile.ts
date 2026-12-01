import fs from "node:fs";
import path from "node:path";
import { readAligned, tmpName, writeAtomic } from "./files";
import { SnapshotError } from "./format";
import { journal, type Journal, type JournalRow } from "./journal";
import { Table } from "./table";

export type LoadReport = { snapshot: boolean; rows: number; replayed: number; skipped: string | null; seq: number };

export class LiveFile {
  readonly file: string;
  readonly log: Journal;
  private saving = false;
  private dirty = false;

  constructor(file: string, flushMs = 1000) {
    this.file = file;
    this.log = journal(`${file}j`, flushMs);
  }

  load(schema: number, restore: (table: Table) => void, replay: (row: unknown[], seq: number) => void, migrate?: (table: Table) => boolean): LoadReport {
    const report: LoadReport = { snapshot: false, rows: 0, replayed: 0, skipped: null, seq: 0 };
    let table: Table | null = null;
    try {
      table = new Table(readAligned(this.file), { verify: true });
    } catch (e) {
      const code = (e as NodeJS.ErrnoException).code;
      if (code !== "ENOENT") report.skipped = e instanceof SnapshotError ? e.code : String(code ?? (e as Error).message);
    }
    if (table) {
      let usable = table.schema === schema;
      if (!usable && table.schema < schema && migrate) usable = migrate(table);
      if (usable && table.schema === schema) restore(table);
      if (usable) {
        report.snapshot = true;
        report.rows = table.rows;
        report.seq = table.seq;
      } else {
        report.skipped = `schema ${table.schema}`;
        this.setAside();
      }
    } else if (report.skipped) this.setAside();
    for (const r of this.log.load(report.seq)) {
      try {
        replay(r.row, r.seq);
        report.replayed++;
      } catch {}
    }
    return report;
  }

  private setAside(): void {
    try {
      fs.renameSync(this.file, `${this.file}.bad`);
    } catch {}
  }

  add(row: JournalRow): number {
    this.dirty = true;
    return this.log.add(row);
  }

  touch(): void {
    this.dirty = true;
  }

  get pending(): number {
    return this.log.pending();
  }

  get changed(): boolean {
    return this.dirty;
  }

  saveSync(encode: (seq: number) => Uint8Array): boolean {
    if (this.saving) return false;
    const seq = this.log.roll();
    try {
      writeAtomic(this.file, encode(seq));
      this.log.done(seq);
      this.dirty = false;
      return true;
    } catch {
      return false;
    }
  }

  async save(encode: (seq: number) => Uint8Array): Promise<boolean> {
    if (this.saving) return false;
    this.saving = true;
    const seq = this.log.roll();
    const tmp = tmpName(this.file);
    try {
      const bytes = encode(seq);
      this.dirty = false;
      await fs.promises.mkdir(path.dirname(this.file), { recursive: true });
      const fh = await fs.promises.open(tmp, "w", 0o644);
      try {
        await fh.writeFile(bytes);
        await fh.sync();
      } finally {
        await fh.close();
      }
      await fs.promises.rename(tmp, this.file);
      this.log.done(seq);
      return true;
    } catch {
      this.dirty = true;
      await fs.promises.unlink(tmp).catch(() => {});
      return false;
    } finally {
      this.saving = false;
    }
  }

  close(): void {
    this.log.close();
  }
}
