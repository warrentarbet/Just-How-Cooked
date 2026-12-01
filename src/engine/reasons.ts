import { BOOK_GROUNDS, PREMIUM, RUNWAY, SEAT_GROUNDS, fitDay, type Params } from "./model";
import type { Ref } from "./ref";
import type { CompanyMatch, DegreeMatch, PlaceMatch, RoleMatch, SchoolMatch } from "./resolve";
import { FILL_OWN, KIND_DETAILED, LEVELS, SPAN_NAMES, STATES, TIERS } from "./schema";
import type { Scored } from "./score";

export type Group = "position" | "cost" | "company" | "place" | "person";
export type Fact = { from: "cell" | "model" | "scored" | "input"; table?: string; column?: string; row?: number; path?: string; value: number; shown: string };
export type Made = { value: string; label: string; detail: string; source: string; facts: Fact[] };
export type Draft = { kind: string; group: Group; weight: number; make: () => Made };
export type Chosen = Made & { kind: string; group: Group; weight: number };
export type PublicReason = { value: string; label: string; detail: string; source: string };

export type ReasonContext = {
  ref: Ref;
  params: Params;
  scored: Scored;
  role: RoleMatch;
  company: CompanyMatch;
  school: SchoolMatch;
  degree: DegreeMatch;
  place: PlaceMatch;
  names: { role: string; company: string; school: string; degree: string };
  gpa: number | null;
  years: number | undefined;
  past: number;
  have?: boolean;
  rand: () => number;
};

type Lines = readonly (() => string)[];

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const MINUS = "−";
const TIMES = "×";
const OPEN = "“";
const CLOSE = "”";
const LEVEL_WORDS = ["intern", "entry-level", "mid-level", "senior", "lead", "executive"];
const DEGREE_WORDS = ["associate", "bachelor's", "master's", "doctoral"];
const YOUR_ENTRY = "Your entry";
const NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const SCALE_TOP = "5";

const pct0 = (share: number): string => `${Math.round(share * 100)}%`;
const pct1 = (v: number): string => `${v >= 99.95 ? "100" : v.toFixed(1)}%`;
const signedPct = (v: number, digits = 1): string => `${v < 0 ? MINUS : "+"}${Math.abs(v).toFixed(digits)}%`;
const dollars = (v: number): string => `$${v.toFixed(2)}`;
const thousands = (v: number): string => `$${Math.round(v / 1000)}k`;

function count(v: number): string {
  const n = Math.round(v);
  if (n < 1000 && n > -1000) return String(n);
  const digits = String(Math.abs(n));
  let out = "";
  for (let i = 0; i < digits.length; i++) {
    if (i > 0 && (digits.length - i) % 3 === 0) out += ",";
    out += digits[i];
  }
  return n < 0 ? `-${out}` : out;
}

function ordinal(n: number): string {
  const v = Math.round(n);
  const t = v % 100;
  const s = t >= 11 && t <= 13 ? "th" : v % 10 === 1 ? "st" : v % 10 === 2 ? "nd" : v % 10 === 3 ? "rd" : "th";
  return `${v}${s}`;
}

function percentile(rank: number): string {
  return ordinal(Math.max(1, Math.min(99, Math.round(rank * 100))));
}

function monthYear(date: number | string): string {
  if (typeof date === "string") {
    const y = date.slice(0, 4);
    const m = Number(date.slice(5, 7));
    return m >= 1 && m <= 12 ? `${MONTHS[m - 1]} ${y}` : date;
  }
  const y = Math.floor(date / 10000);
  const m = Math.floor(date / 100) % 100;
  return m >= 1 && m <= 12 ? `${MONTHS[m - 1]} ${y}` : String(y);
}

