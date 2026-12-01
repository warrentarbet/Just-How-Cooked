import { copy } from "../lib/copy";
import type { Runway } from "../lib/types";

export function runwayLine(r: Runway): string {
  const c = copy.have.runway;
  if (r.high < 1) return c.out;
  const inYears = r.low >= 24 && r.low % 12 === 0 && r.high % 12 === 0;
  const low = inYears ? r.low / 12 : r.low;
  const high = inYears ? r.high / 12 : r.high;
  const unit = inYears ? c.years : high === 1 ? c.month : c.months;
  const line = low < 1 ? c.under : low === high ? c.single : c.range;
  return line.replace("{low}", String(low)).replace("{high}", String(high)).replace("{unit}", unit);
}
