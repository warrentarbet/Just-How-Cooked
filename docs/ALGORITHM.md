# The Cooked Score

What the engine computes, from what, and how far each part can be trusted. Every number below is from the snapshot `ref-20261130-26b3614c` (data as of 2026-11-30) unless it says otherwise. Code is in `src/engine/`; the model itself is `model.ts` (position) and `score.ts` (modifiers), about 500 lines together.

Each term is marked **measured** (read from or fitted to a public dataset), **derived** (arithmetic on measured values) or **assumed** (a choice made here, with nothing to fit it to). The assumed ones are where the score can be wrong without any data being wrong.

A fourth mark, **judgment**, is for the house view: a position this site takes where no dataset reaches. An assumption is a placeholder for a measurement that does not exist yet; a judgment is an opinion, stated as one, with the reason for it and the evidence that would change it. The judgment terms are the human premium (3.9) and standing (4.4). Their editorial table is `scripts/ingest/occ/human_premium.csv`, one reason per row; their weights are the constant `PREMIUM` in `model.ts`. Sections 3.8 to 3.10, 4.4, 4.6, 6, 7 and 9 were written on 2026-12-01 from a snapshot compiled that day from the same staged data plus the tables those sections name.

## 1. Shape

```
score = position + company + place + person          whole points, 0 to 100
```

- `position` is the score of an occupation (SOC 2018, six digits) at a seniority level. It uses nothing about the visitor, the company or the place: national wages, national figures. The same position gets the same position score at any company, and whether the visitor holds the job or wants it (4.6).
- `company`, `place` and `person` are bounded adjustments in points, each computed separately and reported separately. They can be negative.
- The response carries the four numbers in `parts`. They are whole numbers and sum to `score` exactly.

Measured over 100,000 mixed requests: company moves the score by −6 to +10 points (1.5 on average), place by −6 to +2 (0.5), person by −9 to +28 (2.6). The position carries the rest. The person part is larger than it was because of standing (4.4): on a position whose premium belongs to whoever holds the clients, a visitor without the years gets part of the discount taken back.

## 2. From a request to a position

### 2.1 Role title to occupation and seniority

`resolve.ts`, `titles.ts`. Two paths.

**A title of the role index** (3,993 titles and their aliases, 15,308 names) is looked up exactly by normalized name. The mapping to SOC and seniority was staged by `scripts/ingest/ent/roles_map.py` with a confidence per title.

**A typed title** first has its seniority words read off; when what remains is a title of the role index (Financial Advisor Trainee reads Financial Advisor), the index mapping is used at the typed level. Otherwise it goes through the general resolver, an exact port of `scripts/ingest/ent/titles_lib.py` (0 mismatches on 1,585 reference vectors and on all 10,360 held-out write-ins): strip and read seniority words, correct one misspelled rare word per title by one edit toward a frequent word (at most two tried), look the core title up in a table of 110,186 titles seen in DOL filings, the O*NET and Census title files and 12 hand-checked titles (`config/title_curated.json`, weight 25), try the first job of a compound title (teller/receptionist), fall back to the longest matching suffix, then to word n-grams (182,876 of them). The result is an occupation, a probability, a confidence calibrated on held-out titles, and the probability mass of the occupation's minor and major group.

Visa filings over-represent computing, engineering, finance and medicine. In the n-gram table and the prior (not in the rows of whole titles), each occupation's evidence is multiplied by its share of OEWS employment over its share of filing evidence, held within 1/10 to 10 and raised to the power 0.5 (derived; the power and cap chosen on the tuning slice and unseen filed titles together). Measured on the tuning slice: top-1 51.35% with it on the n-grams only, 48.35% without it, 51.06% with it also on whole titles, which also moved named titles badly (chief executive officer to general and operations managers), so it is not applied there.

The engine then decides how specific it is entitled to be:

| Path | Condition | Position used |
|---|---|---|
| index | confidence ≥ 0.3 | the occupation |
| index | below 0.3, minor group probability ≥ 0.5 | its minor group |
| index | otherwise | its major group |
| typed | confidence ≥ 0.3 | the occupation |
| typed, exact or suffix | below 0.3, minor group probability ≥ 0.9 | its minor group |
| typed, exact or suffix | major group probability ≥ 0.5 | its major group |
| typed, n-grams | below 0.3, evidence strength ≥ 16 | its minor group |
| typed, n-grams | strength ≥ 0.2 and major group probability ≥ 0.8 | its major group |
| typed | none of these, or no match | the major group of the role family if the request carries one, else all occupations |

Group and all-occupation rows are employment-weighted means of their members, compiled as ordinary rows. The response says what was used in `position.level` and `position.confidence`.

The 10,360 held-out Census write-in titles with hand-assigned codes (`titles/heldout_writeins`) are split by a hash of the normalized title: four fifths (7,982) are the tuning slice, on which the resolver parameters, the confidence calibration and the thresholds above were chosen; one fifth (2,378) is held back and was scored only before and after. A typed title here is one whose whole name is not in the role index (4,090 tuning, 984 held back). Two measures: how often the level the engine names contains the hand-assigned occupation, and how far the position score lands from the score of the hand-assigned occupation (with the model as of 2026-12-01).

| Typed held-out titles | Top occupation right | Occupation named, right | Named level right (of all) | Left at all occupations | Mean score error |
|---|---|---|---|---|---|
| tuning, before | 27.2% | 1,250 named, 52.9% | 34.7% | 37.3% | 13.1 points |
| tuning, after | 31.5% | 1,950 named, 50.8% | 40.9% | 21.5% | 11.2 |
| held back, before | 27.0% | 317 named, 51.7% | 30.9% | 34.3% | 13.6 |
| held back, after | 31.5% | 576 named, 41.8% | 35.5% | 17.6% | 12.9 |

Index titles among the write-ins: a named level right 76.5% before and 75.9% after (tuning), 76.9% and 76.5% (held back). The reference resolver alone, top occupation over all write-ins: 48.3% to 51.3% on the tuning slice, 54.5% to 56.6% held back. On the held-back slice a named occupation is right less often than on the tuning slice (41.8% against 50.8%): more titles are named, and the extra ones are the harder ones; the share of a named level that is right fell from 47.1% to 43.4%. An n-gram answer is degraded to its minor group only on strong evidence, because the n-gram model sharpens its distribution when it has little evidence and its group probabilities are overconfident exactly where they matter (with the earlier gate at strength 2 and the new tables, a named minor group was right 33% of the time). Census write-ins are terser and messier than what a visitor types, so these are floors.