function quarterOf(day: number): string {
  const d = new Date(day * 86_400_000);
  return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ${d.getUTCFullYear()}`;
}

function capital(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function pick(list: Lines, rand: () => number): string {
  return list[Math.min(list.length - 1, Math.floor(rand() * list.length))]();
}

function cell(table: string, column: string, row: number, value: number, shown: string): Fact {
  return { from: "cell", table, column, row, value, shown };
}

function scoredFact(path: string, value: number, shown: string): Fact {
  return { from: "scored", path, value, shown };
}

function modelFact(path: string, value: number, shown: string): Fact {
  return { from: "model", path, value, shown };
}

function position(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, names, rand } = c;
  const occ = scored.position.occ;
  const o = ref.occ;
  const name = ref.occLower[occ];
  const role = names.role;
  const x = o.x[occ];
  const detailed = ref.occKind[occ] === KIND_DETAILED;
  const own = ref.occFill.x[occ] === FILL_OWN && detailed;

  if (x >= 0.25) {
    out.push({
      kind: "exposure",
      group: "position",
      weight: 0.55 + 0.4 * x,
      make: () => ({
        value: pct0(x),
        label: "Share of the working week rated as work a model can do",
        detail: pick(
          [
            () => `Raters went down the federal task list for ${name} and marked what a model can do or cut in half. This is the share of hours on the marked lines.`,
            () => `That is hours, not tasks: every line on the task list for ${name} is weighted by the time it takes. ${role} is paid for the hours.`,
            () => `Two sets of ratings, one from people and one from a model, cover every task ${name} report doing. This is the part of the week both lists reach.`,
          ],
          rand,
        ),
        source: `${ref.sources.ratings}; ${ref.sources.onet}`,
        facts: [cell("occ", "x", occ, x, pct0(x))],
      }),
    });
  } else {
    out.push({
      kind: "exposure",
      group: "position",
      weight: 0.9 - x,
      make: () => {
        const safe = ref.occSafeTask.get(occ);
        const lines: (() => string)[] = [
          () => `Models are rated on text, code and analysis. Most of ${role} work is none of those, and it happens somewhere a server cannot go.`,
          () => `The exposed part is the paperwork around the job. The job itself is rated as out of reach, line by line, on the federal task list for ${name}.`,
        ];
        if (safe) lines.push(() => `The largest unexposed line on the task list for ${name} reads: ${OPEN}${safe}${CLOSE} The cost test has no price for that.`);
        return { value: pct0(1 - x), label: "Share of the working week no language model is rated to do", detail: pick(lines, rand), source: `${ref.sources.ratings}; ${ref.sources.onet}`, facts: [cell("occ", "x", occ, x, pct0(1 - x))] };
      },
    });
  }

  const share = o.topShare[occ];
  if (own && share >= 0.08 && x >= 0.25) {
    out.push({
      kind: "task",
      group: "position",
      weight: 0.35 + Math.min(0.5, share * 1.6),
      make: () => {
        const top = ref.occTopTask.get(occ);
        return {
          value: pct0(share),
          label: "Share of the job in one task rated as exposed",
          detail: pick(
            [
              () => `The task, in the federal wording: ${OPEN}${top}${CLOSE} It is the largest exposed line on the list for ${name}.`,
              () => `One line of the task list for ${name} takes that much of the week: ${OPEN}${top}${CLOSE} It is marked as work a model can do.`,
            ],
            rand,
          ),
          source: `${ref.sources.onet}; ${ref.sources.timeshare}`,
          facts: [cell("occ", "topShare", occ, share, pct0(share))],
        };
      },
    });
  }

  const dig = o.dig[occ];
  if (own && dig <= 0.7) {
    const phys = 1 - dig;
    out.push({
      kind: "physical",
      group: "position",
      weight: 0.3 + 0.55 * phys,
      make: () => ({
        value: pct0(phys),
        label: "Share of the working week that is physical",
        detail: pick(
          [
            () => `Agents are priced per token and tokens do not lift. That share of ${role} work is outside the cost test.`,
            () => `Every task on the list for ${name} is flagged physical or not. That much of the week needs a body in the room.`,
            () => `The cost test only runs on work that can be sent through a screen. For ${name} that leaves the rest of the week untouched.`,
          ],
          rand,
        ),
        source: ref.sources.timeshare,
        facts: [cell("occ", "dig", occ, dig, pct0(phys))],
      }),
    });
  }

  const cons = o.cons[occ];
  if (ref.occFill.cons[occ] === FILL_OWN && detailed && cons === cons) {
    out.push({
      kind: "rank",
      group: "position",
      weight: 0.3 + 0.5 * Math.abs(cons - 0.5) * 2,
      make: () => {
        const theory = o.theory[occ];
        const usage = o.usage[occ];
        const lines: (() => string)[] = [];
        if (cons >= 0.7) {
          lines.push(() => `Seven published measures, built by different teams on different data, each ranked ${name} against every other occupation. This is where they land on average.`);
          if (theory >= 0.7 && usage >= 0.7) lines.push(() => `Five measures of what models could do and two of what people already use them for. ${capital(name)} sit near the top of both lists.`);
        } else if (cons <= 0.3) {
          lines.push(() => `Seven published measures each ranked ${name} against every other occupation. Most of the list is more exposed than this.`);
          lines.push(() => `Different teams, different data, same conclusion: ${name} sit in the lower part of every exposure ranking that exists.`);
        } else {
          lines.push(() => `Seven published measures each ranked ${name} against every other occupation. They put it in the middle, which is where the argument is.`);
        }
        if (o.dis[occ] >= 0.2 && theory === theory && usage === usage) {
          lines.push(() => (theory > usage ? `The seven measures disagree about ${name} more than about most. The ones built on theory rank it higher than the ones built on usage.` : `The seven measures disagree about ${name} more than about most. Observed usage runs ahead of what the theory predicted.`));
        }
        const shown = percentile(cons);
        return { value: shown, label: `Percentile for AI exposure among ${ref.detailed} occupations`, detail: pick(lines, rand), source: ref.sources.consensus, facts: [cell("occ", "cons", occ, cons, shown)] };
      },
    });
  }

  const observed = o.aeiObs[occ];
  if (detailed && observed >= 0.1) {
    out.push({
      kind: "observed",
      group: "position",
      weight: 0.3 + 0.6 * observed,
      make: () => ({
        value: pct0(observed),
        label: "Share of the occupation's work AI is observed doing",
        detail: pick(
          [
            () => `Measured from what people ask a model to do, matched to the task list for ${name}. This is use, not forecast.`,
            () => `That share of the tasks ${name} perform already shows up in real usage at volume. It is one of the seven measures behind the rank.`,
          ],
          rand,
        ),
        source: ref.sources.observed,
        facts: [cell("occ", "aeiObs", occ, observed, pct0(observed))],
      }),
    });
  }

  const rank = o.thetaRank[occ];
  if (rank === rank && (rank >= 0.7 || rank <= 0.25)) {
    out.push({
      kind: "shield",
      group: "position",
      weight: 0.25 + 0.4 * Math.abs(rank - 0.5) * 2,
      make: () => {
        const shown = percentile(rank);
        const lines: Lines =
          rank >= 0.7
            ? [
                () => `An index of face-to-face contact, responsibility for others and the cost of an error. ${capital(name)} score high on it, and the score is discounted for that.`,
                () => `Built from how the job is done, not what it produces: contact, accountability, consequences. It is the main thing standing between ${role} and a higher number.`,
              ]
            : [
                () => `An index of face-to-face contact, responsibility for others and the cost of an error. ${capital(name)} score low on it, so little is discounted.`,
                () => `The index measures what keeps a person in the loop: contact, accountability, consequences. ${capital(name)} have less of each than most occupations.`,
              ];
        return { value: shown, label: "Percentile for work that still needs a person present", detail: pick(lines, rand), source: ref.sources.imf, facts: [cell("occ", "thetaRank", occ, rank, shown)] };
      },
    });
  }

  premium(c, out);
  machines(c, out);

  const change = o.chg[occ];
  if (ref.occFill.chg[occ] === FILL_OWN && detailed && change === change && Math.abs(change) >= 1) {
    const hasFactor = ref.occFactor.off[occ + 1] > ref.occFactor.off[occ];
    out.push({
      kind: "outlook",
      group: "position",
      weight: 0.25 + Math.min(0.6, Math.abs(change) / 25) + (hasFactor ? 0.1 : 0),
      make: () => {
        const lines: (() => string)[] =
          change < 0
            ? [() => `The federal projection has fewer ${name} in ten years than today. The score rises by the same percentage, capped at fifteen.`, () => `That is the official ten-year forecast for ${name}. Openings in a shrinking occupation come from people leaving it.`]
            : [() => `The federal projection still has ${name} growing. The score gives that back, percent for percent, up to fifteen.`, () => `More of these jobs in 2035 than now, on the official forecast. Growth and exposure are separate columns; this is the growth column.`];
        if (hasFactor) lines.push(() => `The analysts who wrote the projection gave a reason: ${OPEN}${ref.occFactor.get(occ)}${CLOSE}`);
        return { value: signedPct(change), label: "Projected change in these jobs, 2025 to 2035", detail: pick(lines, rand), source: ref.sources.projections, facts: [cell("occ", "chg", occ, change, signedPct(change))] };
      },
    });
  }
}

export function runwayValue(low: number, high: number): string {
  const range = `${low}-${high}`;
  return range.length > 4 ? `${range}mo` : `${range} mo`;
}

function premium(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, names, rand } = c;
  const pos = scored.position;
  const occ = pos.occ;
  const o = ref.occ;
  const name = ref.occLower[occ];
  const role = names.role;
  const detailed = ref.occKind[occ] === KIND_DETAILED;
  const grade = ref.occGrade[occ];
  const ground = ref.occPremiumGround.get(occ);
  const view = ref.occPremiumView.get(occ);
  const off = pos.open - pos.score;
  const cut = 1 - pos.keep;
  const points = Math.round(off);
  const level = LEVEL_WORDS[pos.level];
  const survey = ref.sources.onet;
  const house = ref.sources.premium ?? "The site's own view";
  const pointsFact = (): Fact => scoredFact("position.premium", off, String(points));
  const pointsValue = `${MINUS}${points}`;

  if (!detailed) {
    if (points >= 2) {
      out.push({
        kind: "premium",
        group: "position",
        weight: 0.5 + cut,
        make: () => ({
          value: pointsValue,
          label: "Points off for the human premium, house view",
          detail: `${role} could be several occupations, and in some of them the client is buying a named person. The site holds that those seats keep their people, and averages the discount across the group.`,
          source: `${house}; ${survey}`,
          facts: [pointsFact()],
        }),
      });
    }
    return;
  }

  if (grade === 0 && view) {
    out.push({
      kind: "premium",
      group: "position",
      weight: 0.5,
      make: () => ({
        value: "0",
        label: "Points off for dealing with the public, house view",
        detail: pick(
          [
            () => `${view} Contact with customers protects a job only when the customer came for the person.`,
            () => `${view} The site gives a human premium where a client chose a person, and gives none here.`,
          ],
          rand,
        ),
        source: house,
        facts: [scoredFact("position.premium", off, "0")],
      }),
    });
    return;
  }

  if (grade > 0 && view && BOOK_GROUNDS.includes(ground)) {
    if (pos.own >= 1) {
      if (points >= 1) {
        out.push({
          kind: "premium",
          group: "position",
          weight: 0.6 + cut,
          make: () => ({
            value: pointsValue,
            label: "Points off because the client is buying a person, house view",
            detail: pick(
              [
                () => `${view} That is a view, not a measurement, and it protects whoever already holds the relationship.`,
                () => `${view} No benchmark prices that, so the score states it as a view and takes the points off.`,
                c.have ? () => `${view} The discount belongs to the person already chosen, and on this page that is you.` : () => `${view} The discount belongs to the person already chosen, and it does not pass to an applicant.`,
              ],
              rand,
            ),
            source: `${house}; ${survey}`,
            facts: [pointsFact()],
          }),
        });
      }
    } else {
      const share = pct0(pos.own);
      out.push({
        kind: "premium",
        group: "position",
        weight: 1,
        make: () => ({
          value: share,
          label: `Share of the premium ${level === "intern" ? "an intern" : "an entry-level"} seat carries, house view`,
          detail: pick(
            [
              () => `${view} That protects whoever holds the relationship; the seat below it holds the prospecting, the preparation and the paperwork, which is the part being automated.`,
              () => `${view} The premium stays with that person; the seat that used to lead there is preparation and paperwork, and firms are buying software for both.`,
            ],
            rand,
          ),
          source: house,
          facts: [scoredFact("position.own", pos.own, share)],
        }),
      });
    }
    return;
  }

  if (grade > 0 && view && SEAT_GROUNDS.includes(ground) && PREMIUM.licensed[pos.level] && points >= 1) {
    out.push({
      kind: "premium",
      group: "position",
      weight: 0.6 + cut,
      make: () => ({
        value: pointsValue,
        label: "Points off because the work needs a named person, house view",
        detail: pick(
          [
            () => `${view} That is a view, not a measurement, and it holds for anyone admitted to the seat.`,
            () => `${view} No benchmark prices that, so the score states it as a view and takes the points off.`,
          ],
          rand,
        ),
        source: `${house}; ${survey}`,
        facts: [pointsFact()],
      }),
    });
    return;
  }

  if (cut < 0.04 || points < 1) return;
  const licence = PREMIUM.licensed[pos.level] ? PREMIUM.licence * (o.licShare[occ] / 100) : 0;
  const care = o.seatCare[occ];
  const advisory = pos.book * pos.own;
  if (licence >= care && licence >= advisory && ref.occLicBasis[occ] === 1) {
    const share = o.licShare[occ];
    const shown = share >= 99.5 ? ">99.5%" : pct1(share);
    out.push({
      kind: "premium",
      group: "position",
      weight: 0.45 + cut,
      make: () => ({
        value: shown,
        label: "Workers in this occupation required to hold a licence",
        detail: pick(
          [
            () => `A licence puts a name on the work and a board behind the name. The site's view is that the name is part of what is paid for, and the score comes down for it.`,
            () => `A model can draft the work and cannot hold the licence. The site treats that as a real shield for ${name}, by judgment and not by measurement.`,
          ],
          rand,
        ),
        source: `${ref.sources.ors}; ${house}`,
        facts: [cell("occ", "licShare", occ, share, shown)],
      }),
    });
  } else if (care >= advisory && care > 0 && o.careImp[occ] === o.careImp[occ]) {
    const importance = o.careImp[occ];
    const shown = importance.toFixed(1);
    out.push({
      kind: "premium",
      group: "position",
      weight: 0.45 + cut,
      make: () => ({
        value: `${shown}/${SCALE_TOP}`,
        label: "Importance of caring for others in this job, federal survey",
        detail: pick(
          [
            () => `The site's view is that care from a person is the service, and identical words from software are not. The score for ${role} is cut for it, by judgment.`,
            () => `Nobody has measured what a patient or a parent would accept instead of a person. The site assumes not much, and takes points off for ${name}.`,
          ],
          rand,
        ),
        source: `${survey}; ${house}`,
        facts: [cell("occ", "careImp", occ, importance, shown)],
      }),
    });
  } else if (advisory > 0 && o.relImp[occ] === o.relImp[occ]) {
    const importance = o.relImp[occ];
    const shown = importance.toFixed(1);
    out.push({
      kind: "premium",
      group: "position",
      weight: 0.45 + cut,
      make: () => ({
        value: `${shown}/${SCALE_TOP}`,
        label: "Importance of relationships in this job, federal survey",
        detail: pick(
          [
            () => `The same survey rates giving advice as important here. The site's view is that a client who chose an adviser keeps the adviser, and the score for ${role} is cut for it.`,
            () => `The survey reads advice and relationships; it cannot read trust. The site supplies that part as a view and takes points off for ${name}.`,
          ],
          rand,
        ),
        source: `${survey}; ${house}`,
        facts: [cell("occ", "relImp", occ, importance, shown)],
      }),
    });
  }
}

