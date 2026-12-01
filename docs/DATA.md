# Data

The search indexes behind the company, role, school and degree dropdowns. Shapes are fixed by `docs/CONTRACT.md` sections 3 and 4; this page covers where the data comes from and how to work with it.

## Sources

| Path | What |
|---|---|
| `data/vendor/ipeds/` | Raw IPEDS 2024 downloads: `HD2024.csv` (institutions), `C2024_a.csv` (completions by CIP and award level), `CIPCode2020.csv` (federal program titles). Untrusted input, parsed only. |
| `data/work/ipeds/` | Extract made by `node scripts/data/ipeds-extract.mjs data/vendor/ipeds data/work/ipeds`: `institutions.json` (every active institution in the 50 states + DC, with a default `keep` flag), `programs.json` (`{unitid: [[cip, level, awards]]}`), `cip-titles.json`, plus per-state TSVs for reading. |
| `data/src/schools/<ST>.json` | Hand curation per state: `edits` (name, aliases, keep), `add` (schools IPEDS lacks), `programEdits`. Files named `_<anything>.json` have the same shape without `state` and are applied after every state file. |
| `data/src/cip/*.json` | The name a student calls each CIP code, plus search synonyms. Any file name; later files override the name and add synonyms. |
| `data/src/companies/<sector>.json`, `data/src/roles/<family>.json` | Company and role lists. The sector or family comes from the file name (`finance-2.json` also counts as `finance`). |
| `data/dist/` | Built output served at `/data/`. Generated only, never edited. |

A source file that is missing, empty or not valid JSON is skipped with a one-line `warn:` on stderr; nothing crashes. Files starting with `.` and files not ending in `.json` are ignored.

## Merge rules

- **Schools.** Default `keep` comes from the extract (has programs and is not an administrative unit). The display name is the IPEDS name minus `-Main Campus` / ` Main Campus` and doubled spaces; real campus qualifiers stay. Default aliases come from the IPEDS alias field split on `|` `,` `;` ` or ` and runs of two or more spaces, dropping empties, anything over 40 characters and anything equal to the name. Weight is `round(100 * log10(1 + degrees) / log10(1 + max degrees))`, clamped to 1-100. Edits override `name`, `aliases` (replaces the list) and `keep`; later files win. A school with no programs after merging is dropped unless an edit (or its `add` entry) says `"keep": true`.
- **Added schools** get an id in 900000-999999 derived from a hash of state + name, so it stays the same across builds no matter what else is added. Give the entry an explicit `"id": 9xxxxx` to pin it (needed if you might rename it later). Optional `"weight"` (1-100, default 1). An add that duplicates a kept IPEDS school in the same state is skipped; edit that school instead.
- **Programs.** Name: `data/src/cip` name, else the federal title with `, General` dropped and `, Other` turned into ` (Other)`. `syn` comes from `data/src/cip`. Then `programEdits`: `remove` by `[cip, level]` (omit the level or use `"*"` for every level; a display name instead of a CIP code also works), `rename` by `[cip, name]` for that school only, `add` as `[name, level]` (picks up the synonyms of a curated CIP name it equals). Rows are deduped by name and level, sorted by name then A, B, M, D. In `p/<id>.json` the synonyms are written as normalized phrases joined by spaces. Each row ends with the program's CIP 2020 code, which the score engine compiles into its program table: when a name covers several codes it is the one with the most awards at that school and level, then the most awards nationally, then the lowest code; it is `""` for a program added by hand.
- **Companies and roles.** All files merged; duplicates by normalized name keep the highest weight and union the aliases. Missing weight counts as 1. Ids are 1-based positions after sorting by weight descending, then name.
- **Matching** (`search` in `scripts/data/lib.mjs`, the reference for the client): normalize = lowercase, strip diacritics, `&` becomes ` and `, apostrophes and periods are deleted (`St. John's` becomes `st johns`), every other non-letter, non-digit run becomes one space, then trim. A row matches when the whole query equals the name or an alias, or every query token is a prefix of a word in the name or any alias. Tiers: exact name or alias, then name starts with the query, then the rest; weight descending within a tier; at most 8. For programs the aliases are the `syn` phrases and all rows weigh the same, so file order breaks ties.

## Rebuild

```sh
node scripts/data/build.mjs            # writes data/dist
node scripts/data/build.mjs --out /tmp/x/dist --quiet
```

The build writes everything into a hidden sibling directory (`data/.dist-tmp-*`), then renames the old `data/dist` aside and renames the new one into place, so readers never see a half-written index. It prints counts, byte sizes (raw and gzip) and the number of warnings. `manifest.json` `v` is a hash of all output, so it changes only when the content does. Set `JHC_ROOT=<dir>` to run any script against another tree laid out like this one (used for fixtures).

## Query

`find.mjs` merges the sources in memory on every run (about half a second) and never touches `data/dist`, so it reflects edits immediately.

```sh
node scripts/data/find.mjs school "nova"              # top 8: id, name, city, ST, weight, aliases
node scripts/data/find.mjs degree 136215 "comp"       # that school's matches, with CIP codes; "" lists all
node scripts/data/find.mjs company "goog"
node scripts/data/find.mjs role "swe"
node scripts/data/find.mjs batch school queries.txt   # "query => top1 | top2 | top3" or "query => MISS"; "-" reads stdin
node scripts/data/find.mjs stats                      # kept and dropped per state, per sector, per family
```