Measured: the tables, the calibration and the two slices. Derived: the prior shift. Assumed: the 0.3 cut for naming an occupation (the stage's recommendation), the 12 curated typed titles and the hand overrides of the role index, and the rule that a named level should be right at least about half the time on the tuning slice.

### 2.2 Seniority

Six levels: intern, entry, mid, senior, lead, executive. Read from the title by the staged rules (`titles/seniority_rules`): "junior", "associate", "new grad", "trainee", "in training", "apprentice" and a trailing I are entry; a trailing II is mid and III senior; "senior" and "sr" are senior; "staff", "principal", "lead", "manager" and "director" are lead; "head of", "vp", "chief", "managing director" and "partner" are executive; no marker is mid. Named ladders are read as rungs (assumed, from how the jobs are staffed): sales and business development representatives (SDR, BDR) are entry and an enterprise, strategic or major account executive senior, against a plain account executive at mid; associate advisor, advisor associate, wealth management and investment banking analysts, paraplanners and law firm associates (litigation, corporate) are entry; student teachers and student nurses are intern; assistant, adjunct and visiting faculty and lecturers are mid, associate and full professors senior, distinguished, chaired and emeritus professors lead; a chief resident is mid; junior, non-equity and associate partners are lead. An index title carries its level from the stage, where a hand override may set it.

### 2.3 Company

Looked up by normalized name or alias among the 4,996 companies of the site index (12,319 aliases), then by a canonical form of the name (saint and st, mount and mt, fort and ft, univ and university, & and and, a leading "the" and a trailing legal suffix such as Inc or LLC dropped). A name the index does not know is then looked up among 25,365 recognised employers (`companies/employers`, 44,807 names and aliases: every IPEDS institution, CMS-registered hospitals, Census unified school districts, Federal Register agencies, state governments, counties and cities of 20,000 or more), and failing that its shape is read (a name ending in "hospital", "medical center", "school district", "university", "county", "police department" and the like). Either way it gets the sector and NAICS industry of its kind (college, community college, trade school, school district, school, federal, state or local government, nonprofit, hospital, other health care) and, from the list, its proper name; no fact about the named employer is used, so it is never "named". Free text that matches none contributes nothing. Each company row has an identity confidence from the stage; facts about the named company (notices, filings, pay, hiring) are used and shown only at 0.9 or better. Below that, only its sector is used.

The sector's AI adoption comes from the company's NAICS industry when the stage found one (2,614 companies) and that industry belongs to the site sector the company is filed under; 447 companies whose NAICS code points outside their sector (a hospital system filed under its university arm) use the sector blend instead.

### 2.4 School and degree

School by IPEDS id, else by name or alias (6,391 schools). Degree by `(school, level, program name)` against the built index, which now carries a CIP code per program (179,783 programs; the 3,258 added by hand have none), else by program name alone (4,572 names). The CIP code leads to a field-to-occupation fit, a major group, and school-by-field earnings.

### 2.5 Place

`location` is optional. It is looked up among 30,766 place names (states and state codes, metros, cities, counties, `City, ST`, `City State`, and 97 nicknames such as NYC, Bay Area, DFW, SWFL), directly and in canonical form (Ft Myers reads Fort Myers, St. Pete Saint Petersburg), then by parts: a trailing country or ZIP code is dropped, leading words such as greater, downtown or metro and trailing ones such as area or region are dropped, a trailing state name or code narrows the city to that state (a code that is also a word, IN, OR, ME, OK, HI, LA, PA, MA, DE, ID, AL, CO, MO, OH, only after a comma or in capitals), and a five-digit ZIP code alone finds the county holding most of its area among 33,642 ZIP code areas. LA reads Los Angeles; Louisiana is Louisiana, `, LA` or the state name. A city name found in several states prefers the school's state, unless it is also the name of a metro area; a metro reading is dropped when a city of the same name already points at that metro, so Newark, NJ stays in New Jersey. With no usable location the state of the school is used and the response says so (`place.basis: "school"`); with no school either, figures are national and `place` is `null`.

## 3. The position score

```
position = 100 × (E × R + Q) × M × S                    the bracket times M clamped to 0..1

E = x × (0.5 + 0.5 × c)                                 exposure
c = consensus × (1 − (θ − θmin))                        consensus, discounted for complementarity
R = max over price tiers t of  A_t × K_t                reliability times cost win, best tier
A_t = ln((e^(kW) + u_t) / (1 + u_t)) / (kW)             reliability over the window
u_t = (L / H_t)^β,   k = β ln 2 / D
K_t = Φ( log10(w × A_t / c_t) / σ )                     cost test
M = 1 + clamp(−g / 100, −0.15, +0.15)                   outlook
Q = ready × deployed                                    machines that are not language models (3.8)
S = max(1/3, (1 − seat) × (1 − book × own))             what the human premium lets through (3.9)
```

In words: the share of the job a model is rated able to do, times the chance an agent finishes a unit of that work unsupervised and for less than the wage; plus the share a deployed machine does where the federal projection says machines are replacing the occupation; adjusted by whether the occupation is projected to shrink; and then cut where the client is buying a person. `S` is 1 for most positions, and the model is then the one of the first release.

### 3.1 Capability share `x`

The share of working time spent on tasks rated as exposed.

- Tasks: O*NET 31.0 task statements (18,838 rows). **Measured.**
- Rating: Eloundou et al., "GPTs are GPTs" (March 2023). Each task has a human label and a GPT-4 label; E1 (a model alone halves the time) and E2 (a model with tools does) both count as 1, E0 as 0, and the two raters are averaged. **Measured**, but dated: see section 13.
- Physical tasks count as 0 whatever the rating, by the physical flag of Anthropic's "What work can robots do" release (30 September 2026). **Measured** (a model's judgment of each task).
- Weights: each task's share of the occupation's working time, from the same release. It is the only published time allocation covering every task; it is a model estimate, not a time-use survey. **Measured, weakly.**
- `x = Σ share × rating / Σ share` over rated tasks. 798 of 867 occupations have their own; the rest take the employment-weighted value of their broad occupation, minor group or major group, and the response notes it.

E1 and E2 are both counted in full because the question of whether the tool-using version works reliably and cheaply is asked separately, by `R`. Counting E2 at half and then applying `R` would discount the same doubt twice.

### 3.2 Consensus `c` and the factor `0.5 + 0.5c`

`x` is one rating exercise from 2023. The consensus checks it against everyone else.

- `consensus`: the occupation's mean percentile across seven published measures, half weight to theory (Eloundou human and GPT-4 ratings, Eisfeldt et al., ILO 2025, Felten language-modeling AIOE) and half to observed usage (Anthropic observed exposure, Microsoft Copilot applicability). This is the construction BLS used for its exposure categories, with two more theory measures; it correlates 0.963 with the BLS category. **Measured.**
- `θ`: the IMF complementarity index (Pizzinelli et al., WP/23/216) recomputed on O*NET 31.0 work context: face-to-face contact, responsibility for others, physical presence, criticality of errors, routine, skill level. High θ means the work needs a person present for reasons other than the task itself. The discount is `θ − θmin` (θmin = 0.382), so the least shielded occupation gets none. **Measured**, the method replicated here since the IMF publishes no occupation file.
- The factor runs from 0.5 (every other measure puts the occupation at the bottom) to 1.0 (at the top, with no shield). **Assumed**: the floor of 0.5 says the 2023 task rating is worth at least half its face value even when usage data disagrees.

### 3.3 The unit of work `L`

Whether an agent can replace a position depends on how long it must work without a person catching its errors. That is what seniority is taken to mean.

```
span = clamp(level + job zone − 4, 0, 6)       level: intern 0 to executive 5; job zone: O*NET 1 to 5
```

| span | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|---|
| unit | a single task | a day | a week | a month | a quarter | a year | two years |
| hours | the occupation's typical exposed task | 8 | 40 | 173 | 520 | 2,080 | 4,160 |

A mid-level position in a Job Zone 4 occupation (most degree jobs) is judged on a week of unsupervised work; an intern in the same occupation on a single task; a lead on a quarter; an executive in a Job Zone 5 occupation on two years. The single-task length is the geometric mean of hours per occurrence over the occupation's exposed, non-physical tasks (0.44 hours on average across occupations). For longer spans `L` is the span or the task length, whichever is longer.

Job zone is **measured** (O*NET). The ladder is **assumed**, and it is the second most consequential choice in the model (section 9).

### 3.4 Reliability `A`

- `H`: the length of task, in human hours, that the best measured agent completes half the time. METR time horizons: 17.41 hours for the model released 2026-04-07, 95% interval 8.5 to 55 hours. **Measured**, on software, machine-learning and security tasks.
- `D`: the doubling time of that horizon, 128.7 days (95% interval 104 to 158). **Measured.**
- `β = 0.803`: how fast success falls as tasks get longer, from logistic fits to METR's raw runs: `P(success) = 1 / (1 + (L / H)^β)`. **Measured.**
- METR froze its page on 2026-09-08 and the last robust measurement is 237 days old. The horizon is carried forward on the published trend to the snapshot date: 62.4 hours today for the frontier tier. **Assumed**, and the most consequential choice in the model.
- The same horizon is applied to all non-physical work, not only software. **Assumed** (`horizon_domain_factor = 1.0`).
- `W = 730` days: the score describes the next two years, not today. Reliability is the average of the success probability over that window with the horizon still doubling every `D` days. The integral has the closed form above. A unit of work exactly as long as today's horizon has a 50% success rate today and 79% averaged over the window. **Assumed.**

### 3.5 Cost test `K` and the price tiers

- Tokens: 301,131 per human hour of task, from a fit on 7,411 METR agent runs (`tokens = 10^3.717 × minutes^0.991`). The scatter is one standard deviation of 0.616 in log10, a factor of 4.1 either way. **Measured**, on software tasks.
- Price: OpenRouter list prices, blended at the measured mix of agent runs (6.78% output tokens). **Measured**, fetched each refresh.
- Three tiers, chosen by rule from the Epoch Capabilities Index: **frontier**, the most capable priced model (Claude Fable 5.2, $10.17 per million tokens blended, $3.06 per agent hour); **mid**, the cheapest model at least as capable as the frontier was 183 days ago (GPT-6.1 Terra, $1.27, $0.38 per hour); **cheap**, the same for 365 days ago (GLM 5.3 Flash, $0.039, $0.012 per hour). A tier's horizon is the trend line that many days back: 62.4, 23.3 and 8.7 hours. The lags are **assumed**.
- `w`: the hourly wage of the occupation at the visitor's seniority (3.6).
- An agent that succeeds with probability `A` costs `c / A` per finished hour. `K` is the probability that this is below the wage, given the measured scatter in token use: `Φ(log10(w × A / c) / σ)`.
- The score takes the tier with the best `A × K`. Frontier wins for long units; a cheaper tier wins only where its shorter horizon still covers the work.

At today's prices `K` is above 0.9 for almost every non-physical position: an agent hour costs cents to three dollars. The cost test is in the model because prices and wages are what would change it, and because it is the term a price cut moves; it is not what separates positions today. Removing it entirely moves the index by 1.8 points on average.

### 3.6 Wage by seniority `w`

DOL prevailing wage levels I to IV for the occupation (July 2026, built on OEWS May 2025), mixed by seniority. The mix is the share of DOL labor condition filings at each wage level among titles carrying that seniority marker: an intern title is 69% level I; an executive title is 55% level IV; a mid-level or unmarked title is 21%, 53%, 16%, 10%. **Measured** (3.1 million filings with a wage level). Floor: the federal minimum wage.

### 3.7 Outlook `M`

`g` is the BLS projected change in employment, 2025 to 2035, in percent. A projected decline of 10% raises the score by 10%; growth of 10% lowers it by 10%; capped at 15% either way. **Measured** projection, **assumed** one-for-one mapping and cap. BLS states that its projections already account for AI in the occupations where it expects an effect, so this term partly double counts exposure; the cap is there for that reason.

### 3.8 Machines that are not language models `Q`