function machines(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, rand } = c;
  const occ = scored.position.occ;
  const o = ref.occ;
  const share = o.mach[occ];
  const deployed = o.deploy[occ];
  const factor = ref.occMachFactor.get(occ);
  if (ref.occKind[occ] !== KIND_DETAILED || !(o.machQ[occ] >= 0.02) || !(share > 0) || !factor) return;
  const name = ref.occLower[occ];
  out.push({
    kind: "machines",
    group: "position",
    weight: 0.5 + Math.min(0.45, o.machQ[occ] * 2),
    make: () => {
      const shown = pct0(share);
      const facts = [cell("occ", "mach", occ, share, shown)];
      const lines: (() => string)[] =
        deployed >= 0.995
          ? [
              () => `Not a language model: scanners, kiosks and guided vehicles, rated task by task against machines already in use. The federal projection for ${name} gives the reason: ${OPEN}${factor}${CLOSE}`,
              () => `That is the physical part of the week, rated against machines that exist. The analysts behind the federal projection wrote: ${OPEN}${factor}${CLOSE}`,
            ]
          : [
              () => {
                facts.push(cell("occ", "deploy", occ, deployed, pct0(deployed)));
                return `Rated task by task against machines already in use, not language models. The federal projection names them in industries holding ${pct0(deployed)} of these jobs: ${OPEN}${factor}${CLOSE}`;
              },
            ];
      return { value: shown, label: "Share of the working week a machine is rated to do", detail: pick(lines, rand), source: `${ref.sources.timeshare}; ${ref.sources.projections}`, facts };
    },
  });
}

