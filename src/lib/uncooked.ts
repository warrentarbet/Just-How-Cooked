import { uncooked as raw } from "../../content/have.json";
import { copy } from "./copy";
import { mode } from "./store";
import type { Copy, HaveUncooked } from "./types";

const have: HaveUncooked = raw;

const HAVE: Copy["uncooked"] = {
  ...copy.uncooked,
  pitch: have.pitch,
  features: copy.uncooked.features.map((f, i) => ({ title: f.title, body: have.features[i] ?? f.body })),
  done: { title: copy.uncooked.done.title, body: have.done },
};

export function uncooked(): Copy["uncooked"] {
  return mode() === "have" ? HAVE : copy.uncooked;
}