Kiosks, self-checkout, cash machines, banking apps, guided vehicles, sorting equipment. A physical task counts as zero in `x`, so the first release scored a cashier at 16 and a bank teller at 32 on their paperwork alone.

```
Q = ready × deployed
ready    = Σ over physical tasks of  time share × (tier / 3) × (deployed systems / cited systems)
deployed = share of the occupation's 2025 jobs in industries where the federal projection gives
           capital/labor substitution as a reason for the occupation's share to fall
```

- `tier`: Anthropic's "What work can robots do" (30 September 2026) rates every physical task E0 to E3: no cited system can do it, only in a purpose-built cell, in a structured human facility, in unstructured environments. **Measured** (a model's judgment of each task against systems it cites). Dividing by 3 reads the tier as a share. **Assumed.**
- `deployed systems / cited systems`: the same release counts, for each task, the cited systems that are deployed, sold or only demonstrated. The share that are deployed stands where reliability stands in the language-model term. It is 0.69 for tellers, 0.53 for cashiers, 0.31 for heavy truck drivers. **Measured**, weakly: a count of citations, not of installations.
- `deployed`: BLS Employment Projections 2025-35, Table 1.12, lists the analysts' reason for each occupation's change, industry by industry. Rows whose kind includes capital/labor substitution, whose direction is a decrease and which do not mention artificial intelligence are taken as deployment evidence; the National Employment Matrix gives the jobs in each cited industry; a reason given for all industries counts as 1. **Measured** (analysts' statements and BLS employment). Rows that mention AI are left out because the language-model term already scores that work.
- `Q` is added to `E × R` before the outlook. `x` covers non-physical time and `ready` physical time, so the two never exceed the working week (the compiler fails the build if they do). It does not vary with seniority.
- 50 occupations have a cited substitution; 45 gain a point or more. Cashiers: a third of the week rated machine work, 53% of the cited systems deployed, self-checkout cited for all industries, `Q` = 0.18, position 16 to 35. Tellers: `Q` = 0.25 in industries holding 96% of the jobs, 32 to 60. Heavy truck drivers: half the week rated machine work and autonomous trucks cited in mining only, 0.5% of drivers, so `Q` = 0.001. The reason line quotes the analysts' sentence.

There is no price and no measured failure rate for a machine, so this term has no cost test. The deployed share of cited systems and the analysts' statements are what stand in for one.

### 3.9 The human premium `S`

**Judgment.** For some work the client is buying a person: an identical output from software would be refused. No benchmark measures that, so the first release gave it nothing, and scored a financial advisor with clients at 70, the same as an account executive and above a paralegal. The view of this site is that such seats hold until there is evidence, beyond benchmarks, that clients accept the substitute. `S` is the share of a position's exposure that the premium lets through to the score.

It has two channels, by who holds the protection.

**The seat.** Protection that belongs to anyone in the seat: the work has to be done in person, or the law wants a named, licensed person.

```
seat(level) = 1 − (1 − 0.2 × care) × (1 − held × licensed(level))
held        = 1 − (1 − 0.2 × licence) × (1 − stated)
care        = clamp(importance of Assisting and Caring for Others − 3.5, 0, 1)
```

- Care: O*NET 31.0 importance of the work activity, on its five-point scale, read from "between important and very important" (3.5) to 4.5 and above. **Measured**; the anchors are **assumed**.
- `licence`: the share of workers in the occupation required to hold a licence or certification, BLS Occupational Requirements Survey 2025 (226 occupations). Where ORS publishes none, the CPS share of the major group holding a government licence is used if it is at least half (legal 59.8%, healthcare practitioners 71.3%), else zero. **Measured.**
- `stated`: 0.2, 0.4 or 0.6 for an editorial grade of 1, 2 or 3 on the grounds health, children or liberty (below). **Judgment.**
- `licensed(level)` is 0 for an intern and 1 from entry level up: an intern holds no licence and no office.
- The weights of 0.2: a licence everyone must hold, or care rated at the top of the scale, each stops a fifth of the exposure from reaching the seat. **Judgment.** A licence limits who may sign; it does not fix how many signers are needed, which is why it is worth less than a client.

**The book.** Protection that belongs to whoever holds the relationship: clients, accounts, a reputation that follows a person and takes years to build.

```
book     = 1 − (1 − 0.25 × advisory) × (1 − stated)
advisory = sqrt(u(relationships) × u(advice)) × clamp(((freedom + priorities) / 2 − repeat) / 2, 0, 1)
u(v)     = clamp(v − 3.5, 0, 1)
own      = 0 intern, 0.25 entry, 1 from mid level up
```

- `advisory`: O*NET importance of Establishing and Maintaining Interpersonal Relationships and of Providing Consultation and Advice to Others, gated by discretion: Freedom to Make Decisions and Determine Tasks, Priorities and Goals, less Importance of Repeating Same Tasks. Relationships without advice, or either one in routine work, read as zero. That gate is what keeps a call centre out: customer service representatives rate relationships at 3.7 and discretion below zero. **Measured**; the form and anchors are **assumed**; the weight of 0.25 is **judgment**, held low because the survey items are noisy (editors and tutors score high on them).
- `stated`: the editorial grade on the grounds money or relationship. **Judgment.**
- `own`: the title's seniority says who holds the book. A title marked junior, associate, trainee or intern is the seat that does the prospecting, the preparation and the paperwork; an unmarked title is the seat that holds the clients. **Judgment.** This is the part of the model that separates holding a job from getting it: the advisor is safe, and the seat that used to produce the next advisor is what gets automated.

**The editorial table.** `scripts/ingest/occ/human_premium.csv`, staged as `human_premium` and joined to the measured inputs in `premium_occ`. 35 rows covering 70 occupations, each with a grade, a ground and one sentence of reason, which is shown to visitors as the site's view.

| Grade | Meaning | Rows |
|---|---|---|
| 3 | the person is the product | personal financial advisors (money); judges (liberty) |
| 2 | a named person holds the relationship or the office | insurance agents, real estate agents and brokers (money); sales representatives of services and of technical products (relationship); hearing officers, mediators (liberty) |
| 1 | the relationship or the name helps and does not hold the seat alone | lawyers, detectives, police (liberty); physicians and surgeons, dentists (health); school teachers from preschool to secondary, childcare workers (children); securities sales agents (money); other wholesale representatives (relationship) |
| 0 | commodity: contact with the public is the product being automated | customer service representatives, telemarketers, order clerks, receptionists, switchboard and telephone operators, tellers, cashiers, counter and rental clerks, hotel desk clerks, reservation and ticket agents, bill collectors, new accounts clerks, interviewers, loan interviewers, computer user support specialists, concierges |

A grade is what the site adds for what no staged measure can see. It is not given where the survey and the licence share already read the ground: nurses, therapists, pharmacists and counsellors have no row and are carried by care and the licence; management analysts, fundraisers and public relations by the advisory index. Grade 0 switches every part of the premium off for the occupation, measured or not. Dealing with customers all day is not a moat when the interaction is the commodity.

**The floor.** `S` is never below 1/3: even the most trusted seat has work that is not the relationship. **Judgment.** It does not bind for any position in this snapshot; the lowest `S` is 0.35 (judges) and 0.36 (financial advisors).

**Groups.** A title that resolves only to a group takes the employment-weighted mean premium of its members, as it does for every other term. An occupation with no O*NET survey takes the mean care and advisory index of its broad occupation, minor group or major group, and no grade.

**What it does.** 243 of 867 occupations have a premium of five percent or more at mid level. Financial advisor: 70 to 25. Financial advisor trainee: 79 to 66. Account executive: 70 to 42. Attorney: 39 to 21; associate attorney 51 to 31. Registered nurse: 27 to 17. Family physician: 22 to 12. Mental health counselor: 13 to 7. Customer service representative, data entry clerk, junior copywriter, software engineer: unchanged or within a point.

**What would change it.** Evidence from outside benchmarks that clients take the substitute: advised assets moving to software-only accounts at the expense of human advisors and not of nobody; malpractice insurers or bar and medical boards admitting unsupervised software; states dropping the licence or the named signature for an act; employers of record shrinking licensed headcount while output holds. Any of these lowers the grade of the rows it touches, and the score moves the day the table is restaged. The reverse evidence, a public measure of what clients accept, would replace grades with a measurement and remove the mark.

**How much of a result is the house view.** Section 9 has the rows. With no editorial grades at all a financial advisor scores 64; with every grade one step lower, 38. The under-30 result is the grade, and is presented to the visitor as a view: the reason reads "Points off because the client is buying a person, house view", and its source is "The site's own view" with the date of the table.

### 3.10 What is still not in the position score

- Machines where the federal projection cites nothing: fast food counter work (kiosks) and taxi driving (driverless cars) have high machine ratings and no cited substitution, and stay at 6 and 5.
- A price or failure rate for any machine.
- Protection by contract, tenure or union, and personalities whose name is the product (performers, athletes, anchors): no row covers them.
- The engineer's stamp and the auditor's signature beyond what the licence share reads (ORS publishes none for engineers and architects; accountants are at 14.6%).

## 4. The modifiers

Each is a sum of signals in raw points, clamped to a cap, then scaled by

```
s(P) = P × (100 − P) / 2500         1 at P = 50, 0.36 at P = 10 or 90, 0 at the ends
```

A modifier says how likely the position's exposure is to be acted on here, for this person. It has nothing to act on when the position is not exposed and nothing to add when it is fully exposed, and the scaling keeps the score inside 0 to 100 without clipping. Two wage effects are not scaled: they come from re-running the cost test at a different wage and are capped in points directly.

Every weight in this section is **assumed**. Signs follow the evidence cited; sizes are judgment, held small enough that the three together cannot outvote the position. There is no outcome data at the level of a person, a company and a title to fit them to.

### 4.1 Company: at most ±10 scaled, ±3 for pay

| Signal | Raw points | Data | Needs a 0.9 identity match |
|---|---|---|---|
| Sector adoption | `4 × clamp(log2(sector AI use / national), ±1)` | Census BTOS share of firms using AI, by NAICS sector (national 24.1%) | no |
| Layoff notices | +1 if any workers on WARN notices in the last 12 months; +0.5 more if over 1.5 times the year before | state WARN notices | yes |
| Restructuring filing | +1 if an 8-K exit or disposal report in the last 12 months | SEC EDGAR | yes |
| Cuts filed with AI | +0.5 if any filing since 2023 cites workforce reduction alongside AI | SEC EDGAR full-text search | yes |
| (cuts together) | capped at 3 | | |
| Filing trend | `2 × clamp(−log2(FY2026 filings / mean of the three years before), ±1)` for this occupation at this company (base of 10 a year), else all occupations there (base of 20) | DOL labor condition applications | yes |
| Entry listings | −1 if it has new-graduate or intern listings open and the position is intern or entry | community listing repositories | yes |
| Open postings | −0.5 if its public board has postings in this occupation | Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee | yes |
| (hiring together) | clamped to ±3 | | |
| Pay | the position rescored at the local wage times (1 + premium), minus the score at the local wage; ±3 points, not scaled | what the company offers for the occupation against other employers in the same state, from LCA filings | yes |

### 4.2 Place: at most ±5 scaled, ±6 for the local wage

| Signal | Points | Data |
|---|---|---|
| Local wage | the position rescored at the wage for the metro area, else the state, minus the national score; ±6, not scaled | DOL wage levels for 530 areas, 447,681 cells |
| Local adoption | `2.5 × clamp(log2(local AI use / national), ±1)`, metro if published, else state | Census BTOS |
| Unemployment | `1 × clamp(change in the state rate over a year, in points, ±1)` | BLS LAUS |
| Postings | `0.75 × clamp(−change in state postings over a year / 10%, ±1)` | Indeed Hiring Lab |

A higher local wage raises the score: the same agent hour undercuts a more expensive person by more.

### 4.3 Person: at most ±10 scaled

| Signal | Raw points | Data |
|---|---|---|
| Field fit | `3 × clamp(1 − 2 × fit, ±1)`; fit is 0 to 1, 0.1 when the pair never occurs | share of the field's graduates working in the occupation and the lift over all graduates, ACS microdata 2024, with the NCES CIP to SOC crosswalk |
| Major | `1.5 × (2 × rank − 1)`, rank of the major's underemployment rate among 74 majors | New York Fed |
| Earnings | `1.5 × clamp(−log2(school-field median / national median for the field) / log2(1.5), ±1)`, one year after the degree, else four; without it `1 × (1 − 2 × school earnings rank)` | College Scorecard |
| GPA | `2 × clamp((3.3 − min(GPA, 4)) / 0.7, ±1)`; +0.5 when not given | the visitor |
| Experience | with `years`: `clamp(1.5 − years, −3, +1.5)`; else `clamp(1.5 − 0.9 × past roles at index employers − 0.45 × other past roles, −3, +1.5)` | the visitor |
| Credential | +1 per level below the occupation's typical entry education (at most +2); −0.5 per level above (at most −1) | BLS education requirements |

The experience term encodes the finding that entry-level workers in exposed occupations are the ones losing ground. It is a constant, not a measurement by occupation, for a reason given in section 13.

### 4.4 Standing: holding the job against getting it

**Judgment.** The book premium of 3.9 is priced into the position as if the person in the seat had earned it. A visitor who has not is given part of it back:

```
standing = open × (S at own × earned − S at own)        in points, never negative, not scaled
earned   = 0.5 + 0.5 × clamp(tenure / 5, 0, 1)
tenure   = years, else 0.9 × past roles at index employers + 0.45 × other past roles
```

`open` is the position score before the premium. Half of the book comes with the seat on the first day (the firm's name, the accounts handed over); the other half is earned over five years. Both numbers are judgment. The equivalence between past roles and years is the one the experience term already uses. Standing is added to the person part; it can at most restore half of the book discount, so the total never exceeds what the position would score with no book at all.

A financial advisor's position is 25. A visitor with no experience asking for that title scores 49 before the other modifiers (person +24); with two years, 39; with five or more, the position less the experience term. The trainee title is 66 as a position and 74 for the same visitor. An account executive: 42, and 58 without experience.

What would change it: registration counts by year of entry. If new advisor registrations hold while trainee programmes are cut, the seat share rises; if firms hand books to software-assisted juniors sooner, the five years shorten.

### 4.5 Total and rounding

`total = position + company + place + person`. If the modifiers would take it outside 0 to 100 they are scaled back together. `score = round(total)`. Each part is rounded; if the rounded parts do not sum to the score, the modifier with the largest rounding remainder absorbs the difference.

### 4.6 Mode: the job you have or the job you want

The request field `mode` is `want` (the default, and everything above) or `have`. The position, the company part and the place part are the same in both. The person part differs:

| | `want` | `have` |
|---|---|---|
| Field fit, major, earnings, GPA, credential | as in 4.3 | not used, whether sent or not |
| Experience | as in 4.3 | with `years` (time in the role) the same term; without, `−(0.9 × past roles at index employers + 0.45 × other)`, floor −3, never positive: unknown tenure is not read as none |
| Standing | `earned` from tenure, 0.5 with none | `earned` from `years`; without `years` the title is taken at its word and standing is 0 |

`school`, `degree`, `gpa` and `past` may be absent in `have` mode.

**Runway.** In `have` mode only, the response may carry `runway: { low, high }` in whole months.

```
runway = log2(L / 8 hours) × D / 30.44        low at D = 104.4 days, high at D = 158.0 days
```

`L` is the position's unit of work (3.3) and `D` the doubling time of the agent horizon. Reliability depends only on the ratio of the unit to the horizon, so this is exactly the time until an agent holds the position's unit of work as it holds one working day today, if the horizon keeps doubling. One working day is the mark because that is what the top tiers are made of: of the 117 positions scoring 75 or more, 115 have a unit of a day or less (the two others are mid-level computer programmers and senior desktop publishers, at a week). A week is 2.3 doublings from a day: 8 to 12 months. A month: 15 to 23. A quarter: 21 to 31.

- `D` and its interval: METR, published point estimate 128.7 days and 95% interval 104.4 to 158.0. **Measured.** The range quoted is that interval and nothing else: it does not carry the uncertainty in today's horizon, which shifts no date here because the definition is relative to today.
- The unit of work: **assumed** (3.3). One step on the ladder moves the runway by 6 to 12 months.
- That the trend continues for the length of the runway: **assumed**, the same assumption as the extrapolation of 3.4, for longer.
- The mark of one day: **derived** from this snapshot's top tiers.

The engine quotes a runway only where it can stand behind what the end of it means: the position rescored with a one-day unit must reach 60 (Medium Well). The threshold is **assumed**. So:

- unit longer than a day and the rescored position at 60 or more: the range. A mid-level software engineer or marketing associate, 8 to 12 months; a staff engineer, 21 to 31.
- unit of a day or less and the position at 60 or more: `{ low: 0, high: 0 }`. The clock has run out; a customer service representative, a financial advisor trainee.
- anything else: no field. A plumber, a nurse, an established advisor, an attorney, a cashier and a paralegal are quoted nothing: what holds or threatens those seats is not on this clock.

The runway is not a forecast of a layoff date. It is the date on the measured trend at which the reliability argument that put today's top tiers where they are applies to this position.

## 5. Reasons

`reasons.ts`. Every response carries 4 to 6 reasons: `{ value, label, detail, source }`.

- Each is built from a figure the score used. There are 31 kinds in five groups, and a kind never repeats in a response.
- Selection: the strongest position reason, the strongest cost reason, then the strongest reason from whichever of company, place or person moved this score most (if it has any); then by weight up to a seeded target of 4 to 6, at most three position reasons and two from each other group. A reason's weight grows with how far its figure is from ordinary.
- Wording has two to four variants per kind, picked by a seed from the request, so two visitors with the same position do not read the same sentences and the same request always reads the same.
- `source` is the dataset and the date of the data, taken from the staged table's manifest at compile time. A visitor's own entry is sourced as "Your entry".
- A fact about a named company is offered only at an identity confidence of 0.9 or better.
- The test suite checks, for every chosen reason over thousands of requests, that each figure equals a table cell, a model parameter, a value of the computed score or the visitor's input, and that every number printed in the text has such a fact behind it.

| Group | Kinds |
|---|---|
| position | `exposure` share of the working week rated doable (or not); `task` the largest exposed task and its share; `physical` share of the week that is physical; `rank` percentile among 867 occupations on the consensus; `observed` share of the work AI is observed doing; `shield` percentile on the complementarity index; `outlook` the ten-year projection, with the analysts' stated reason when BLS gives one; `premium` the human premium (below); `machines` the share of the week a machine is rated to do, with the BLS analysts' sentence quoted |
| cost | `ratio` the wage against the cost of an agent hour; `odds` the chance an agent finishes the unit of work; `clock` the date the unit of work fits the horizon on trend, or the last measured horizon; `price` the fall in price for the same capability over a year |
| company | `adoption`, `notices`, `filings`, `exits`, `pay`, `trend`, `listings`, `openings` |
| place | `wage`, `local`, `jobless`, `postings` |
| person | `fit`, `major`, `earnings`, `gpa`, `experience`, `standing` |

A reason for a judgment term says that it is one. `premium` has six forms: where an editorial row applies to someone holding the seat, the value is the points removed, the label ends "house view", the detail is the row's own sentence and a second one saying it is a view; for an entry-level or intern title in a book occupation the value is the share of the premium the seat carries (25% or 0%) and the detail says the seat below the relationship is the part being automated; for a commodity row the value is 0 and the detail says why contact with the public earns nothing here; where only the survey or the licence applies, the value is the real measure (the ORS licence share, or the O*NET importance out of 5) and the detail says the weight on it is the site's view. `standing` shows the points added back and says whose they are. The source of each is "The site's own view" with the date of the editorial table, beside the survey it rests on. No judgment reason shows a figure that is not a table cell, a parameter or a value of this score.

In `have` mode the applicant kinds (`fit`, `major`, `earnings`, `gpa`) are not offered, the experience and place lines are written for someone employed, and when a runway is quoted the `clock` reason carries it with the two ends of the doubling interval.

The verdict line and the locked headings still come from `content/verdicts.json` and `content/reasons.json`, and are written for an applicant. In `have` mode the API layer replaces both from `content/have.json` (`src/server/have.ts`); the engine's reasons are served as they are.

## 6. Where positions land

Position scores of the 3,993 index titles, nationally. "Before" is the same snapshot, with the same title resolution, and the human premium and the machine term switched off (`scripts/engine/moves.mjs --same`), so the columns differ by the model alone.

| Tier | Range | Before | Share | Now | Share |
|---|---|---|---|---|---|
| Raw | 0-14 | 587 | 14.7% | 667 | 16.7% |
| Rare | 15-29 | 743 | 18.6% | 933 | 23.4% |
| Medium Rare | 30-44 | 841 | 21.1% | 744 | 18.6% |
| Medium | 45-59 | 794 | 19.9% | 831 | 20.8% |
| Medium Well | 60-74 | 916 | 22.9% | 708 | 17.7% |
| Well Done | 75-89 | 102 | 2.6% | 100 | 2.5% |
| Charred | 90-100 | 10 | 0.3% | 10 | 0.3% |

Median 38.1 (39.4 before); tenth percentile 9.5, ninetieth 65.0. 1,996 titles moved half a point or more, 330 by more than ten; the mean move is 2.9 points. Final scores over 100,000 mixed requests, with modifiers: 16.7%, 21.6%, 17.0%, 17.7%, 21.9%, 4.8%, 0.3%; median 40 (43 before).

The top two tiers are unchanged: a score above 75 needs near-total exposure and a short unit of work, and nothing in those tiers is a seat a client chose a person for. What moved is Medium Well, which lost a fifth of its titles: the sales, legal, advisory and consulting titles that sat at 60 to 72 on exposure alone.

By seniority (median, before in brackets): intern 67.2 (67.3), entry 59.6 (60.3), mid 42.2 (47.8), senior 40.1 (45.3), lead 25.3 (26.6), executive 12.3 (13.6). By family (weighted mean, before in brackets): software 61.0 (61.2), IT 56.5 (57.0), data 56.0 (56.2), product 54.8 (55.0), finance 53.7 (58.0), accounting 53.1 (54.3), marketing 51.8 (53.8), creative 46.2 (46.3), sales 43.3 (56.5), HR 42.5 (44.7), operations 42.0 (43.1), consulting 39.4 (44.1), engineering 38.8 (39.3), government 38.0 (41.4), legal 36.5 (45.6), science 23.5 (23.8), education 22.9 (28.3), service 22.3 (22.1), healthcare 16.2 (22.1), trades 6.8 (6.5).

The five named positions: plumber 3.2, registered nurse 17.1, staff software engineer 34.9, paralegal 57.2, junior copywriter 81.5.

The twenty largest falls, one line per position, as the tool prints them. "Seat" and "book" are the two channels of 3.9; a group mean is a title scored at its occupation group.

| Position (occupation, seniority, index titles) | Before | Now | Terms behind the move |
|---|---|---|---|
| Financial Advisor (13-2052, mid, 6 titles) | 70.4 | 25.5 | book 64% at 100% ownership (advisory index 0.38, grade 3 money) |
| Account Executive (41-3091, mid, 40 titles) | 70.4 | 42.2 | book 40% at 100% ownership (grade 2 relationship) |
| Senior Account Executive (41-3091, senior, 8 titles) | 64.5 | 38.7 | book 40% at 100% ownership (grade 2 relationship) |
| Real Estate Agent (41-9022, mid) | 55.1 | 31.4 | book 43% at 100% ownership (advisory index 0.20, grade 2 money) |
| Sales Team Lead (41-3091, lead, 4 titles) | 57.1 | 34.3 | book 40% at 100% ownership (grade 2 relationship) |
| Judge (23-1023, mid) | 32.3 | 11.4 | seat 65% (licence 60%, grade 3 liberty) |
| Insurance Sales Agent (41-3021, mid) | 50.4 | 30.2 | book 40% at 100% ownership (grade 2 money) |
| Territory Sales Representative (41-4011, mid, 6 titles) | 50.1 | 30.0 | book 40% at 100% ownership (grade 2 relationship) |
| Associate Attorney (23-1011, entry, 3 titles) | 50.6 | 31.1 | seat 36% (licence 100%, grade 1 liberty); book 17% at 25% ownership (advisory index 0.66) |
| Attorney (23-1011, mid, 66 titles) | 39.2 | 21.0 | seat 36% (licence 100%, grade 1 liberty); book 17% at 100% ownership (advisory index 0.66) |
| Attorney Advisor (23-1000, mid, 2 titles) | 39.0 | 20.9 | seat 37% (group mean); book 15% at 100% ownership (advisory index 0.61) |
| Middle School Teacher (25-2022, mid) | 39.1 | 21.1 | seat 46% (care 4.3 of 5, licence 95%, grade 1 children) |
| High School Teacher (25-2031, mid, 13 titles) | 41.7 | 24.1 | seat 42% (care 4.0 of 5, licence 98%, grade 1 children) |
| Administrative Law Judge (23-1021, mid, 2 titles) | 37.1 | 19.6 | seat 47% (licence 60%, grade 2 liberty) |
| Psychiatrist (29-1223, mid) | 32.6 | 15.5 | seat 45% (care 4.7 of 5, licence 71%, grade 1 health); book 13% at 100% ownership (advisory index 0.54) |
| Mediator (23-1022, mid, 3 titles) | 35.1 | 18.6 | seat 47% (licence 60%, grade 2 liberty) |
| Contracts Manager (23-0000, mid, 2 titles) | 51.5 | 35.2 | seat 24% (group mean); book 10% at 100% ownership (advisory index 0.40) |
| Genetic Counselor (29-9092, mid) | 37.4 | 22.1 | seat 31% (care 4.8 of 5, licence 71%); book 14% at 100% ownership (advisory index 0.55) |
| Neurologist (29-1217, mid) | 26.2 | 11.5 | seat 45% (care 4.8 of 5, licence 71%, grade 1 health); book 20% at 100% ownership (advisory index 0.79) |
| Technology Sales Representative (41-4000, mid, 2 titles) | 59.4 | 45.2 | book 24% at 100% ownership (group mean) |

The line for health information technologists that an earlier run put here (group licence share and group care) is the weakest use of the term; see section 13.

The twenty largest rises are all the machine term:

| Position (occupation, seniority, index titles) | Before | Now | Terms behind the move |
|---|---|---|---|
| Head Teller (43-3071, lead) | 23.9 | 51.8 | machines: 37% of the week rated machine work, substitution cited for 96% of jobs; commodity contact: no premium |
| Bank Teller (43-3071, mid, 2 titles) | 31.8 | 59.7 | machines: 37% of the week rated machine work, substitution cited for 96% of jobs; commodity contact: no premium |
| Slot Attendant (41-2012, mid) | 15.8 | 40.8 | machines: 46% of the week rated machine work, substitution cited for 100% of jobs |
| Meter Reader (43-5041, mid) | 9.1 | 29.6 | machines: 56% of the week rated machine work, substitution cited for 100% of jobs |
| Mail Clerk (43-9051, mid) | 5.6 | 24.8 | machines: 34% of the week rated machine work, substitution cited for 100% of jobs |
| Rancher (45-2093, mid) | 2.3 | 21.3 | machines: 43% of the week rated machine work, substitution cited for 100% of jobs |
| Cashier (41-2011, mid, 4 titles) | 16.1 | 34.7 | machines: 33% of the week rated machine work, substitution cited for 100% of jobs; commodity contact: no premium |
| Farmworker (45-2092, mid) | 2.4 | 20.0 | machines: 39% of the week rated machine work, substitution cited for 100% of jobs |
| Groundman (45-0000, mid) | 3.5 | 16.5 | machines (group mean) |
| Forklift Operator (53-7051, mid) | 0.0 | 12.4 | machines: 65% of the week rated machine work, substitution cited for 36% of jobs |
| Machine Operator (51-9199, mid, 2 titles) | 1.6 | 11.8 | machines (group mean) |
| Valet Attendant (53-6021, mid, 2 titles) | 6.0 | 15.4 | machines: 34% of the week rated machine work, substitution cited for 54% of jobs |
| Videographer (27-4031, mid, 3 titles) | 15.7 | 24.1 | machines: 18% of the week rated machine work, substitution cited for 100% of jobs; seat 3% (care 3.6 of 5) |
| Loader Operator (47-5044, mid) | 1.9 | 9.9 | machines: 34% of the week rated machine work, substitution cited for 61% of jobs |
| Warehouse Associate (53-7062, mid, 7 titles) | 2.2 | 9.4 | machines: 49% of the week rated machine work, substitution cited for 25% of jobs |
| Pumper (53-7000, mid) | 3.1 | 9.1 | machines (group mean) |
| Robotics Technician (17-3024, mid, 2 titles) | 12.6 | 17.9 | machines: 14% of the week rated machine work, substitution cited for 100% of jobs |
| Shipfitter (51-4192, mid) | 12.9 | 18.1 | machines: 25% of the week rated machine work, substitution cited for 48% of jobs |
| Stock Associate (53-7065, mid, 3 titles) | 5.6 | 9.5 | machines: 34% of the week rated machine work, substitution cited for 19% of jobs |
| Reservations Agent (43-4181, mid, 3 titles) | 72.1 | 74.8 | machines: 8% of the week rated machine work, substitution cited for 64% of jobs; commodity contact: no premium |

## 7. Sanity cases

`src/engine/test/sanity.json`: 90 positions with an expected range and a reason, and 20 orderings, written before any scoring code existed.

- 59 of 90 landed inside the range first written. 17 of 20 orderings held. (For the first release; the second set is below.)
- The other 31 were examined one by one. No weight was changed to make a case pass. Each now carries a revised range and a finding saying whether the expectation or the data was at fault; the original ranges stay in the file and the test reports both counts.

**The expectation was wrong (20 cases).**
- Twelve hands-on jobs (plumber, welder, auto technician, lineman, laborer, roofer, veterinarian, barista, line cook, janitor, security guard, practical nurse) were given a floor of 2 to 8 points for the paperwork around the job. The task list leaves almost nothing exposed. They score 0 to 8.
- Cashier (16, expected 22 or more) and bank teller (32, expected 50 or more): the expectation was self-checkout and cash machines, which are not language models and are not in the score.
- Chief executive (7, expected 15 or more) and marketing manager (30, expected 36 or more): the expectation anchored on task exposure and ignored that the unit of work at those levels is two years and a quarter.
- Pharmacist, architect, mental health counselor: a point or two under, for Job Zone 5 units or strong projected growth.
- Customer service representative (97, expected at most 96): the ceiling was timid.

**The data cannot see what the expectation relied on (6 cases).**
- Bookkeeper (57, expected 68 or more): the 2023 human raters marked half the task list unexposed, and the federal list still has adding machines on it.
- Translator (63, expected 72 or more): the occupation code joins translators with interpreters, who work in person.
- Proofreader (71, expected 78 or more): O*NET puts proofreaders in Job Zone 4, so the unit is a week.
- Junior data analyst (70, expected 72 or more): the index maps data analysts to data scientists, projected to grow 34.6%.
- Account executive (70, expected at most 70) and financial advisor (70, expected at most 66): every task is rated exposed and usage is at the top. Relationship selling and client trust are in no measure, so the score cannot credit them. These two are probably too high.

**Within a point or two (5 cases):** technical writer, paralegal, financial analyst, editor, management consultant.

**Orderings that fail, all three for data reasons:** bookkeeper below accountant (the rating problem above); administrative assistant below executive assistant (a third of the secretary task list is mail, visitors and office machines); data analyst equal to data scientist (one occupation code).

**The second set (2026-12-01).** Before the human premium, the machine term, the mode and the runway were coded, the file was extended with what they were for: ten existing cases given a new range and a dated finding (the financial advisor under 30 on the owner's view; account executive, attorney, real estate agent; physician, counselor and the two teachers, which must not rise; cashier and teller, which must), fifteen new positions, nine orderings, and fourteen cases under `modes` that fix a final score and a runway for a visitor who holds or wants a position. The displaced ranges are kept under `earlier`.

- All ten restated cases and fourteen of the fifteen new positions landed inside the range written; eight of nine orderings held; all fourteen mode cases held as written, runway included.
- The one miss was resolution, not the model: the role index filed "Sales Development Representative" under the same occupation and seniority as an account executive, so both scored 42. The finding said so. With the seniority rules of section 2.2 as they now stand the title reads as entry level, scores 63 inside the range first written, and the ordering holds; the wider range and the finding stay in the file in case that mapping is reverted.
- Four older cases left their range and were examined one by one; no weight was changed. Physical therapist (5.3, floor of 6): the expectation wrong in the way the first floors were. Pharmacist (17.4, floor of 22): the house view contradicts the earlier expectation, which read verification as plain exposure; a named pharmacist must verify by law and the licence share is over 99.5%. Management consultant (38.2, floor of 40): the earlier finding named client trust as the part the model could not see; the survey reads it and takes a fifth off. Recruiter (49.8, floor of 50): within a point.
- Overall: 73 of 105 positions inside the range first written, 105 inside the current range; 26 of 29 orderings hold and the three that do not are the data findings above.

## 8. A check against outcomes

The one public outcome series by occupation is the Current Population Survey count of employed workers under 25, 2022 against 2025. Across the 474 occupations with a reliable cell, the gap between under-25 growth and total growth has a correlation of 0.005 with the exposure term. Weighted by employment the direction is the expected one (−5.4 points in occupations with exposure of 0.5 or more, +2.2 where it is under 0.2), but the medians point the other way and the spread between occupations is tens of points. The survey is too small to say anything at this grain.

So the score is not validated against outcomes. It is a structural estimate: capability, reliability, cost, each from the best public measurement there is. The series is staged and is not used in the score or shown as a reason, because showing it only where it agrees would be picking.

## 9. Sensitivity

Each row changes one thing and rescores the 3,993 index titles.

| Change | Median | Mean move | Largest move | Plumber, nurse, staff engineer, paralegal, junior copywriter; financial advisor, advisor trainee, cashier |
|---|---|---|---|---|
| as published | 38.1 | | | 3, 17, 35, 57, 81; 25, 66, 35 |
| reliability today only, no window | 24.3 | 12.2 | −30.8 | 3, 12, 10, 50, 71; 17, 58, 35 |
| window of one year | 33.0 | 5.2 | −15.9 | 3, 15, 21, 55, 78; 23, 64, 35 |
| window of three years | 42.3 | 3.5 | +13.5 | 3, 18, 46, 59, 84; 27, 67, 35 |
| unit of work one step longer | 29.1 | 8.7 | −19.0 | 3, 13, 18, 50, 71; 20, 58, 33 |
| unit of work one step shorter | 43.7 | 6.1 | +17.9 | 4, 19, 49, 63, 89; 29, 70, 35 |
| no extrapolation past the last measurement | 29.9 | 7.7 | −18.6 | 3, 14, 19, 52, 74; 20, 61, 35 |
| horizon halved | 34.1 | 4.0 | −10.0 | 3, 15, 26, 55, 78; 23, 64, 35 |
| horizon doubled | 41.3 | 3.4 | +10.2 | 3, 18, 44, 60, 85; 27, 68, 35 |
| doubling time of 200 days from here | 34.8 | 3.5 | −11.3 | 3, 16, 25, 56, 79; 24, 65, 35 |
| no complementarity discount | 42.7 | 3.6 | +10.2 | 3, 19, 37, 61, 87; 28, 72, 36 |
| exposure floor 0.3 | 33.9 | 3.3 | −8.9 | 2, 14, 33, 51, 78; 24, 63, 33 |
| exposure floor 0.7 | 41.4 | 3.3 | +8.9 | 4, 20, 37, 63, 85; 27, 69, 36 |
| token use or prices times four | 33.6 | 4.1 | −12.0 | 3, 15, 28, 56, 80; 22, 64, 35 |
| token use or prices divided by four | 39.6 | 1.5 | +6.3 | 3, 18, 36, 60, 86; 26, 68, 35 |
| no cost test | 39.7 | 1.6 | +7.1 | 3, 18, 37, 61, 86; 26, 68, 35 |
| wages halved | 35.6 | 2.0 | −6.3 | 3, 16, 32, 57, 81; 24, 64, 35 |
| no outlook term | 40.1 | 2.6 | +13.2 | 3, 18, 39, 57, 81; 26, 67, 33 |
| no human premium | 39.7 | 2.7 | +44.9 | 3, 27, 35, 58, 81; 70, 79, 35 |
| human premium at half strength | 38.8 | 1.2 | +16.9 | 3, 21, 35, 58, 81; 42, 71, 35 |
| human premium at one and a half strength | 35.6 | 1.0 | −9.5 | 3, 14, 35, 57, 81; 23, 63, 35 |
| no editorial grades, survey and licence only | 38.2 | 0.8 | +38.2 | 3, 17, 35, 57, 81; 64, 77, 35 |
| every editorial grade one step lower | 38.2 | 0.2 | +14.1 | 3, 17, 35, 57, 81; 38, 70, 35 |
| every editorial grade one step higher | 36.8 | 0.5 | −14.1 | 3, 17, 35, 57, 81; 25, 66, 35 |
| an entry-level seat carries half the book | 38.1 | 0.0 | −12.6 | 3, 17, 35, 57, 81; 25, 54, 35 |
| no machine term | 38.1 | 0.1 | −27.9 | 3, 17, 35, 57, 81; 25, 66, 16 |
| machines counted wherever rated, cited or not | 38.2 | 1.3 | +32.5 | 8, 17, 35, 57, 81; 25, 66, 35 |
| machines at full rating, no deployed-systems weight | 38.2 | 0.1 | +41.1 | 3, 17, 35, 57, 81; 25, 66, 52 |

`scripts/engine/sensitivity.mjs` prints this table from any snapshot. "Half strength" raises every pass-through to its square root; at one and a half strength the floor of 1/3 binds for the financial advisor.

Four things follow. The reliability terms (window, unit of work, extrapolation) still carry most of the uncertainty across the index and all of them are assumptions layered on one measurement series. The plumber, the paralegal and the copywriter hold their places under every row. The staff engineer does not: under no window, a longer unit or no extrapolation the position drops below the nurse. And the new terms are narrow and deep: they move the median by two points and single positions by up to 45, and the financial advisor's 25 is 39 points of editorial grade. That number is an opinion with a table behind it, and the table is where to argue with it.

## 10. What would change each term

| Term | Would change it |
|---|---|
| `x` | A task rating exercise newer than March 2023 covering the full O*NET list with current multimodal, tool-using models. It would replace the Eloundou labels outright. |
| time shares | A time-use survey by task. The current shares are a model's estimates. |
| consensus floor 0.5 | A second independent task-level rating. Agreement would argue for a higher floor; disagreement for a lower one. |
| `θ` discount | Evidence that occupations with high complementarity are being automated at the same rate as others. The term would go. |
| unit of work | Measurements of how long people at each level actually work between reviews, by occupation. The ladder is a guess at that. |
| `H`, `D`, `β` | Any new horizon measurement. A model measured below the trend lowers every score the day it is staged (the engine records the move and attributes it). A suite that covers non-software knowledge work would replace the domain assumption; GDPval, the Remote Labor Index and APEX-Agents are staged as checks and are not yet usable as a horizon. |
| extrapolation | METR or a successor resuming measurement. Then the measured value is used and the extrapolated share shrinks to the gap since the last release. |
| window | Nothing in data. It is a statement about what the visitor is asking: two years is the time a student takes to reach the job and settle in it. |
| `K` | Measured cost of agent deployments on non-software work, including integration and supervision. List price times tokens is a floor on cost, so `K` is generous. |
| outlook | A BLS projection round that states its AI adjustments per occupation. Then the double counting could be removed exactly. |
| machine term `Q` | Installed-base counts by industry (kiosks, cash recyclers, guided vehicles) or a price per machine hour. Either would replace the citation count and let the term have a cost test. A projection round that cites driverless vehicles for trucking or taxis moves those occupations the day it is staged. |
| human premium `S` | See 3.9: evidence from outside benchmarks that clients accept the substitute, or a public measure of what they accept. A change is an edit to one row of the editorial table and a restage. |
| standing | Counts of new entrants by occupation and year (registrations, bar admissions) set against trainee hiring. |
| runway | Any new horizon measurement moves `D` and its interval. A measurement of how long people at each level work between reviews would replace the ladder the runway is read from. |
| modifier weights | Any dataset linking a person, employer and title to an outcome. Until then they stay small. |
| experience term | Payroll-grade employment counts by occupation and age that are public. If they show no relation to exposure, the term goes. |

## 11. Live tables and endpoints

`live.ts`. Three journaled tables under `data/engine/store/live/`.

- **served**: every score served, as `(time, SOC, seniority, company key or empty, state or empty, score, four parts)`. Nothing else: no name, school, degree, GPA, past entry, location text or address. Kept as a count and sum per day and position for 400 days and a ring of the last 2,048.
- **daily**: one position score per day for each of the 5,202 positions (867 occupations at six levels), 400 days, recorded at boot, at each swap and at each change of UTC day.
- **capability**: the model parameters of every snapshot the service has loaded (horizon, doubling time, tier prices, token use). Between any two consecutive entries the engine can recompute a position one change at a time and say how many points each change was worth.

`GET /api/top`: the most cooked positions of the day, from the mean score served today, or from the snapshot's own ranking while nothing has been served. `GET /api/position`: one position's score, its change over 7 and 30 days from the daily table, its history, how often it was served, and the attributed moves. Shapes are in `docs/CONTRACT.md` section 5.

Because the trend is extrapolated to the snapshot date, a position's score rises slightly with every day's refresh even if nothing else changes. That drift is real output of the model and shows up in `moves` as `date on the trend line`.

## 12. Store, compiler, refresh

**Store** (`src/engine/store/`), the tape design of the trading engine. A table is typed-array columns, string pools and open-addressing hash indexes keyed by two 32-bit hashes, in one file: a 64-byte header (magic, format version, row count, schema version, journal sequence covered, CRC-32 of the rest), a directory, and 8-byte-aligned sections that are viewed in place after one read. Files are written to a temporary name, synced and renamed. A live table is a snapshot plus an append-only journal of JSON lines with sequence numbers, flushed within a second; boot loads the snapshot and replays the journal past its sequence, skipping torn lines; a snapshot that fails its checksum is set aside and the journal alone rebuilds the state. Format version 1 files still open.

**Reference set.** `scripts/engine/compile.mjs` reads 71 staged tables, checks each against its manifest (header, row count, field count; a wage above $600 an hour, a complementarity floor out of range, a premium outside 0 to 1, a machine share that with the model share exceeds the working week, or an editorial table with fewer than 20 graded rows fails the build), and writes 22 tables, 42.2 MB, to `data/engine/store/ref-<date>-<digest>/`. The digest is of the table checksums, so the same stage compiles to the same id, byte for byte. Publishing is one atomic rename of `CURRENT`. The running service polls it every two seconds, opens the new set, verifies checksums, and swaps; tables whose checksum did not change are kept in memory and not read again.

**Gate.** `scripts/engine/gate.mjs` compiles without publishing and judges the candidate: every position inside 0 to 100; no more than 5 of the 90 sanity cases outside their range; the five named positions in order; no tier holding over 45% of index titles; and, against the live set, a mean move of at most 4 points with at most 5% of positions moving more than 10. It prints the largest moves. A candidate that fails stays unpublished until someone reruns with `--force`.

**Refresh.** `scripts/ingest/refresh.sh [all|daily|engine]` runs the chain under a lock: site index, occupation stage, entities stage (each fetches, stages and checks), gate, publish, rewrite of the engine section of `docs/SOURCES.md`, and a check that the service picked the set up. `daily` restages only what moves within a week; `--offline` restages from the cache; `--fresh` downloads the occupation stage's cached annual files again. No timer is installed.

## 13. What is weak, assumed or missing

In order of how much it matters to the number a visitor sees.

1. **Reliability rests on one frozen measurement series, extrapolated and generalized.** The horizon was last measured on a model released 2026-04-07, with an interval of 8.5 to 55 hours around 17.4; METR has stopped updating; the engine carries it 237 days forward on the trend (to 62 hours) and applies a software benchmark to all non-physical work. Dropping only the extrapolation lowers the index median from 39.8 to 30.9.
2. **The two-year window is a choice.** Scoring today's reliability alone lowers the median to 25.5 and moves the average title 13 points.
3. **The unit-of-work ladder is a guess.** It is what separates an intern from an executive and one step either way moves the average title 6 to 9 points. Occupations O*NET files in a low job zone (sales representatives of services) get a single-task unit at mid level. That was blamed for the account executive's 70; it is not the cause (a week-long unit would have given 60) and the ladder was left alone. The runway of 4.6 is read straight off it, so a wrong step is 6 to 12 months of runway.
4. **Task ratings are from March 2023 and time shares are a model's estimate.** The bookkeeper finding is this problem. A current rating would raise clerical and analytical occupations and might lower some others.
5. **Machines are scored only where the federal projection cites them, and without a price.** Fast food counter work and taxi driving are rated largely machine-doable and stay at 6 and 5 because no BLS factor cites substitution there. The deployed share of cited systems is a citation count from a model's web search, not an installed base. Where a factor names one machine (side-loading refuse trucks), the term still counts every machine-rated task of the occupation, weighted by the deployed share.
6. **The human premium is an opinion.** It is marked as one, tabled, and shown to visitors as the site's view, but a third of the index moves on it and the financial advisor's score is mostly the grade (section 9). The measured half is noisy: the advisory index gives editors, tutors, training specialists and public relations titles a discount of a tenth to a fifth on survey answers alone; the CPS group licence share gives health information technologists the protection of a clinician. Grades are per occupation, and occupation codes lump: the securities row covers brokers and traders, and the services sales row covers every title the index files there.
7. **The score is not validated against outcomes** (section 8). No public data can do it yet.
8. **Modifier weights are judgment.** Bounded (company ±13, place ±11, person ±10 at most, far less in practice), signed by evidence, sized by hand.
9. **Occupation codes lump jobs together.** Data analysts with data scientists (O*NET puts both, and business intelligence analysts, under 15-2051), translators with interpreters (one SOC code, 27-3091), product managers under "computer occupations, all other" (O*NET 15-1299.09, IT project managers; O*NET also lists the title under marketing managers, 11-2021, which fits consumer product management better and technical product management worse). No better existing six-digit code fits any of the three, so they stay. A real split would need an O*NET-SOC eight-digit row (15-2051.01, 15-1299.09) or a new position row with its own task list, exposure and wage; OEWS publishes wages only at six digits, so the wage would be the parent's, assumed. 412 of 3,993 index titles (1,547 of 15,308 names) are scored at a group because their mapping confidence is under 0.3, down from 702 (2,573): 274 rest on split filing evidence for the whole title, 117 on n-grams, 12 on a suffix, and 9 are set by hand to the group because the title names no single occupation (professor, assistant, associate and adjunct professor, lecturer, college instructor: postsecondary teachers). 299 of the 412 go to their minor group. The drop comes from the rebuilt resolver tables and calibration (most of it) and from 33 hand overrides; a title that moved was checked only where it is in the hand review (`titles/spotcheck`: none of the reviewed titles is now wrong, 23 were before).
10. **Typed titles resolve to the right occupation about a third of the time** on hard held-out titles (top occupation right 31.5% on both the tuning and the held-back slice, from 27%), and when the engine names an occupation it is right about half the time on the tuning slice (50.8%) but 41.8% on the held-back slice; 17.6% to 21.5% fall back to all occupations, down from over a third. Seniority ladders (SDR against account executive, associate advisor, law firm associates, faculty ranks) are read by hand-written rules, not measured. A role typed with its employer ("Professor at Florida Gulf Coast University") is read as one title and lands on a wrong group; the employer belongs in the company field.
11. **The cost test is generous and nearly inert.** List prices and token counts from software tasks, no integration or supervision cost. It moves the average title 1.8 points.
12. **Company facts are partial.** Labor condition filings cover visa hiring only and lean toward large technology and finance employers; WARN covers layoffs large enough to require notice; the job board snapshot is the first, so it has no trend; the EDGAR counts are keyword matches in filings, not verified events; adoption is the sector's, never the company's own. An employer recognised outside the site index (a college, hospital, school district or agency) carries only the sector and industry of its kind, so every university moves a score the same way, and a name read only by its shape ("Bright Smile Dental" as health care) is an assumption about what the words mean.
13. **The outlook term partly double counts** exposure BLS already built into its projections.
14. **Scores drift upward daily** by construction of the extrapolation, a few hundredths of a point a day for most positions.
15. **Person signals are coarse.** GPA and count of past roles are self-reported; field fit is at the level of ACS degree fields; school earnings stand in for everything a school is. Standing reads `years` as years toward a book, though the request does not say the years were in this occupation; the form does not send `years` in the applicant flow, so there every visitor is scored with whatever their past roles imply.
17. **Holding and getting are split by the title alone.** The premium is whole at mid level and a quarter at entry, so a title that carries no marker is read as the seat with the clients, and a wrong seniority is now worth up to 40 points. "Client associate" is an alias of financial advisor in the site's role index and still scores as an advisor with a book (25) when it is the support seat.
18. **The runway is a trend line, not a forecast.** It quotes the published interval of the doubling time and nothing else, on an assumed ladder, for as long as three years ahead of a series that stopped being measured in 2026. It says when the reliability argument reaches the position, not when anyone acts on it.
16. **Several federal sources are read through the Wayback Machine** because the publishers block unattended clients; a capture can lag the publisher by weeks. Dates shown to visitors are the dates of the data, not of the capture.

## 14. Tests and benchmarks

`scripts/engine/test.sh` runs 60 tests with `node --test`, no dependencies beyond the TypeScript already installed. Set `JHC_STORE` to run them, the calibration, the benchmark, `moves.mjs` and `sensitivity.mjs` against a store other than the live one.

- Store (18): round trip of every column type, alignment, checksum and truncation, a version 1 snapshot, atomic replace, journal ordering and flush within a second, torn and garbage lines, roll and done, a process killed mid-snapshot and mid-append (a child process is killed at random points and the reload must account for every row), publish and prune of reference sets.
- Resolver (10): the 1,585 reference vectors; held-out accuracy as staged; the named-level hit rate and score error of section 2.1; every index title and alias; companies, schools, degrees, places; a typed name that is only the leading words of an indexed company gets its sector and no company fact; empty names and `have` mode never throw.
- Model (15): the closed-form window against numeric integration; determinism across engines; every position inside 0 to 100; monotone in seniority (never rises by more than 0.75 between levels, the wage effect), in unit length, in wage, exposure, consensus, horizon, doubling time and price; the sanity cases; parts whole, bounded and summing to the score, with standing never restoring more than half the book; position identical across companies and places; the premium never raising a score, never held by an intern as a licence, and zero for every commodity row; a visitor without the years scored as an applicant and the years giving the premium back; the machine term inside the working week and independent of seniority, a cashier above a professor and a teller above a cashier; the fourteen mode cases with their runways, the person part in `have` mode blind to GPA and degree, a request with no school or degree accepted, and 95% of top-tier positions on a unit of a day or less.
- Reasons (6): 4 to 6, distinct kinds, the three required groups, every one of the 31 kinds chosen at least once; every figure traceable; named-company facts only at 0.9; variation between visitors; in `have` mode no applicant kind and no applicant wording over 1,500 requests, every figure traceable, and the runway carried by a reason whenever one is quoted.
- Engine (7): journal within a second and nothing identifying in it; top and position; daily history and the 7-day change; a price cut and a new horizon moving a score with the moves attributed and summing to the change; restart and replay; 20,000 hostile requests without a throw.
- Compiler (4): CSV edge cases; manifest validation; two compiles identical byte for byte; the gate passing a sound set and holding back a broken one.

`scripts/engine/bench.mjs`, 100,000 mixed requests on this box:

| | |
|---|---|
| Engine open | 38.5 ms median, 48 ms first; 70 to 90 ms inside the service with the live tables |
| Memory | 43 MB resident for one open, 38 MB of it typed arrays |
| Score, request object to response object | p50 26.7 µs, p99 91.6 µs, p99.9 475 µs, max 1.18 ms |
| With the JSON body | p50 43.8 µs, p99 126.5 µs |
| Throughput | 29,956 scores a second on one core |
| The same on 2026-12-01 with the human premium, the machine term, mode, runway and the resolver of section 2, other work running on the box | open 42.2 ms median; p50 33.2 µs, p99 188.5 µs (index titles 76.5, typed titles 300.1), p99.9 517 µs; 22,832 scores a second. The first release measured the same hour: p50 26.4 µs, p99 93.5 µs. With the new terms and the old resolver: p50 34.1 µs, p99 117.0 µs |
| HTTP round trip, `POST /api/score`, one connection | p50 0.28 ms, p99 0.70 ms, p99.9 1.44 ms |
| HTTP, 16 connections | 5,187 requests a second, p99 7.0 ms (queueing on one core) |
| HTTP, `GET /api/top` and `/api/position`, live service | p50 0.23 ms, p99 0.56 ms |

The p99.9 is young-generation garbage collection (317 pauses of 0.45 ms over the run). The live path does no I/O and no parsing; the journal append is a buffered string flushed by a timer.

The service process holds about 107 MB by the control group's count after start and about 190 MB resident under sustained load, against a unit limit of 256 MB.

## Wiring

Done on 2026-11-30; no file under `src/` outside `src/engine/` had been modified in the ten minutes before.

- `src/server/score.ts`: `score()` delegates to the engine. `openEngine(dataRoot)` opens `data/engine/store` at boot and retries every 15 seconds while there is no snapshot; `closeEngine()` flushes the live tables on shutdown. The previous stub is kept as `stubScore()` and answers when no snapshot is loaded. If the engine ever throws on a request the stub answers that request, the failure is counted in `/health` under `engine.failures`, and the stack goes to the service log at most once a minute. The count has been 0 over every test and benchmark run.
- `src/server/api.ts`: accepts optional `location` (string, 120 characters) and `years` (0 to 60); adds `handleTop` and `handlePosition` with their own validation.
- `src/server.ts`: opens the engine after the data, routes `GET /api/top` and `GET /api/position`, adds `engine` to `/health`, closes the engine on SIGTERM after the server stops accepting.
- `src/lib/types.ts`: the optional request and response fields.
- `scripts/data/build.mjs`: each program row carries its CIP code as a fourth element. The search engine reads rows by position and is unaffected.
- No UI component was changed. The client bundle is byte for byte the one that was deployed before (same asset hashes).

To fall back to the stub without a rebuild: rename `data/engine/store/CURRENT` and restart the service. `/health` then reports `"engine": null`.