function cost(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, names, rand, place } = c;
  const local = scored.local;
  const name = ref.occLower[local.occ];
  const span = SPAN_NAMES[local.span];
  const level = LEVEL_WORDS[local.level];
  const where = scored.place.wageBasis === "none" ? "nationally" : `in ${place.display}`;
  const ratio = local.wage / local.agentCost;

  if (ratio >= 1.5) {
    out.push({
      kind: "ratio",
      group: "cost",
      weight: 0.6 + Math.min(0.3, Math.log10(ratio) / 10),
      make: () => {
        const shown = `${ratio >= 100 ? count(ratio) : ratio >= 10 ? Math.round(ratio) : ratio.toFixed(1)}${TIMES}`;
        const wage = dollars(local.wage);
        const agent = dollars(local.agentCost);
        return {
          value: shown,
          label: "Your hourly cost against an agent doing the same hour",
          detail: pick(
            [
              () => `An agent does an hour of this work for ${agent} in tokens, failed attempts included. The ${level} wage for ${name} ${where} is ${wage}.`,
              () => `${wage} an hour for the person ${where}, ${agent} for the tokens. The price was never the obstacle; reliability is.`,
              () => `List price on the ${TIERS[local.tier]} model tier, retries included: ${agent} per hour of ${names.role} work. The wage ${where} is ${wage}.`,
            ],
            rand,
          ),
          source: `${ref.sources.prices}; ${ref.sources.tokens}; ${ref.sources.oflc}`,
          facts: [scoredFact("local.ratio", ratio, shown), scoredFact("local.wage", local.wage, wage), scoredFact("local.agentCost", local.agentCost, agent)],
        };
      },
    });
  }

  const odds = local.reliability;
  out.push({
    kind: "odds",
    group: "cost",
    weight: 0.5 + 0.35 * Math.abs(odds - 0.5) * 2,
    make: () => ({
      value: pct0(odds),
      label: `Odds an agent finishes ${span} of this work on its own`,
      detail: pick(
        [
          () => `Averaged over the next two years on the measured trend. ${capital(span)} is the unit the model assigns to ${level} ${name}: how long the work runs before anyone checks it.`,
          () => `The horizon is the longest task an agent finishes half the time. This is that curve read at ${span}, the stretch ${names.role} is trusted with, over the next two years.`,
          () => `Seniority is measured here as time unsupervised. For ${level} ${name} that is ${span}, and this is how often an agent gets through it.`,
        ],
        rand,
      ),
      source: ref.sources.metr,
      facts: [scoredFact("local.reliability", odds, pct0(odds))],
    }),
  });

  const h = ref.model.horizon;
  const hours = local.spanHours;
  const left = scored.runway;
  if (c.have && left && left.high > 0 && h.doublingLow !== undefined && h.doublingHigh !== undefined) {
    const fast = h.doublingLow;
    const slow = h.doublingHigh;
    const doublings = Math.log2(scored.position.spanHours / RUNWAY.markHours);
    out.push({
      kind: "clock",
      group: "cost",
      weight: 1.6,
      make: () => {
        const n = doublings.toFixed(1);
        const lo = String(Math.round(fast));
        const hi = String(Math.round(slow));
        return {
          value: runwayValue(left.low, left.high),
          label: `Until an agent holds ${span} of this work as it holds a day now`,
          detail: pick(
            [
              () => `Nearly every job in the top tiers today is made of work that runs a day or less without review. ${capital(span)} is ${n} doublings of the agent horizon from there, at one doubling every ${lo} to ${hi} days.`,
              () => `The agent horizon doubles every ${lo} to ${hi} days on the published interval, and ${span} is ${n} doublings past a working day. A working day is what the most cooked jobs are made of.`,
            ],
            rand,
          ),
          source: ref.sources.metr,
          facts: [scoredFact("runway.low", left.low, String(left.low)), scoredFact("runway.high", left.high, String(left.high)), scoredFact("runway.doublings", doublings, n), modelFact("horizon.doublingLow", fast, lo), modelFact("horizon.doublingHigh", slow, hi)],
        };
      },
    });
  } else if (hours > h.hours) {
    const day = fitDay(hours, ref.model);
    const past = day <= c.params.asOfDay;
    out.push({
      kind: "clock",
      group: "cost",
      weight: 0.45 + (past ? 0.2 : Math.max(0, 0.3 - (day - c.params.asOfDay) / 3650)),
      make: () => {
        const shown = quarterOf(day);
        const measured = monthYear(h.measured);
        const horizon = h.hours.toFixed(1);
        const doubling = `${Math.round(h.doublingDays)}`;
        const lines: Lines = past
          ? [
              () => `The longest task an agent finishes half the time was ${horizon} hours when last measured, in ${measured}, doubling every ${doubling} days. On that line the crossing has already happened.`,
              () => `On the published trend the line passed ${span} already. The last measurement was ${horizon} hours in ${measured}, doubling every ${doubling} days; nobody has measured since.`,
            ]
          : [
              () => `The longest task an agent finishes half the time was ${horizon} hours when last measured, in ${measured}, and has doubled every ${doubling} days. This is when that line reaches ${span}.`,
              () => `Measured horizon ${horizon} hours, doubling time ${doubling} days. ${capital(span)} of ${names.role} work is the distance; this is the arrival time.`,
            ];
        return {
          value: shown,
          label: past ? `When ${span} of this work fit the agent horizon, on trend` : `When ${span} of this work fits the agent horizon, on trend`,
          detail: pick(lines, rand),
          source: ref.sources.metr,
          facts: [scoredFact("local.fitDay", day, shown), modelFact("horizon.hours", h.hours, horizon), modelFact("horizon.doublingDays", h.doublingDays, doubling)],
        };
      },
    });
  } else {
    out.push({
      kind: "clock",
      group: "cost",
      weight: 0.45,
      make: () => {
        const measured = monthYear(h.measured);
        const shown = `${h.hours.toFixed(1)} h`;
        const doubling = `${Math.round(h.doublingDays)}`;
        return {
          value: shown,
          label: "Longest task an agent finished half the time, last measured",
          detail: pick(
            [
              () => `Measured in ${measured} and doubling every ${doubling} days since. The unit of ${names.role} work is ${span}, which is already inside it.`,
              () => `That was the horizon in ${measured}, doubling every ${doubling} days. ${capital(span)} of work for ${name} is shorter than that, so the clock for this job is not in the future.`,
            ],
            rand,
          ),
          source: ref.sources.metr,
          facts: [modelFact("horizon.hours", h.hours, shown), modelFact("horizon.doublingDays", h.doublingDays, doubling)],
        };
      },
    });
  }

  const then = ref.model.priceThen;
  const last = ref.model.tiers.length - 1;
  const cheap = ref.model.tiers[last];
  if (then && then.blended > cheap.blended * 2) {
    out.push({
      kind: "price",
      group: "cost",
      weight: 0.55,
      make: () => {
        const drop = then.blended / cheap.blended;
        const shown = `${drop >= 10 ? Math.round(drop) : drop.toFixed(1)}${TIMES}`;
        const before = dollars(then.blended);
        const now = dollars(cheap.blended);
        return {
          value: shown,
          label: "Price drop in one year for the same capability",
          detail: pick(
            [
              () => `The most capable model of a year ago listed at ${before} per million tokens. A model at least as capable lists at ${now} today.`,
              () => `A year ago the frontier cost ${before} per million tokens. That level of capability now costs ${now}, and your wage did not move the same way.`,
            ],
            rand,
          ),
          source: `${ref.sources.prices}; ${ref.sources.benchmarks}`,
          facts: [modelFact("priceDrop", drop, shown), modelFact("priceThen.blended", then.blended, before), modelFact(`tiers.${last}.blended`, cheap.blended, now)],
        };
      },
    });
  }
}