Add `--json` for machine-readable output, `--quiet` to hide source warnings. `degree` also works for dropped schools and says why they are not in the index.

## Add a school by hand

In `data/src/schools/<ST>.json` (create it with `{"state": "<ST>"}` if it does not exist):

```json
{
  "state": "FL",
  "edits": [{ "id": 132903, "aliases": ["UCF", "Central Florida"] }],
  "add": [{ "name": "Example Institute of Technology", "city": "Miami", "aliases": ["EIT"], "programs": [["Computer Science", "B"], ["Data Science", "M"]] }]
}
```

Use an edit (with the IPEDS UNITID from `find.mjs school`) for anything IPEDS already has, including bringing back a dropped school with `"keep": true`. Use `add` only for schools IPEDS lacks.

## School alias conventions

- Weight is degrees awarded: it measures size, not fame, and an edit cannot change it. When schools share an exact alias the bigger one leads (Ohio University and Oklahoma tie on "OU"; Colorado Mountain College leads Claremont McKenna on "CMC"). Take a shared abbreviation away only from a school whose own students go by its name, and leave it a longer form so it still shows as a prefix match: Broward keeps "BCC" but not "BC", so "bc" finds Boston College first.
- A former name that is now another school's current name goes in qualified, never bare: "Carroll College Waukesha" on Carroll University, "Regis College Denver" on Regis University. A bare former name is an exact alias and outranks the school that holds that name today. The same goes for sub-school names and spelling variants: "Columbia College New York" on Columbia University, "Saint John's University New York" on St. John's (Saint John's University is the Minnesota school's name).
- A state flagship carries its state name as its athletics name does ("Virginia", "Connecticut", "California" on Berkeley), except where a famous name starts with the state and is the likelier thing being typed ("massachusetts" stays MIT, "new jersey" stays NJIT). The second tier looks only at display names, so while someone is still typing "virgini" the University of Virginia is missing; the exact alias brings it back first once the word is complete.
- Closed schools are dropped. A merged school is dropped and its names and abbreviations go on the successor ("NJCU" on Kean, "EVMS" on Old Dominion).
- Professional and sub-school names that students type stay on the parent as aliases ("Wharton", "Stern", "Kellogg", "Stanford Law School").

## Add or fix a program by hand

```json
{
  "state": "FL",
  "programEdits": [{
    "id": 136215,
    "add": [["Marine Biology", "B"]],
    "remove": [["26.1302", "B"]],
    "rename": [["11.0101", "Computer Science"]]
  }]
}
```

Find the CIP codes with `node scripts/data/find.mjs degree <id> ""`. To rename a program everywhere, put the name in `data/src/cip` instead: `{ "11.0101": { "name": "Computer Science", "syn": ["cs", "cis"] } }`. Run `find.mjs degree` to check, then rebuild.

## Company and role conventions

- A company or role lives in exactly one file. The merge would keep only the heaviest copy anyway, so a second copy in another file silently decides the sector or family by weight; search all files with `find.mjs` before adding.
- Sectors: `ai` is AI labs, model and AI-infrastructure companies, robotics and autonomy (Nvidia and Palantir included), not every startup. Payments, cards, banks, brokerages, crypto exchanges, lenders and insurers are `finance` (Stripe, PayPal, Coinbase, Ramp, Plaid). Telecom carriers, cable, satellite broadband and tower owners are `tech` (AT&T, Verizon, Comcast, American Tower). `consulting` is professional services: strategy firms, the Big 4 and other accounting firms, law firms, IT services and outsourcing (Infosys, Cognizant), government IT contractors (Leidos, SAIC, CACI, GDIT), staffing agencies and research firms. `transport` is airlines, rail, freight, cruise lines, rideshare, delivery and travel booking (Uber, DoorDash, Airbnb, Expedia); hotels and theme parks are `consumer` and `media`. Satellite and launch makers are `industrial`. Health-tech and hospital software are `healthcare` (Epic, Veeva). For-profit education, tutoring and childcare chains are `consumer`, edtech and coding bootcamps are `tech`, nonprofit universities and charter networks are `public`.
- A subsidiary with its own row must not also be an alias of its parent: an exact alias ties with the exact name and the heavier parent wins ("Credit Karma" was an Intuit alias and hid the Credit Karma row). Keep a brand as a parent alias only when it has no row (Slack on Salesforce, PillPack on Amazon).
- Two-letter aliases are exact matches and jump ahead of every prefix match, so one on an obscure row takes over what people type on the way to a household name ("TE" put TE Connectivity above Tesla, "CI" put Cigna above CIA and Citi, "AC" put Associate Consultant above Accountant). Keep short aliases only where the row is the usual meaning.
- Roles: the canonical title is the row and other spellings are its aliases ("Copywriter" with "Marketing Copywriter"). Transport and field jobs (drivers, pilot, forklift, production and farm work) are `trades`; warehouse handling, dispatch and content moderation are `ops`; flight attendants, janitors, security guards, pet care and personal services are `service`; childcare (nanny, babysitter, childcare worker) and coaches are `education`; customer service and call center are `sales`; creators, influencers, streamers and athletes are `creative`; clergy are `government`.
- Every word typed narrows by prefix and a name that starts with the query beats any alias match, so a bare word lists the titles that begin with it first ("intern" shows Internal Auditor, "analyst" shows Analyst Relations Manager). Weights cannot change that; it is the matching rule.