function company(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, names, rand, company: match } = c;
  const row = match.row;
  if (row < 0) return;
  const m = scored.company;
  const col = ref.c;
  const national = ref.model.nationalAiUse;
  const who = (): string => match.display || names.company || ref.companyName.get(row);
  const name = ref.occLower[scored.position.occ];

  if (m.industry >= 0 && m.aiUse === m.aiUse) {
    out.push({
      kind: "adoption",
      group: "company",
      weight: 0.45 + Math.min(0.4, Math.abs(m.adoption) / 6),
      make: () => {
        const sector = m.byNaics ? ref.industryBtos.get(m.industry) || ref.industryTitle.get(m.industry) : ref.industryTitle.get(m.industry);
        const rise = ref.industry.aiChange[m.industry];
        const facts = [cell("industry", "aiUse", m.industry, m.aiUse, pct1(m.aiUse)), modelFact("nationalAiUse", national, pct1(national))];
        const lines: (() => string)[] =
          m.aiUse >= national
            ? [() => `${who()} sits in ${sector}, where that share of firms used AI in the last two weeks. The national figure is ${pct1(national)}.`, () => `Against ${pct1(national)} nationally. ${who()} is in ${sector}, the part of the economy that is ahead of the curve you are being scored on.`]
            : [() => `${who()} sits in ${sector}, where that share of firms used AI in the last two weeks. The national figure is ${pct1(national)}, so the score comes down a little.`, () => `Against ${pct1(national)} nationally. ${sector} is behind the national pace, which buys time and nothing else.`];
        if (rise === rise && rise >= 1) {
          lines.push(() => {
            facts.push(cell("industry", "aiChange", m.industry, rise, rise.toFixed(1)));
            return `Up ${rise.toFixed(1)} points in about a year for ${sector}, the sector ${who()} is in. The national figure is ${pct1(national)}.`;
          });
        }
        return { value: pct1(m.aiUse), label: "Firms in its sector using AI now", detail: pick(lines, rand), source: ref.sources.btos, facts };
      },
    });
  }

  if (!match.named) return;

  const workers = col.warnWorkers12[row];
  if (workers > 0) {
    out.push({
      kind: "notices",
      group: "company",
      weight: 0.6 + Math.min(0.35, Math.log10(workers + 1) / 12),
      make: () => {
        const prior = col.warnWorkersPrior[row];
        const notices = col.warnNotices12[row];
        const last = monthYear(col.warnLastDate[row]);
        const state = col.warnLastState[row] < STATES.length ? ref.stateName[col.warnLastState[row]] : "";
        const facts = [cell("company", "warnWorkers12", row, workers, count(workers)), cell("company", "warnWorkersPrior", row, prior, count(prior))];
        return {
          value: count(workers),
          label: `Workers on ${who()} layoff notices, last 12 months`,
          detail: pick(
            [
              () => {
                facts.push(cell("company", "warnNotices12", row, notices, count(notices)));
                return `${count(notices)} ${notices === 1 ? "notice" : "notices"} under the WARN Act, the latest dated ${last}${state ? ` in ${state}` : ""}. The twelve months before had ${count(prior)} workers on them.`;
              },
              () => `These are the layoffs large enough to require sixty days of legal notice. The latest was dated ${last}; the year before, the total was ${count(prior)}.`,
            ],
            rand,
          ),
          source: ref.sources.warn,
          facts,
        };
      },
    });
  }

  const cuts = col.secCuts[row];
  if (cuts > 0) {
    const withAi = col.secCutsAi[row];
    out.push({
      kind: "filings",
      group: "company",
      weight: 0.45 + Math.min(0.3, cuts / 40) + (withAi ? 0.1 : 0),
      make: () => {
        const shown = `${count(cuts)}${col.secCutsFloor[row] ? "+" : ""}`;
        const lines: Lines =
          withAi > 0
            ? [() => `${count(withAi)} of them also mention artificial intelligence. Securities filings are reviewed line by line before they go out.`, () => `${count(withAi)} of those filings mention artificial intelligence as well. Both phrases were chosen by counsel.`]
            : [() => `None of them mention artificial intelligence in the same filing. The reductions are described in other words.`];
        const facts = [cell("company", "secCuts", row, cuts, count(cuts))];
        if (withAi > 0) facts.push(cell("company", "secCutsAi", row, withAi, count(withAi)));
        return { value: shown, label: `${who()} SEC filings since 2023 citing workforce reductions`, detail: pick(lines, rand), source: ref.sources.edgar, facts };
      },
    });
  }

  const exits = col.secExits12[row];
  if (exits > 0) {
    out.push({
      kind: "exits",
      group: "company",
      weight: 0.55,
      make: () => ({
        value: count(exits),
        label: `Restructuring reports ${who()} filed in the last 12 months`,
        detail: `Form 8-K, Item 2.05: costs of exit or disposal. The most recent was filed in ${monthYear(col.secExitLast[row])}.`,
        source: ref.sources.edgar,
        facts: [cell("company", "secExits12", row, exits, count(exits))],
      }),
    });
  }

  if (m.payRow >= 0) {
    const premium = ref.pay.premium[m.payRow];
    const wage = ref.pay.wage[m.payRow];
    if (Math.abs(premium) >= 3 && wage > 0) {
      out.push({
        kind: "pay",
        group: "company",
        weight: 0.4 + Math.min(0.3, Math.abs(premium) / 100),
        make: () => {
          const offer = thousands(wage);
          const lines: Lines =
            premium > 0
              ? [() => `Median offer on its labor filings for ${name}: ${offer}. The cost test reads a higher wage as a larger saving.`, () => `Its filings put the median offer for ${name} at ${offer}. Paying more than the market is also a reason to look at the software.`]
              : [() => `Median offer on its labor filings for ${name}: ${offer}, under the market. A cheaper hire is a slightly safer one.`];
          return { value: signedPct(premium, 0), label: `${who()} offers for this occupation against other employers`, detail: pick(lines, rand), source: ref.sources.lca, facts: [cell("companypay", "premium", m.payRow, premium, signedPct(premium, 0)), cell("companypay", "wage", m.payRow, wage, offer)] };
        },
      });
    }
  }

  if (m.trendRow >= 0 && m.trendBase > 0) {
    const change = (m.trendLast / m.trendBase - 1) * 100;
    if (Math.abs(change) >= 5) {
      out.push({
        kind: "trend",
        group: "company",
        weight: 0.4 + Math.min(0.35, Math.abs(change) / 150),
        make: () => {
          const base = count(m.trendBase);
          const last = count(m.trendLast);
          return {
            value: signedPct(change, 0),
            label: m.trendOwn ? `${who()} visa filings for this occupation, FY2026` : `${who()} visa labor filings, FY2026 against prior years`,
            detail:
              change < 0
                ? `A labor condition filing is a request to hire or keep a worker. ${who()} made ${last} this fiscal year, against an average of ${base} over the three before.`
                : `A labor condition filing is a request to hire or keep a worker. ${who()} made ${last} this fiscal year, up from an average of ${base}. Somebody there is still signing offers.`,
            source: ref.sources.lca,
            facts: [scoredFact("company.trendChange", change, signedPct(change, 0)), scoredFact("company.trendLast", m.trendLast, last), scoredFact("company.trendBase", m.trendBase, base)],
          };
        },
      });
    }
  }

  if (scored.position.level <= 1 && m.entryOpen > 0) {
    out.push({
      kind: "listings",
      group: "company",
      weight: 0.5,
      make: () => ({
        value: count(m.entryOpen),
        label: `Entry-level listings ${who()} has open this cycle`,
        detail: pick(
          [() => `New-graduate roles and internships on the lists students pass around. Being on the list at all is the signal, and it takes a little off the score.`, () => `Open entry-level roles, counted from the public lists. It is the one line here that argues ${who()} still hires at the bottom.`],
          rand,
        ),
        source: ref.sources.listings,
        facts: [scoredFact("company.entryOpen", m.entryOpen, count(m.entryOpen))],
      }),
    });
  }

  if (m.openRow >= 0) {
    out.push({
      kind: "openings",
      group: "company",
      weight: 0.42,
      make: () => {
        let total = 0;
        for (let k = 0; k < LEVELS.length; k++) total += ref.openPostings[m.openRow * LEVELS.length + k];
        return {
          value: count(total),
          label: `Open ${who()} postings in this occupation`,
          detail: `Read from its public job board in ${monthYear(col.atsDate[row])}. An open requisition is the plainest evidence against this score, and it is counted that way.`,
          source: ref.sources.boards,
          facts: [scoredFact("company.openTotal", total, count(total))],
        };
      },
    });
  }
}

function place(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, rand, place: where } = c;
  const m = scored.place;
  if (where.state < 0) return;
  const state = ref.stateName[where.state];
  const national = ref.model.nationalAiUse;
  const name = ref.occLower[scored.position.occ];

  if (m.wageBasis !== "none" && Math.abs(scored.local.wage - scored.position.wage) >= 0.5) {
    const local = scored.local.wage;
    const base = scored.position.wage;
    out.push({
      kind: "wage",
      group: "place",
      weight: 0.45 + Math.min(0.4, Math.abs(Math.log2(local / base))),
      make: () => {
        const level = LEVEL_WORDS[scored.position.level];
        const lines: Lines =
          local > base
            ? [() => `Nationally the same job at the same level is ${dollars(base)}. The agent's price does not change with the zip code; yours does.`, () => `Against ${dollars(base)} nationally for ${level} ${name}. A higher local wage makes the same agent a better deal.`]
            : [() => `Nationally the same job at the same level is ${dollars(base)}. Cheaper labor is a slightly harder thing to undercut.`, () => `Against ${dollars(base)} nationally for ${level} ${name}. A lower local wage narrows the agent's margin, a little.`];
        return { value: dollars(local), label: `Hourly wage the cost test uses for this job in ${m.wageBasis === "area" ? where.display : state}`, detail: pick(lines, rand), source: ref.sources.oflc, facts: [scoredFact("local.wage", local, dollars(local)), scoredFact("position.wage", base, dollars(base))] };
      },
    });
  }

  if (m.aiBasis !== "none") {
    out.push({
      kind: "local",
      group: "place",
      weight: 0.4 + Math.min(0.4, Math.abs(m.adoption) / 3),
      make: () => {
        const metro = m.aiBasis === "metro" && where.metro >= 0;
        const basis = metro ? ref.metroTitle.get(where.metro) : state;
        const lines: Lines =
          m.aiUse >= national
            ? [() => `Against ${pct1(national)} nationally. Employers around ${basis} are ahead of the curve you are being scored on.`, () => (c.have ? `The national figure is ${pct1(national)}. The employers around you are the early adopters.` : `The national figure is ${pct1(national)}. The firms you would be applying to are the early adopters.`)]
            : [() => `Against ${pct1(national)} nationally. Local employers are behind the national pace, which buys time and nothing else.`, () => `The national figure is ${pct1(national)}. Around ${basis} the software is arriving later, not differently.`];
        return { value: pct1(m.aiUse), label: `Firms in ${metro ? where.display : state} using AI now`, detail: pick(lines, rand), source: ref.sources.btos, facts: [cell(metro ? "metro" : "state", "aiUse", metro ? where.metro : where.state, m.aiUse, pct1(m.aiUse)), modelFact("nationalAiUse", national, pct1(national))] };
      },
    });
  }

  const unemp = ref.state.unemp[where.state];
  const change = ref.state.unempChange[where.state];
  if (unemp === unemp && change === change && Math.abs(change) >= 0.2) {
    out.push({
      kind: "jobless",
      group: "place",
      weight: 0.3 + Math.min(0.4, Math.abs(change) / 2),
      make: () => {
        const pts = Math.abs(change).toFixed(1);
        return {
          value: pct1(unemp),
          label: `Unemployment rate in ${state}, ${monthYear(ref.stateMeta.unemp)}`,
          detail: change > 0 ? `Up ${pts} points in a year. A looser market gives employers more room to wait for the software.` : `Down ${pts} points in a year. A tight labor market is the one local figure that argues for hiring a person.`,
          source: ref.sources.laus,
          facts: [cell("state", "unemp", where.state, unemp, pct1(unemp)), cell("state", "unempChange", where.state, change, pts)],
        };
      },
    });
  }

  const postings = ref.state.postingsYoy[where.state];
  if (postings === postings && Math.abs(postings) >= 2) {
    out.push({
      kind: "postings",
      group: "place",
      weight: 0.3 + Math.min(0.35, Math.abs(postings) / 30),
      make: () => ({
        value: signedPct(postings),
        label: `Job postings in ${state} against a year ago`,
        detail: postings < 0 ? (c.have ? `All occupations, all employers, one state. Fewer openings is fewer places to land if this seat goes.` : `All occupations, all employers, one state. Fewer openings means the ones that remain can ask for more.`) : `All occupations, all employers, one state. More openings than a year ago, which the score counts in your favor.`,
        source: ref.sources.indeed,
        facts: [cell("state", "postingsYoy", where.state, postings, signedPct(postings))],
      }),
    });
  }
}

function person(c: ReasonContext, out: Draft[]): void {
  const { ref, scored, names, rand, degree, school } = c;
  const m = scored.person;
  const name = ref.occLower[scored.position.occ];

  if (degree.cip >= 0 && m.fitValue === m.fitValue) {
    if (m.fitRow >= 0) {
      const recent = ref.fit.shareRecent[m.fitRow];
      const all = ref.fit.shareAll[m.fitRow];
      const share = recent === recent ? recent : all;
      if (share === share) {
        out.push({
          kind: "fit",
          group: "person",
          weight: 0.45 + Math.min(0.4, Math.abs(m.fit) / 4),
          make: () => {
            const major = m.majorRow >= 0 ? ref.majorName[m.majorRow] : names.degree;
            const lift = ref.fit.lift[m.fitRow];
            const facts = [cell("fit", recent === recent ? "shareRecent" : "shareAll", m.fitRow, share, pct1(share))];
            let lines: Lines;
            if (m.fitValue >= 0.5 && share >= 10) {
              lines = [() => `A degree in ${names.degree} is one of the usual ways in. That makes you the standard applicant, which is a crowded thing to be.`, () => `Measured from where degree holders actually work. A degree in ${names.degree} is a common way into this occupation, and the score comes down for it.`];
            } else if (m.fitValue >= 0.5 && lift >= 1.5) {
              const times = lift >= 10 ? String(Math.round(lift)) : lift.toFixed(1);
              facts.push(cell("fit", "lift", m.fitRow, lift, times));
              lines = [() => `A small share, and still ${times} times the rate for graduates of other fields. The degree points here more than most, and the score comes down for it.`];
            } else if (m.fitValue >= 0.5) {
              lines = [() => `The federal crosswalk lists a degree in ${names.degree} as preparation for this occupation. Few graduates take that road, but it is a marked one.`];
            } else {
              lines = [() => `Measured from where degree holders actually work. A degree in ${names.degree} rarely leads to work as ${name}, and the score goes up for it.`, () => `Few people with a degree in ${names.degree} end up as ${name}. You would be arriving by the side door, behind the applicants the role was written for.`];
            }
            return { value: pct1(share), label: `Share of ${major} graduates working in this occupation group`, detail: pick(lines, rand), source: ref.sources.acs, facts };
          },
        });
      }
    } else {
      out.push({
        kind: "fit",
        group: "person",
        weight: 0.6,
        make: () => ({
          value: "<1%",
          label: "Share of graduates in your field working in this occupation",
          detail: `The pairing of ${names.degree} and ${name} is rare enough that the survey has no cell for it. The score treats it as a long way round.`,
          source: ref.sources.acs,
          facts: [scoredFact("person.fitValue", m.fitValue, "1")],
        }),
      });
    }
  }

  if (m.majorRow >= 0) {
    const under = ref.major.underemployment[m.majorRow];
    if (under === under) {
      out.push({
        kind: "major",
        group: "person",
        weight: 0.35 + Math.min(0.4, Math.abs(m.major) / 2),
        make: () => {
          const major = ref.majorName[m.majorRow];
          return {
            value: pct1(under),
            label: `Underemployment among recent ${major} graduates`,
            detail: pick(
              [() => `Underemployed means holding a job that does not need the degree. For recent ${major} graduates it is the outcome for that share.`, () => `That share of recent ${major} graduates work jobs that do not require a degree. The brochure for ${names.degree} used a different statistic.`],
              rand,
            ),
            source: ref.sources.nyfed,
            facts: [cell("major", "underemployment", m.majorRow, under, pct1(under))],
          };
        },
      });
    }
  }

  if (m.fosRow >= 0 && m.fosNational >= 0) {
    out.push({
      kind: "earnings",
      group: "person",
      weight: 0.45 + Math.min(0.35, Math.abs(m.earnings) / 2),
      make: () => {
        const first = m.earnPeriod === 1;
        const mine = first ? ref.fos.earn1[m.fosRow] : ref.fos.earn4[m.fosRow];
        const all = first ? ref.fos.natEarn1[m.fosNational] : ref.fos.natEarn4[m.fosNational];
        const levelWord = DEGREE_WORDS[degree.level >= 0 ? degree.level : 1];
        const lines: Lines =
          mine >= all
            ? [() => `The national median for the same field at the ${levelWord} level is ${thousands(all)}. Graduates of this program start ahead, and the score credits it.`, () => `Against ${thousands(all)} nationally for the same field and level. The program places above its field, which is worth a little here.`]
            : [() => `The national median for the same field at the ${levelWord} level is ${thousands(all)}. The gap is measured in dollars and read by employers as signal.`, () => `Against ${thousands(all)} nationally for the same field and level. The program places below its field, and the score counts that.`];
        return {
          value: thousands(mine),
          label: `Median pay ${first ? "a year" : "four years"} after this degree at ${names.school}`,
          detail: pick(lines, rand),
          source: ref.sources.scorecard,
          facts: [cell("fos", first ? "earn1" : "earn4", m.fosRow, mine, thousands(mine)), cell("fos", first ? "natEarn1" : "natEarn4", m.fosNational, all, thousands(all))],
        };
      },
    });
  } else if (school.row >= 0 && m.schoolRank === m.schoolRank) {
    out.push({
      kind: "earnings",
      group: "person",
      weight: 0.35 + Math.min(0.3, Math.abs(m.schoolRank - 0.5)),
      make: () => {
        const shown = percentile(m.schoolRank);
        return {
          value: shown,
          label: `Percentile of ${names.school} for graduate earnings`,
          detail: m.schoolRank >= 0.5 ? `Ranked among every college that reports earnings ten years after entry. The name on the diploma is doing some work for you.` : `Ranked among every college that reports earnings ten years after entry. The name on the diploma is not doing much of the work.`,
          source: ref.sources.scorecard,
          facts: [cell("school", "earn10Rank", school.row, m.schoolRank, shown)],
        };
      },
    });
  }

  if (m.standing >= 3) {
    const added = Math.round(m.standing);
    const span = NUMBER_WORDS[PREMIUM.years] ?? String(PREMIUM.years);
    out.push({
      kind: "standing",
      group: "person",
      weight: 0.55 + Math.min(0.45, m.standing / 25),
      make: () => {
        const facts: Fact[] = [scoredFact("person.standing", m.standing, String(added))];
        const lines: (() => string)[] = [];
        if (c.years !== undefined) {
          const shown = c.years % 1 === 0 ? String(c.years) : c.years.toFixed(1);
          lines.push(() => {
            facts.push({ from: "input", path: "years", value: c.years as number, shown });
            return `The discount on this job belongs to whoever holds the relationships, and the model credits it over ${span} years in the seat. You entered ${shown}.`;
          });
        } else if (c.past === 0) {
          lines.push(() => `The people who hold this job are safer than the people applying for it. With no experience entered, you are scored as an applicant, starting where the software starts.`);
          lines.push(() => `The discount on this job belongs to whoever already holds the relationships. You would arrive without any, through the seat that is being automated.`);
        } else {
          lines.push(() => `The discount on this job belongs to whoever holds the relationships, and it is earned over ${span} years in the seat. The past roles you listed count for part of that.`);
        }
        return { value: `+${added}`, label: "Points added back for standing you do not have yet", detail: pick(lines, rand), source: `${YOUR_ENTRY}; ${ref.sources.premium ?? "the site's own view"}`, facts };
      },
    });
  }

  const gpa = c.gpa;
  if (gpa !== null && !c.have) {
    out.push({
      kind: "gpa",
      group: "person",
      weight: 0.3 + Math.min(0.35, Math.abs(m.gpa) / 4),
      make: () => {
        const shown = gpa.toFixed(2);
        const lines: Lines =
          gpa < 3
            ? [() => `Below the line most screens still draw at three. The score goes up for it.`, () => `Under the cutoff most applicant filters use. The filter does not round up, and neither does the score.`]
            : gpa < 3.6
              ? [() => `Clears the common screen and stops there. The model treats it as close to neutral.`, () => `Enough to pass the filter, not enough to be remembered by it. It barely moves the number.`]
              : [() => `High enough to pass every screen that reads it. It takes a little off the score and nothing off the exposure of the work.`, () => `A number that clears any filter. Coursework is also the one subject the model has fully covered.`];
        return { value: shown, label: "GPA, as entered", detail: pick(lines, rand), source: YOUR_ENTRY, facts: [{ from: "input", path: "gpa", value: gpa, shown }] };
      },
    });
  }

  const years = c.years;
  if (years !== undefined) {
    out.push({
      kind: "experience",
      group: "person",
      weight: 0.35 + Math.min(0.3, Math.abs(m.experience) / 6),
      make: () => {
        const shown = years % 1 === 0 ? String(years) : years.toFixed(1);
        return {
          value: `${shown} yr`,
          label: c.have ? "Years in the role, as entered" : "Experience, as entered",
          detail: c.have
            ? years < 1
              ? `Entry-level work in exposed occupations is where the losses are being measured. Under a year in the seat puts the newest hire in that group.`
              : `Each year in the seat takes a point off, down to a floor. Tenure is the one input on this page the software cannot back-date.`
            : years < 1
              ? `Entry-level work in exposed occupations is where the losses are being measured. No experience puts you in that group.`
              : `Each year takes a point off, down to a floor. Experience is the part of a resume a model cannot generate for you.`,
          source: YOUR_ENTRY,
          facts: [{ from: "input", path: "years", value: years, shown }],
        };
      },
    });
  } else if (c.past === 0) {
    if (!c.have) out.push({
      kind: "experience",
      group: "person",
      weight: 0.45,
      make: () => ({
        value: "0",
        label: "Past roles entered",
        detail: pick([() => `Entry-level work in exposed occupations is where the losses are being measured. With nothing listed, that is the group you are in.`, () => `Nothing listed. The first job is the one the software competes for hardest, and this would be the first.`], rand),
        source: YOUR_ENTRY,
        facts: [{ from: "input", path: "past", value: 0, shown: "0" }],
      }),
    });
  } else {
    out.push({
      kind: "experience",
      group: "person",
      weight: 0.3 + Math.min(0.3, Math.abs(m.experience) / 6),
      make: () => ({
        value: String(c.past),
        label: m.known > 0 ? `Past roles entered, ${m.known} at employers in the index` : "Past roles entered",
        detail: pick(c.have ? [() => `Every entry takes something off. The work that gets automated first is the work done by people with nothing here.`, () => `Each one lowers the score a little, more when the employer is one the index knows. A record of being hired before is what the people losing ground lack.`] : [() => `Each one lowers the score a little, more when the employer is one the index knows. Experience is the part of a resume a model cannot generate for you.`, () => `Every entry takes something off. The work that gets automated first is the work done by people with nothing here.`], rand),
        source: YOUR_ENTRY,
        facts: m.known > 0 ? [{ from: "input", path: "past", value: c.past, shown: String(c.past) }, { from: "input", path: "known", value: m.known, shown: String(m.known) }] : [{ from: "input", path: "past", value: c.past, shown: String(c.past) }],
      }),
    });
  }
}

const GROUP_ORDER: Group[] = ["position", "cost", "company", "place", "person"];
const GROUP_INDEX: Record<Group, number> = { position: 0, cost: 1, company: 2, place: 3, person: 4 };
const PER_GROUP = [3, 2, 2, 2, 2];
export const MIN_REASONS = 4;
export const MAX_REASONS = 6;
const JITTER = 0.5;
const REPEAT_PENALTY = 0.25;

export function drafts(c: ReasonContext): Draft[] {
  const out: Draft[] = [];
  position(c, out);
  cost(c, out);
  company(c, out);
  place(c, out);
  person(c, out);
  return out;
}

export function choose(c: ReasonContext, all: Draft[]): Chosen[] {
  const { scored, rand } = c;
  const buckets: number[][] = [[], [], [], [], []];
  for (let i = 0; i < all.length; i++) {
    all[i].weight += rand() * JITTER;
    buckets[GROUP_INDEX[all[i].group]].push(i);
  }
  for (const b of buckets) b.sort((x, y) => all[y].weight - all[x].weight || x - y);
  const kinds: string[] = [];
  const used = [0, 0, 0, 0, 0];
  const picked: Draft[] = [];
  const best = (g: number): number => {
    const b = buckets[g];
    for (let k = 0; k < b.length; k++) if (b[k] >= 0 && !kinds.includes(all[b[k]].kind)) return k;
    return -1;
  };
  const take = (g: number): boolean => {
    const k = best(g);
    if (k < 0) return false;
    const d = all[buckets[g][k]];
    buckets[g][k] = -1;
    kinds.push(d.kind);
    used[g]++;
    picked.push(d);
    return true;
  };
  take(0);
  take(1);
  const moved = [Math.abs(scored.company.points), Math.abs(scored.place.points), Math.abs(scored.person.points)];
  const first = moved[0] >= moved[1] && moved[0] >= moved[2] ? 2 : moved[1] >= moved[2] ? 3 : 4;
  const rest = first === 2 ? (moved[1] >= moved[2] ? [3, 4] : [4, 3]) : first === 3 ? (moved[0] >= moved[2] ? [2, 4] : [4, 2]) : moved[0] >= moved[1] ? [2, 3] : [3, 2];
  if (!take(first) && !take(rest[0])) take(rest[1]);
  const target = Math.min(MAX_REASONS, Math.max(MIN_REASONS, 5 + (rand() < 0.4 ? 1 : 0) - (rand() < 0.25 ? 1 : 0)));
  while (picked.length < target) {
    let group = -1;
    let top = -Infinity;
    for (let g = 0; g < GROUP_ORDER.length; g++) {
      if (used[g] >= PER_GROUP[g]) continue;
      const k = best(g);
      if (k < 0) continue;
      const w = all[buckets[g][k]].weight - used[g] * REPEAT_PENALTY;
      if (w > top) {
        top = w;
        group = g;
      }
    }
    if (group < 0 || !take(group)) break;
  }
  for (let g = 0; g < GROUP_ORDER.length && picked.length < MIN_REASONS; g++) {
    while (picked.length < MIN_REASONS && take(g)) continue;
  }
  picked.sort((a, b) => GROUP_INDEX[a.group] - GROUP_INDEX[b.group]);
  const out = new Array<Chosen>(picked.length);
  for (let i = 0; i < picked.length; i++) {
    const d = picked[i];
    const made = d.make();
    out[i] = { kind: d.kind, group: d.group, weight: d.weight, value: made.value, label: made.label, detail: made.detail, source: made.source, facts: made.facts };
  }
  return out;
}

export function publish(d: Chosen): PublicReason {
  return { value: d.value, label: d.label, detail: d.detail, source: d.source };
}
