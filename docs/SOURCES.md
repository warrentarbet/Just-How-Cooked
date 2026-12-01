# Sources

Every source the backend reads: URL, what it gives, license, fetch date, size, refresh cadence and status. One section per stage owner.

## Occupation, wage, education and AI capability sources (occupation stage)

Staged in `data/engine/stage/occ/` by `scripts/ingest/occ/`; every table is described in `MANIFEST.json` there. Refresh with `scripts/ingest/occ/refresh.sh`, validate with `scripts/ingest/occ/check.py`. Raw downloads live under `data/sources/<id>/`, each with a `_fetch.json` holding the exact URL, time, size and SHA-256 of every file. Size is what was downloaded; where less is kept on disk, the raw file was parsed once into an extract and deleted, and can be fetched again.

| Source | Status | Vintage of the data | Fetched | Size | Refresh | License |
|---|---|---|---|---|---|---|
| BLS Standard Occupational Classification 2018 | live, fetched through web.archive.org | 2018 SOC, files updated 2020-04-15 | 2026-11-30 | 743 KB | on SOC revision (next: 2028) | Public domain (US government work) |
| O*NET Database | live | O*NET 31.0, August 2026 | 2026-11-30 | 15.5 MB | quarterly; the primary update lands each August | CC BY 4.0 (USDOL/ETA); attribution required |
| BLS Occupational Employment and Wage Statistics (OEWS) | live, fetched through web.archive.org | May 2025 estimates, released 2026-05-15 | 2026-11-30 | 75.1 MB | annual, each spring | Public domain (US government work) |
| DOL OFLC prevailing wage data | live | wage year July 2026 to June 2027, built on OEWS May 2025; file dated 2026-07-01 | 2026-11-30 | 12.1 MB | annual, July 1 | Public domain (US government work) |
| BLS Employment Projections | live, fetched through web.archive.org | 2025-35 projections, released 2026-08-27; occupation.xlsx revised 2026-10-23 | 2026-11-30 | 8.6 MB | annual, late August | Public domain (US government work) |
| BLS Current Population Survey annual average tables | live, fetched through web.archive.org | 2025 annual averages (published 2026-01, files dated 2026-06-16) | 2026-11-30 | 373 KB | annual, January | Public domain (US government work) |
| BLS Occupational Requirements Survey | live, fetched through web.archive.org | 2025 estimates, released 2026-01-16 (preliminary) | 2026-11-30 | 6.6 MB | annual, winter | Public domain (US government work) |
| Census 2018 Occupation Code List and Crosswalk | live | 2018 list, posted 2019-09-26 | 2026-11-30 | 157 KB | on Census occupation list revision | Public domain (US government work) |
| NCES CIP 2020 to SOC 2018 Crosswalk | live | CIP 2020 x SOC 2018, file dated 2020-04-30 | 2026-11-30 | 419 KB | on CIP or SOC revision | Public domain (US government work) |
| NCES IPEDS Completions and Institutional Characteristics | live; already vendored by the data workstream in data/vendor/ipeds, not fetched again | C2024_A provisional (2023-24), C2023_A revised (2022-23), HD2024 | 2026-11-30 | 73.0 MB | annual, autumn | Public domain (US government work) |
| New York Fed, The Labor Market for Recent College Graduates | live | release of November 2, 2026, with 2026:Q3 data; by-major figures are 2024 | 2026-11-30 | 36 KB | quarterly (February, May, August, November); by-major tables each February | Public; cite the Federal Reserve Bank of New York |
| College Scorecard bulk data | live, fetched through web.archive.org | site update of 2026-11-02; field-of-study file 2026-10-15, institution file 2026-11-02 | 2026-11-30 | 55.4 MB | two or three times a year; file names carry the date | Public domain (US government work) |
| Census ACS Public Use Microdata Sample | live | ACS 2024 1-year, file dated 2025-12-04; the 2025 file is not yet published | 2026-11-30 | 575.2 MB | annual, autumn | Public domain (US government work) |
| Anthropic Economic Index | live | six report releases, 2025-02-10 to 2026-06-26; labor_market_impacts 2026-03-05; robot_exposure 2026-09-30 | 2026-11-30 | 679.7 MB | check monthly; reports have landed every two to four months | Data CC BY 4.0, code MIT |
| OpenAI "GPTs are GPTs" data | live | ratings March 2023; repository pushed 2025-10-04 | 2026-11-30 | 8.8 MB | static | MIT |
| Felten, Raj, Seamans AIOE | live | 2021 index; 2023 generative variants; repository last pushed 2024-06-03 | 2026-11-30 | 275 KB | static; check yearly | No license file; academic data released for reuse with citation (Strategic Management Journal 2021) |
| Microsoft Research, Working with AI | live | v1.1 (2026-10-23), Bing Copilot conversations January to September 2024 | 2026-11-30 | 470 KB | static per paper version; check quarterly | CC BY 4.0 |
| ILO generative AI exposure index (Gmyrek et al. 2025) | live | 2025 refined index; repository pushed 2026-10-12 | 2026-11-30 | 6.3 MB | static; a new index every two years or so | CC BY 4.0, credit the ILO; this is an adaptation not endorsed by the ILO |
| Eisfeldt, Schubert, Taska, Zhang generative AI exposure | live | March 2023 measurement, paper 2025 | 2026-11-30 | 24 KB | static | Academic data, cite the paper |
| The Budget Lab at Yale, AI and the labor market | live | exposure workbook 2026-02-23; effects workbook 2026-05-06; tracker page updated 2026-10-14 | 2026-11-30 | 396 KB | monthly check: the tracker updates with each CPS release | Public workbook, cite The Budget Lab at Yale |
| Stanford WORKBank | live | collected January to May 2025; files 2025-07 | 2026-11-30 | 2.5 MB | static | No license stated on the dataset card; research release, cite arXiv:2506.06576 |
| OpenAI GDPval | live | gold subset, last modified 2026-02-10 | 2026-11-30 | 1.8 MB | static | No license stated on the dataset card; released for evaluation, carries a canary string |
| Dingel and Neiman work-from-home classification | live | 2020 | 2026-11-30 | 993 KB | static | Code GPL-3.0; data derived from O*NET, cite the paper |
| OpenRouter Models API | live | live at fetch | 2026-11-30 | 896 KB | daily | Public API, no key; factual price list |
| LiteLLM price map | live | live at fetch; history from commits at quarter ends since 2023-09 | 2026-11-30 | 5.0 MB | daily for current; history is append-only | MIT (repository) |
| Vectara Hallucination Leaderboard | live | updated 2026-11-24 | 2026-11-30 | 24 KB | monthly; the README changes a few times a month | Apache-2.0 |
| METR time horizons | live but frozen | page last updated 2026-09-08 and frozen; raw runs pushed 2026-03-06 | 2026-11-30 | 3.2 MB | monthly check for a successor suite; the page itself no longer updates | No license file on the repository; published research data, cite METR |
| Epoch AI data hub | live | zip fetched 2026-11-30 | 2026-11-30 | 2.3 MB | weekly; the hub updates daily | CC BY 4.0 |
| LMArena leaderboard dataset | live | published 2026-11-22 | 2026-11-30 | 1.0 MB | weekly | CC BY 4.0 |
| BLS Public Data API v1 | live, 25 queries a day per address | live | 2026-11-30 | 7 KB | with each OEWS release | Public domain (US government work) |
| Census Data API | gated |  |  |  |  | Public domain |
| House view: the human premium table | editorial judgment, not a measurement | reviewed 2026-12-01 |  |  | when the evidence named in docs/ALGORITHM.md section 3.9 changes | This project |

Downloaded in all: 1536.7 MB. Kept on disk: 278.3 MB.

### BLS Standard Occupational Classification 2018

- URL: https://www.bls.gov/soc/2018/
- Gives: SOC 2018 hierarchy and definitions, direct match title file (6,519 titles), SOC 2010 to 2018 crosswalk, ISCO-08 to SOC 2010 crosswalk
- Tables (8,866 rows): `soc`, `soc_titles`, `soc2010_soc2018`
- Wayback captures used: 20260819173804 to 20260922071425
- Raw files: `data/sources/bls_soc/` (743 KB downloaded, 743 KB kept on disk)
- Note: www.bls.gov answers 403 to every unidentified automated client from this host; the BLS policy asks for a contact address in the User-Agent, which this project does not send. Files are taken from the Wayback Machine capture named in data/sources/bls_soc/_fetch.json. Drop a compliant User-Agent in .bls-user-agent to fetch direct.

### O*NET Database

- URL: https://www.onetcenter.org/database.html
- Gives: Occupations, task statements with importance, relevance and frequency, detailed work activities, abilities, skills, knowledge, work activities, work context, software, job zones, education and experience, titles, related occupations, emerging tasks
- Tables (322,388 rows): `onet_occupations`, `onet_tasks`, `onet_dwa`, `onet_task_dwa`, `onet_elements`, `onet_element_ref`, `onet_work_context`, `occ_work_context`, `onet_work_context_ref`, `onet_software`, `onet_titles`, `onet_education`, `onet_related`, `onet_emerging_tasks`
- Raw files: `data/sources/onet/` (15.5 MB downloaded, 15.5 MB kept on disk)
- Note: O*NET 31.0 renamed several files: Skills became Essential Skills and Transferable Skills, Technology Skills became Software Skills, Alternate Titles became Job Titles.

### BLS Occupational Employment and Wage Statistics (OEWS)

- URL: https://www.bls.gov/oes/tables.htm
- Gives: Employment and wages (mean, 10/25/50/75/90th percentiles, hourly and annual) for 830 occupations: national, 50 states + DC + territories, 530 metropolitan and nonmetropolitan areas, and by NAICS industry
- Tables (378,210 rows): `oews_occ`, `soc_oews`, `oews_national`, `oews_state`, `oews_metro`, `oews_areas`, `oews_industry`, `oews_naics`
- Wayback capture used: 20261119073317
- Raw files: `data/sources/bls_oews/` (75.1 MB downloaded, 75.1 MB kept on disk)
- Note: www.bls.gov blocks unidentified automated clients (403). Fetched from the Wayback Machine capture in _fetch.json. Spot-checked against the keyless BLS API v1 (api.bls.gov), which is live but limited to 25 queries a day per address. The 80 MB archive can be deleted after staging and fetched again.

### DOL OFLC prevailing wage data

- URL: https://flag.dol.gov/wage-data/wage-data-downloads
- Gives: Four seniority wage levels and the mean for every SOC occupation in every BLS area (about 530 areas), filled by geographic fallback, plus the county-to-area map
- Tables (451,486 rows): `oflc_wage_levels`, `oflc_areas`, `oflc_area_county`
- Raw files: `data/sources/dol_oflc_wages/` (12.1 MB downloaded, 12.1 MB kept on disk)
- Note: This is the wage library behind H-1B prevailing wages, not the LCA disclosure filings (those are in the entities stage). The ACWIA file for universities (EDC_Export.csv) is not staged.

### BLS Employment Projections

- URL: https://www.bls.gov/emp/
- Gives: Employment 2025 and projected 2035, annual openings, separations, typical entry education, experience and training, incumbents' attainment, the industry-occupation matrix, analysts' stated factors (Table 1.12), 17 skill percentiles, and the BLS relative AI exposure category
- Tables (118,075 rows): `ep_occupations`, `soc_nem`, `ep_factors`, `ep_matrix`, `ep_industries`, `ep_skills`, `ep_education_pay`
- Wayback captures used: 20260819121537 to 20261123095301
- Raw files: `data/sources/bls_ep/` (8.6 MB downloaded, 8.6 MB kept on disk)
- Note: www.bls.gov blocks unidentified automated clients; fetched from Wayback Machine captures named in _fetch.json.

### BLS Current Population Survey annual average tables

- URL: https://www.bls.gov/cps/tables.htm
- Gives: Employed by detailed occupation and age band 2019-2025 (table 11b), certification and licensing by occupation group (53), union affiliation by occupation group (42)
- Tables (4,430 rows): `cps_occ_age`, `cps_young_trend`, `cps_licensing`, `cps_union`
- Wayback captures used: 20240926213412 to 20261013155756
- Raw files: `data/sources/bls_cps/` (373 KB downloaded, 387 KB kept on disk)
- Note: 2023 and 2024 tables are the Wayback captures of the then-current file (2024-09-26 and 2025-02-01); BLS keeps no archive URL the Wayback Machine holds for those years.

### BLS Occupational Requirements Survey

- URL: https://www.bls.gov/ors/
- Gives: 320 measured job requirements (telework, pace, supervision, interaction, credentials, education, experience, physical demands, environment) for 226 detailed occupations and all groups
- Tables (74,278 rows): `ors`, `ors_estimates`, `ors_key`
- Wayback capture used: 20260819192011
- Raw files: `data/sources/bls_ors/` (6.6 MB downloaded, 6.6 MB kept on disk)

### Census 2018 Occupation Code List and Crosswalk

- URL: https://www.census.gov/topics/employment/industry-occupation/guidance/code-lists.html
- Gives: 570 Census occupation codes with their SOC 2018 equivalents; the key that ties CPS and ACS tables to SOC
- Tables (867 rows): `soc_census`
- Raw files: `data/sources/census_occ/` (157 KB downloaded, 2.6 MB kept on disk)

### NCES CIP 2020 to SOC 2018 Crosswalk

- URL: https://nces.ed.gov/ipeds/cipcode/resources.aspx?y=56
- Gives: 6,097 program to occupation links between CIP 2020 six-digit codes and SOC 2018 detailed occupations
- Tables (5,903 rows): `cip_soc`
- Raw files: `data/sources/nces_cip/` (419 KB downloaded, 419 KB kept on disk)

### NCES IPEDS Completions and Institutional Characteristics

- URL: https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx
- Gives: Awards conferred by institution, six-digit CIP and award level, 2022-23 and 2023-24
- Tables (67,411 rows): `ipeds_completions`, `ipeds_completions_state`, `soc_grad_supply`
- Raw files: `data/vendor/ipeds/` (73.0 MB downloaded, 73.0 MB kept on disk)

### New York Fed, The Labor Market for Recent College Graduates

- URL: https://www.newyorkfed.org/research/college-labor-market
- Gives: Unemployment, underemployment, early and mid-career wages for 73 majors; monthly unemployment and underemployment of recent graduates since 1990; annual wage percentiles
- Tables (2,695 rows): `nyfed_majors`, `cip_nyfed`, `nyfed_series`, `nyfed_wages`
- Raw files: `data/sources/nyfed/` (36 KB downloaded, 36 KB kept on disk)
- Note: The page is an Angular app; the CSV endpoints were read out of its bundle and are not linked in the HTML.

### College Scorecard bulk data

- URL: https://collegescorecard.ed.gov/data/
- Gives: Median earnings at 1, 4, 5 and 7 years and median debt by school, four-digit CIP and credential level, with national benchmarks; institution-level selectivity, completion, earnings, debt and price
- Tables (83,142 rows): `scorecard_fos`, `scorecard_fos_national`, `scorecard_institution`
- Wayback captures used: 20261026151453 to 20261102221740
- Raw files: `data/sources/scorecard/` (55.4 MB downloaded, 55.4 MB kept on disk)
- Note: collegescorecard.ed.gov and ed-public-download.scorecard.network answer 403 (CloudFront request blocked) from this host with a generic and with a browser User-Agent. The archives are the Wayback Machine captures named in _fetch.json. The site API needs a key and is not used. File names change with each release: read the current names off the data page.

### Census ACS Public Use Microdata Sample

- URL: https://www2.census.gov/programs-surveys/acs/data/pums/
- Gives: Person records with field of degree, occupation, employment status, wage and age: tabulated here into major-by-occupation flows
- Tables (8,605 rows): `acs_major_occ`, `acs_major`, `acs_fod`
- Raw files: `data/sources/census_pums/` (575.2 MB downloaded, 8.2 MB kept on disk)
- Note: The 575 MB archive is streamed once into extract_2024.json and deleted. Only AGEP, SCHL, SCH, FOD1P, OCCP, ESR, WAGP, WKHP, WKWN and PWGTP are read.

### Anthropic Economic Index

- URL: https://huggingface.co/datasets/Anthropic/EconomicIndex
- Gives: Claude usage by O*NET task and occupation for seven periods (January 2025 to May 2026): share of usage, automation versus augmentation, human time with and without AI, autonomy, success, API token and cost indexes; usage by US state; observed exposure by occupation and task penetration (labor_market_impacts); robot exposure, physical flags and time shares for every task (robot_exposure)
- Tables (85,928 rows): `aei_task`, `aei_occ`, `aei_state`, `aei_state_major`, `aei_major`, `aei_overall`, `aei_job_exposure`, `aei_task_penetration`, `aei_robot_task`, `aei_robot_occ`
- Raw files: `data/sources/aei/` (679.7 MB downloaded, 51.5 MB kept on disk)
- Note: Raw files over 20 MB (about 680 MB in all) are parsed once into data/sources/aei/extract__*.json and then deleted; delete an extract to force a refetch.

### OpenAI "GPTs are GPTs" data

- URL: https://github.com/openai/GPTs-are-GPTs
- Gives: Occupation-level alpha, beta, gamma exposure (GPT-4 and human ratings) for 923 O*NET-SOC occupations, exposure and automation labels for 19,265 tasks, and the paper's compiled comparison measures (Webb, SML, routine intensity, Frey-Osborne)
- Tables (20,826 rows): `x_eloundou_occ`, `x_eloundou_task`, `x_prellm_occ`
- Raw files: `data/sources/gpts_are_gpts/` (8.8 MB downloaded, 8.8 MB kept on disk)

### Felten, Raj, Seamans AIOE

- URL: https://github.com/AIOE-Data/AIOE
- Gives: AI Occupational Exposure by SOC 2010 occupation, with language-modeling and image-generation variants; industry (NAICS 4) and county exposure
- Tables (4,317 rows): `x_felten_occ`, `x_felten_industry`, `x_felten_geo`
- Raw files: `data/sources/felten_aioe/` (275 KB downloaded, 277 KB kept on disk)

### Microsoft Research, Working with AI

- URL: https://github.com/microsoft/working-with-ai
- Gives: AI applicability score for 785 SOC 2018 occupations, activity-level completion and scope for 332 intermediate work activities, a physical flag for every O*NET task
- Tables (19,913 rows): `x_msft_occ`, `x_msft_iwa`, `x_msft_physical_task`
- Raw files: `data/sources/msft_working_with_ai/` (470 KB downloaded, 470 KB kept on disk)

### ILO generative AI exposure index (Gmyrek et al. 2025)

- URL: https://github.com/pgmyrek/2025_GenAI_scores_ISCO08
- Gives: Task-level and occupation-level generative AI exposure for 3,265 tasks in 427 ISCO-08 occupations, 2023 and 2025 scores, exposure gradients
- Tables (1,267 rows): `x_ilo_isco`, `x_ilo_occ`
- Raw files: `data/sources/ilo_genai/` (6.3 MB downloaded, 8.8 MB kept on disk)

### Eisfeldt, Schubert, Taska, Zhang generative AI exposure

- URL: https://sites.google.com/view/gregorschubert/data
- Gives: Occupation-level generative AI exposure (total, core, supplemental) for 840 SOC 2010 occupations; a firm-level file keyed by Compustat GVKEY
- Tables (867 rows): `x_eisfeldt_occ`
- Raw files: `data/sources/eisfeldt_genai/` (24 KB downloaded, 24 KB kept on disk)
- Note: The firm-level file (genaiexp_estz_firmscores.csv, 5,907 firms) is keyed only by GVKEY, which has no keyless link to CIK or name, so it is not staged.

### The Budget Lab at Yale, AI and the labor market

- URL: https://budgetlab.yale.edu/topic/artificial-intelligence
- Gives: Six exposure measures standardized on SOC 2018 with a PCA consensus and a variance-of-z-scores disagreement (February 2026); synthetic difference-in-differences series for employment share, wages and unemployment of exposed versus unexposed occupations (May 2026)
- Tables (1,102 rows): `x_yale_occ`, `x_yale_effects`
- Raw files: `data/sources/yale_budget_lab/` (396 KB downloaded, 396 KB kept on disk)
- Note: Table 1 of the effects workbook (worker characteristics) is not read. The October 2026 tracker update publishes charts without a linked workbook.

### Stanford WORKBank

- URL: https://huggingface.co/datasets/SALT-NLP/WORKBank
- Gives: Expert ratings of AI agent capability and 1,500 workers' automation preferences for 844 O*NET tasks in 104 occupations
- Tables (846 rows): `x_workbank_task`
- Raw files: `data/sources/workbank/` (2.5 MB downloaded, 2.5 MB kept on disk)

### OpenAI GDPval

- URL: https://huggingface.co/datasets/openai/gdpval
- Gives: 220 expert-written work deliverables with prompts, reference files and rubrics across 44 occupations in nine sectors
- Tables (44 rows): `gdpval_occ`
- Raw files: `data/sources/gdpval/` (1.8 MB downloaded, 1.8 MB kept on disk)
- Note: Only the 1.9 MB task table is fetched; the 337 MB of reference and deliverable files are not. Prompts are not staged.

### Dingel and Neiman work-from-home classification

- URL: https://github.com/jdingel/DingelNeiman-workathome
- Gives: Teleworkable flag for 968 O*NET-SOC occupations
- Tables (800 rows): `x_dingel_neiman_occ`
- Raw files: `data/sources/dingel_neiman/` (993 KB downloaded, 993 KB kept on disk)

### OpenRouter Models API

- URL: https://openrouter.ai/api/v1/models
- Gives: Input, output and cached-input price per token, context window, modalities and listing date for every routed model
- Tables (466 rows): `model_prices`, `model_tiers`
- Raw files: `data/sources/openrouter/` (896 KB downloaded, 896 KB kept on disk)

### LiteLLM price map

- URL: https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json
- Gives: Per-token input, output and cache prices and context limits for about 7,200 model entries across providers; quarterly history read from git
- Tables (6,736 rows): `litellm_prices`, `model_price_history`
- Raw files: `data/sources/litellm/` (5.0 MB downloaded, 5.5 MB kept on disk)
- Note: History uses 13 GitHub API calls to find one commit per quarter (unauthenticated limit 60 an hour per address); the commit list is cached in history_commits.json and old snapshots are reduced to extract_*.json.

### Vectara Hallucination Leaderboard

- URL: https://github.com/vectara/hallucination-leaderboard
- Gives: Hallucination rate, factual consistency, answer rate and summary length for about 120 models; quarterly history from git
- Tables (1,277 rows): `halluc_vectara`, `halluc_vectara_history`
- Raw files: `data/sources/vectara/` (24 KB downloaded, 378 KB kept on disk)
- Note: The repository is 540 MB of images, so only README.md is fetched, at one commit per quarter (3 GitHub API calls to list commits, cached).

### METR time horizons

- URL: https://metr.org/time-horizons/
- Gives: 50% and 80% task-length horizons with confidence intervals for 26 models (2019 to April 2026), doubling-time estimates, and 24,008 raw agent runs with task length, success, tokens used and human cost
- Tables (96 rows): `metr_horizons`, `metr_fits`, `metr_token_bins`
- Raw files: `data/sources/metr/` (3.2 MB downloaded, 3.2 MB kept on disk)
- Note: The research list said a 2026-11-20 update added a lifecycle cost horizon; no such data is on the page or in the assets. Later model reports (GPT-5.6 Sol 2026-06-26, Claude Opus 5.5 2026-09-22) give no robust horizon.

### Epoch AI data hub

- URL: https://epoch.ai/benchmarks
- Gives: Epoch Capabilities Index for 263 models, scores on 90 benchmarks (including GDPval, Remote Labor Index, APEX-Agents, OSWorld, SWE-bench Verified, METR horizons), per-task cost, token and duration columns
- Tables (8,578 rows): `epoch_eci`, `epoch_benchmarks`, `capability_frontier`, `agent_cost_evidence`
- Raw files: `data/sources/epoch/` (2.3 MB downloaded, 5.5 MB kept on disk)

### LMArena leaderboard dataset

- URL: https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset
- Gives: Human-preference ratings for about 430 models overall, by skill and by industry of the prompt, with history since 2023; Agent Arena scores with median cost and output tokens per task, task-outcome index and relative scores for tool hallucination and shell reliability
- Tables (12,514 rows): `lmarena_text`, `lmarena_agent`, `lmarena_agent_history`, `lmarena_text_history`
- Raw files: `data/sources/lmarena/` (1.0 MB downloaded, 1.4 MB kept on disk)
- Note: The full text history (text/full, 66 MB) is read once per new publication into extract_text_history.json (the best rating per date and category) and deleted.

### BLS Public Data API v1

- URL: https://api.bls.gov/publicAPI/v1/timeseries/data/
- Gives: Any BLS series by id, without a key: used here only to check staged OEWS values against the live source
- Raw files: `data/sources/bls_api/` (7 KB downloaded, 511 KB kept on disk)
- Note: One query of 25 series on 2026-11-30: all 16 national, state and metro values compared equal the staged table (for example software developers 15-1252: employment 1,687,890, annual mean 148,100; San Francisco metro annual mean 193,430). The same call returned the footnote behind the # cells. The daily quota is shared by everything on this address, so the check is not part of refresh.sh.

### Census Data API

- URL: https://api.census.gov/data.html
- Gives: ACS tables and microdata tabulations
- Note: Listed as keyless in the research notes. On 2026-11-30 every data query from this host, including a plain ACS table call and the microdata tabulate endpoint, returned the "Missing Key" page. The bulk PUMS files replace it here.

### House view: the human premium table

- URL: scripts/ingest/occ/human_premium.csv (in this repository)
- Gives: The occupations where a client is buying a named person, graded 1 to 3 with the ground and one reason each, and the occupations where contact with the public is the commodity being automated
- Tables (1,769 rows): `human_premium`, `premium_occ`, `machine_occ`
- Note: premium_occ joins the table to what O*NET and BLS can read (care, relationships, advice, discretion, licence share). machine_occ is derived from the Anthropic robot ratings and the BLS projection factors and matrix, both listed above; it carries no judgment.

### Dead, gated, or looked at and not used

| Source | Status | What was tried |
|---|---|---|
| www.bls.gov and download.bls.gov, direct | gated | Every request from this host answers 403 "bot activity that doesn't conform to BLS usage policy", with a default, a generic and a browser User-Agent alike. BLS asks automated clients for a contact address in the User-Agent, which this project does not send. All BLS files here come from Wayback Machine captures (the capture time is in each `_fetch.json`). Setting `JHC_BLS_USER_AGENT`, or putting a compliant User-Agent in `.bls-user-agent`, switches the fetcher to direct. |
| collegescorecard.ed.gov and ed-public-download.scorecard.network, direct | blocked from this host | CloudFront answers 403 "Request blocked" with a generic and with a browser User-Agent, for the data page and for the archives. Fetched from Wayback Machine captures instead. The Scorecard API (api.data.gov) needs a key and is not used. |
| Census Data API (api.census.gov) | gated | Listed as keyless in the research notes. On 2026-11-30 a plain ACS table call and the microdata tabulate endpoint both returned the "Missing Key" page. Replaced by the bulk PUMS file on www2.census.gov, which is open. |
| METR "lifecycle cost horizon" (research notes: update of 2026-11-20) | not found | The time-horizons page says "no longer actively updated", last updated 2026-09-08, and its assets end at Claude Mythos Preview (2026-04-07). No cost-horizon data is on the page, in the assets or in the GitHub repository. The GPT-5.6 Sol report (2026-06-26) gives about 11 hours and says the number is not robust; the Claude Opus 5.5 report (2026-09-22) gives no horizon. |
| IMF complementarity-adjusted exposure (Pizzinelli et al., WP/23/216) | no data file | The IMF publishes the method, not an occupation file. The complementarity index is replicated here from the published method on O*NET 31.0 (`complementarity`); the replication puts the minimum at the same occupation the paper names (hand cutters and trimmers). |
| Webb (2020), Brynjolfsson-Mitchell-Rock SML, Frey-Osborne | live, second-hand | No first-party keyless file was found for any of the three. They are read from the comparison file OpenAI compiled for "GPTs are GPTs" (`data/autoScores.csv`, SOC 2010, MIT license) and staged in `x_prellm_occ`. |
| Brookings generative AI exposure reports | not pursued | No Brookings data file was fetched; its generative AI exposure work is built on the Eloundou et al. ratings, which are staged from the primary source. |
| Pew Research, exposure of occupations to AI (2023) | no data file found | A web search turned up chart pages only, no occupation-level file. |
| Eisfeldt et al. firm-level exposure | not joinable | Keyed by Compustat GVKEY only; there is no keyless GVKEY to CIK or name link. |
| Zenodo "Open-Data Pipeline for Measuring Occupational AI Vulnerability" (records 20629914, 20653245) | live, not used | An individual's replication of an adaptive-capacity index on 388 SIPP occupations; coarser than SOC and built on household wealth, which this engine does not use. |
| The Budget Lab at Yale, exposure workbook: PCA consensus | live, used as a check only | Its Eisfeldt column is zero for 27 SOC 2018 occupations whose SOC 2010 mapping is many-to-many (software developers among them) and inflated for a few merged codes, so its consensus is wrong there. Compared against ours (Spearman 0.964) and not used as an input. |
| Artificial Analysis | dead endpoint | https://artificialanalysis.ai/api/v2/data/llms/models answers 410 Gone ("retired on 04 Nov 2026") and points to a new data API, which was not tried. Still unconfirmed as keyless; Epoch and LMArena cover the same ground. |
| Vectara HHEM-2.1-Open model weights | not attempted | Listed as identity-gated on Hugging Face in the research notes. Only needed to score our own outputs; the published leaderboard is open and staged. |
| Stanford "Canaries in the Coal Mine" (ADP payroll data) | paper only | The publication page is live; the research notes record that the payroll microdata is not public and no data file was looked for beyond that. The measured entry-level signal staged instead is `cps_occ_age` and `cps_young_trend` (BLS, by occupation and age, 2019 to 2025) and `x_yale_effects`. |
| NACE first-destination survey | not attempted | Member-gated; Scorecard, the New York Fed and ACS cover outcomes by field. |
| Stanford AI Index, HAL (Princeton), arXiv API, Erdos Problems | live, not ingested | All four answered 200 on 2026-11-30 and were not explored further: none is needed for an occupation, price or capability table that is not already staged from its owner. |

## Titles, companies, market and place sources (entities stage)

Staged in `data/engine/stage/ent/` by `scripts/ingest/ent/`; every table is described in `MANIFEST.json` there. Refresh with `scripts/ingest/ent/refresh.sh`, validate with `scripts/ingest/ent/check.py`. Raw downloads live under `data/sources/<id>/`, each file with a `.meta.json` beside it holding the URL, time, size and SHA-256. Size is what was downloaded; where less is kept on disk, the file was parsed once into an extract and deleted or cut down to the fields used, and can be fetched again. Every request goes out through curl with a generic User-Agent, one connection per host, at most two requests a second unless the host documents more.

| Source | Status | Vintage of the data | Fetched | Size | Refresh | License |
|---|---|---|---|---|---|---|
| DOL OFLC LCA disclosure data (H-1B, H-1B1, E-3) | live | 24 quarterly files, FY2021 Q1 to FY2026 Q4 (decisions through 2026-09-30); latest file dated 2026-11-12 | 2026-11-30 | 2.26 GB | quarterly, about six weeks after the quarter ends | Public domain (US government work) |
| DOL OFLC PERM disclosure data | live | FY2021 to FY2026 Q4, seven files | 2026-11-30 | 519.0 MB | quarterly | Public domain (US government work) |
| O*NET 31.0 job titles, reported titles and crosswalks | live | O*NET 31.0, August 2026 | 2026-11-30 | 16.5 MB | quarterly; the main update lands each August | CC BY 4.0 (USDOL/ETA); attribution required |
| BLS SOC 2018 structure, direct match title file and 2010 to 2018 crosswalk | live, fetched through web.archive.org | SOC 2018 | 2026-11-30 | 743 KB | on SOC revision (next: 2028) | Public domain (US government work) |
| Census 2022 Alphabetical Index of Occupations | live | 2022 index, final | 2026-11-30 | 1.2 MB | on Census occupation list revision | Public domain (US government work) |
| Census ACS 2024 public sample of occupation write-ins | live | ACS 2024 | 2026-11-30 | 572 KB | annual | Public domain (US government work) |
| The site's school and program index | local, no request | IPEDS completions 2023-24 |  |  | whenever data/src changes; IPEDS is annual | Project files; IPEDS is public domain |
| Occupation-stage tables (ACS PUMS majors by occupation, NCES CIP to SOC crosswalk, New York Fed majors) | local, no request | ACS 2024 1-year; CIP 2020 x SOC 2018 |  |  | annual | Public domain sources |
| SEC EDGAR: company tickers, submissions, XBRL company facts, full-text search | gated on a declared contact | live at fetch | 2026-11-30 | 3.77 GB | weekly for submissions and search; monthly for company facts | Public domain (US government work) |
| Wikidata | live but throttled | live at fetch | 2026-11-30 | 7.3 MB | with every refresh until the index is covered, then quarterly | CC0 |
| WARN notices: APVentureEngine/warn-act-notices | live | notices 1987 to 2026-09-24 | 2026-11-30 | 8.9 MB | monthly check; the repository updates irregularly | CC BY 4.0 |
| WARN notices: bilalahamad0/warn | live | notices to 2026-11-23 | 2026-11-30 | 17.8 MB | weekly | MIT by its README (the repository has no LICENSE file); the notices are public state records |
| California EDD WARN report | live | program year from 2026-07-01 | 2026-11-30 | 75 KB | weekly | Public record (State of California) |
| Public job boards: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee | live, all six keyless | snapshot of 2026-11-30, the first | 2026-11-30 | 18.1 MB | weekly; trends need at least two snapshots | Public job board APIs meant for embedding a company's careers page; postings belong to the employers. Only derived counts are staged, with titles and locations. |
| Common Crawl URL index | live but flaky | CC-MAIN-2026-47 | 2026-11-30 | 15.9 MB | quarterly | Common Crawl terms of use; the index is open |
| Community lists of new-graduate roles and internships | live | 2027 hiring cycle, listings from 2025-03 | 2026-11-30 | 3.3 MB | weekly | MIT |
| Census Business Trends and Outlook Survey: AI questions | live | through the period ending 2026-11-01 | 2026-11-30 | 22.5 MB | every two weeks | Public domain (US government work) |
| Census BTOS AI supplement | live | 2026 supplement | 2026-11-30 | 895 KB | one-time; check quarterly for a new one | Public domain (US government work) |
| Indeed Hiring Lab: job postings tracker, AI tracker, wage tracker | live | through 2026-11-13 | 2026-11-30 | 75.9 MB | weekly | CC BY 4.0 |
| Challenger, Gray & Christmas job cut reports | live | July 2021 to October 2026; AI counts from April 2025 | 2026-11-30 | 28.2 MB | monthly, first week | Published reports, copyright Challenger, Gray & Christmas; figures are quoted with attribution and a link to each report |
| BLS Job Openings and Labor Turnover Survey | live, fetched through web.archive.org (capture of 2026-11-15) | industries through 2026-09, states through 2025-12 | 2026-11-30 | 33.1 MB | monthly | Public domain (US government work) |
| BLS Local Area Unemployment Statistics | metro file through web.archive.org (capture of 2026-10-12) | metros through 2026-08, states through 2026-10 | 2026-11-30 | 40.4 MB | monthly | Public domain (US government work) |
| BLS Quarterly Census of Employment and Wages, open data | live, direct (data.bls.gov is not gated) | 2026 Q1; annual 2020 to 2025 | 2026-11-30 | 368.2 MB | quarterly | Public domain (US government work) |
| DOL ETA weekly unemployment insurance claims (ETA 539) | live | through the week ending 2026-11-21 | 2026-11-30 | 12.9 MB | weekly, Thursday | Public domain (US government work) |
| Census NAICS 2022 codes and 2017 to 2022 concordance | live | NAICS 2022 | 2026-11-30 | 139 KB | every five years (next: 2027) | Public domain (US government work) |
| Census geography: state, county and place codes, CBSA delineation, population estimates | live | delineation July 2023; population vintage 2025 | 2026-12-01 | 18.5 MB | annual (population); on OMB bulletin (delineation) | Public domain (US government work) |
| Internet Archive Wayback Machine | live | captures of 2026-10-12 to 2026-11-15 |  |  | with each BLS refresh | The captured files are US government works |
| NCES IPEDS institutional characteristics (HD2024), read for employer names | local, already downloaded for the school index | 2024-25 directory |  |  | annual | Public domain (US government work) |
| CMS Hospital General Information | live | current CMS release | 2026-12-01 | 1.4 MB | quarterly | Public domain (US government work) |
| Federal Register agency list | live | live at fetch | 2026-12-01 | 679 KB | quarterly | Public domain (US government work) |
| Census Gazetteer 2024, unified school districts | live | 2024 | 2026-12-01 | 447 KB | annual | Public domain (US government work) |
| Census 2020 ZCTA to county relationship file | live | 2020 | 2026-12-01 | 6.5 MB | on the next decennial release | Public domain (US government work) |

Downloaded in all: 7.23 GB. Kept on disk: 699.8 MB.

### Positions: titles to occupations

#### DOL OFLC LCA disclosure data (H-1B, H-1B1, E-3)

- URL: https://www.dol.gov/agencies/eta/foreign-labor/performance
- Gives: Every labor condition application: employer name and federal employer number, NAICS, job title as the employer wrote it, SOC code, worksite city and county, offered wage, prevailing wage and its level (I to IV), positions, decision.
- Status: live; www.dol.gov answers 403 to python-requests and to browser-like agents, 200 to plain curl
- Tables (431,577 rows): `titles/resolver_exact`, `titles/resolver_grams`, `titles/seniority_evidence`, `companies/lca_entities`, `companies/lca_pay`, `companies/lca_trend`, `market/lca_soc_area`, `market/lca_soc_trend`
- Raw files: `data/sources/dol_oflc/` (2.26 GB downloaded, 232.9 MB kept on disk)
- Note: 3.31 million unique cases after removing repeats across cumulative files. Filings received before 2022-07-01 carry SOC 2010 codes and are moved to SOC 2018 through the O*NET crosswalks, by job title where a code split. The xlsx archives are parsed once into gzip extracts and deleted.

#### DOL OFLC PERM disclosure data

- URL: https://www.dol.gov/agencies/eta/foreign-labor/performance
- Gives: Permanent labor certifications: employer, job title, SOC code, offered wage, required education and months of experience.
- Status: live
- Tables (297,070 rows): `titles/resolver_exact`, `titles/resolver_grams`, `titles/seniority_evidence`, `companies/lca_entities`
- Raw files: `data/sources/dol_oflc/` (519.0 MB downloaded, 38.0 MB kept on disk)
- Note: 0.76 million unique cases. The FY2024 file on the new form (PERM_Disclosure_Data_New_Form_FY2024_Q4) has no SOC column, so its 22,136 cases add employer evidence only.

#### O*NET 31.0 job titles, reported titles and crosswalks

- URL: https://www.onetcenter.org/database.html
- Gives: Job Titles (alternate titles per occupation), Sample of Reported Titles, Occupation Data, and the crosswalks O*NET-SOC 2010 to 2019 and 2019 to SOC 2018.
- Status: live
- Tables (293,062 rows): `titles/resolver_exact`, `titles/resolver_grams`
- Raw files: `data/sources/onet_titles/` (16.5 MB downloaded, 16.5 MB kept on disk)
- Note: O*NET 31.0 renamed Alternate Titles.txt to Job Titles.txt; the fetcher accepts both.

#### BLS SOC 2018 structure, direct match title file and 2010 to 2018 crosswalk

- URL: https://www.bls.gov/soc/2018/
- Gives: The 867 detailed occupations with their broad, minor and major groups; the job titles BLS assigns to exactly one occupation; the SOC 2010 to 2018 crosswalk.
- Status: live, fetched through web.archive.org
- Tables (111,053 rows): `titles/soc_groups`, `titles/resolver_exact`
- Raw files: `data/sources/bls_soc/` (743 KB downloaded, 743 KB kept on disk)
- Note: The occupation stage downloaded the same files into data/sources/bls_soc; they are read from there and not counted in this section's total.

#### Census 2022 Alphabetical Index of Occupations

- URL: https://www2.census.gov/programs-surveys/demo/guidance/industry-occupation/
- Gives: The job titles Census coders assign to each Census occupation code, joined to SOC through the occupation stage's 2018 Census code crosswalk.
- Status: live
- Tables (293,062 rows): `titles/resolver_exact`, `titles/resolver_grams`
- Raw files: `data/sources/census_occ/` (1.2 MB downloaded, 1.2 MB kept on disk)
- Note: Lowest authority weight of the title lists: its titles are short and industry-dependent (press assistant means a printing press). The files sit in data/sources/census_occ beside the occupation stage's crosswalk.

#### Census ACS 2024 public sample of occupation write-ins

- URL: https://www2.census.gov/programs-surveys/demo/guidance/industry-occupation/pub-io-write-ins-acs2024.xlsx
- Gives: 10,360 job titles as survey respondents wrote them, each with the occupation code Census staff assigned. Not used for training: it is the independent benchmark and the second calibration of the resolver.
- Status: live
- Tables (2 rows): `titles/resolver_eval`, `titles/resolver_spec`
- Raw files: `data/sources/census_occ/` (572 KB downloaded, 572 KB kept on disk)

### Degrees and schools

#### The site's school and program index

- URL: data/work/ipeds, data/src/schools, data/src/cip (project files built from NCES IPEDS 2024)
- Gives: UNITID, program name and level with CIP 2020 codes, through the same merge that writes data/dist.
- Status: local, no request
- Tables (189,938 rows): `degrees/school_programs`, `degrees/program_names`, `degrees/cip_codes`

#### Occupation-stage tables (ACS PUMS majors by occupation, NCES CIP to SOC crosswalk, New York Fed majors)

- URL: data/engine/stage/occ (see the occupation section)
- Gives: Share of degree holders by occupation, recent graduates and all, and the official CIP to SOC links; joined here into one fit table.
- Status: local, no request
- Tables (111,512 rows): `degrees/cip_soc_fit`
- Note: The 603 MB PUMS file was downloaded once by this stage as well and deleted when the occupation stage staged the same counts.

### Companies

#### SEC EDGAR: company tickers, submissions, XBRL company facts, full-text search

- URL: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- Gives: Registrant identity (CIK, tickers, exchange, SIC, EIN, state, former names), filings since 2022 with 8-K item 2.05, tagged facts (employees, revenue, R&D, restructuring and severance charges, positions eliminated), and counts of filings that mention workforce reductions with and without artificial intelligence.
- Status: gated on a declared contact: no request is made unless .sec-user-agent exists. The file was present on 2026-11-30, so the ingester ran, under 7 requests a second
- Tables (94,355 rows): `companies/identity`, `companies/edgar_identity`, `companies/edgar_facts`, `companies/edgar_events`, `companies/edgar_fulltext`
- Raw files: `data/sources/sec_edgar/` (3.77 GB downloaded, 85.6 MB kept on disk)
- Note: Responses are cut down to the fields used right after parsing (company facts are 3 to 8 MB each), so 2.8 GB downloaded keeps under 100 MB on disk. The contact string is passed to curl through a private config file and is never written to a log, a cache sidecar or a staged table; check.py scans for it.

#### Wikidata

- URL: https://www.wikidata.org/w/api.php
- Gives: For companies with no SEC record: official name, aliases, headquarters, industry, employees, ticker, CIK, parent and subsidiaries, through wbsearchentities and wbgetentities; headquarters state through the query service.
- Status: live but throttled: a client that carries no contact in its User-Agent gets HTTP 429 after a few requests. The lookup honors Retry-After and manages about ten companies a minute, so the first run (two hours) covered the 1,150 heaviest companies of 4,996; each refresh spends up to 20 minutes (JHC_WIKIDATA_MINUTES) and continues from the cache
- Tables (17,347 rows): `companies/identity`, `companies/aliases`
- Raw files: `data/sources/wikidata/` (7.3 MB downloaded, 7.3 MB kept on disk)

#### WARN notices: APVentureEngine/warn-act-notices

- URL: https://github.com/APVentureEngine/warn-act-notices
- Gives: WARN layoff notices compiled from state labor department pages: employer, city, county, dates, workers affected, type.
- Status: live; last pushed 2026-09-25
- Tables (102,586 rows): `market/warn_notices`, `place/warn_state_monthly`, `companies/warn`, `companies/warn_summary`
- Raw files: `data/sources/warn_open/` (8.9 MB downloaded, 8.9 MB kept on disk)

#### WARN notices: bilalahamad0/warn

- URL: https://github.com/bilalahamad0/warn
- Gives: A daily-updated national WARN file (warn_national.json) from state pages.
- Status: live; updated 2026-11-30
- Tables (102,586 rows): `market/warn_notices`, `place/warn_state_monthly`, `companies/warn`, `companies/warn_summary`
- Raw files: `data/sources/warn_monitor/` (17.8 MB downloaded, 17.8 MB kept on disk)

#### California EDD WARN report

- URL: https://edd.ca.gov/en/jobs_and_training/layoff_services_warn
- Gives: California notices for the current program year, first-party.
- Status: live
- Tables (78,973 rows): `market/warn_notices`
- Raw files: `data/sources/warn_ca/` (75 KB downloaded, 75 KB kept on disk)
- Note: Used to check the two compilations for California and to settle processed date against notice date when they disagree.

#### Public job boards: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee

- URL: https://boards-api.greenhouse.io ; https://api.lever.co/v0/postings ; https://api.ashbyhq.com/posting-api ; https://api.smartrecruiters.com ; https://apply.workable.com ; https://<company>.recruitee.com/api/offers
- Gives: Every open posting on a company's public board: title, location, department, posted date and the description text. Each posting is resolved to an occupation and a seniority level; the description is reduced to a flag for AI mentions and not kept.
- Status: live, all six keyless
- Tables (74,327 rows): `companies/ats_boards`, `companies/ats_postings`, `companies/ats_positions`, `companies/ats_summary`
- Raw files: `data/sources/ats/` (18.1 MB downloaded, 18.1 MB kept on disk)
- Note: Raw responses are not kept: each board is reduced on arrival to titles, locations, dates and an AI-mention flag, so the size shown is what is on disk. A fetched board is kept for two days, so a re-run the same day asks nothing; one connection per host, at most two requests a second. A board is tied to a company only when the board's own display name equals a known name of the company.

#### Common Crawl URL index

- URL: https://index.commoncrawl.org
- Gives: URLs under the job board hosts in the CC-MAIN-2026-47 crawl, read for board tokens only (no page content).
- Status: live but flaky: frequent 503 and timeouts, retried with backoff. It holds no Lever boards
- Tables (320 rows): `companies/ats_boards`
- Raw files: `data/sources/ats/` (15.9 MB downloaded, 15.9 MB kept on disk)

#### Community lists of new-graduate roles and internships

- URL: https://github.com/vanshb03/New-Grad-2027 ; https://github.com/vanshb03/Summer2027-Internships
- Gives: Entry-level openings by company with title, location, date added and whether still open.
- Status: live; both pushed 2026-11-30
- Tables (7,606 rows): `companies/entry_listings`, `companies/entry_listings_summary`
- Raw files: `data/sources/entry_listings/` (3.3 MB downloaded, 3.3 MB kept on disk)
- Note: Found during this build. Volunteer-curated and tilted to software, data, quantitative finance and product roles.

### Market

#### Census Business Trends and Outlook Survey: AI questions

- URL: https://www.census.gov/hfp/btos/data_downloads
- Gives: Share of firms using AI now and expecting to in six months, every two weeks since September 2023, by sector, state, the 25 largest metros and firm size; from 2026, effects of AI on headcount and hiring. Read from the xlsx downloads and the BTOS API.
- Status: live
- Tables (56,700 rows): `market/btos_ai`, `market/btos_ai_latest`, `market/industry_signals`, `market/sector_signals`, `place/states`, `place/metros`
- Raw files: `data/sources/census_btos/` (22.5 MB downloaded, 22.5 MB kept on disk)
- Note: The question changed in late 2025 from use in producing goods or services to use in any business function, which lifts the level; the two wordings are kept apart.

#### Census BTOS AI supplement

- URL: https://www.census.gov/hfp/btos/downloads/AI_Supplement_Table.xlsx
- Gives: One-time supplement: AI use by business function, tasks AI performs, effects on employment, by sector, state and size.
- Status: live; file dated 2026-11-18
- Tables (6,885 rows): `market/btos_ai_supplement`
- Raw files: `data/sources/census_btos/` (895 KB downloaded, 895 KB kept on disk)

#### Indeed Hiring Lab: job postings tracker, AI tracker, wage tracker

- URL: https://github.com/hiring-lab/job_postings_tracker ; https://github.com/hiring-lab/ai-tracker ; https://github.com/hiring-lab/indeed-wage-tracker
- Gives: Daily index of job postings on Indeed (1 February 2020 = 100) for the US, 47 occupation sectors, states and metros; share of US postings that mention AI; posted wage growth by sector.
- Status: live
- Tables (58,232 rows): `market/indeed_sector_monthly`, `market/indeed_sector_latest`, `market/indeed_sector_soc`, `market/indeed_us_monthly`, `place/indeed_place_monthly`, `place/indeed_place_latest`
- Raw files: `data/sources/indeed_hiring_lab/` (75.9 MB downloaded, 75.9 MB kept on disk)
- Note: Indeed sectors are occupation groups with no published SOC crosswalk; market/indeed_sector_soc is built by hand from the sector names and Indeed's example titles.

#### Challenger, Gray & Christmas job cut reports

- URL: https://www.challengergray.com/blog/category/job-cuts-report/
- Gives: Announced job cuts by month, industry, state and stated reason, with the count employers attributed to artificial intelligence.
- Status: live
- Tables (2,056 rows): `market/challenger_monthly`, `market/challenger_industry_monthly`, `market/challenger_reason_monthly`, `place/challenger_state_monthly`
- Raw files: `data/sources/challenger/` (28.2 MB downloaded, 28.2 MB kept on disk)
- Note: Read from the tables of each report PDF with pdftotext; every month is checked against the totals the report prints.

#### BLS Job Openings and Labor Turnover Survey

- URL: https://download.bls.gov/pub/time.series/jt/
- Gives: Job openings, hires, quits, layoffs and discharges: levels and rates by industry (national) and by state (total nonfarm), monthly.
- Status: live, fetched through web.archive.org (capture of 2026-11-15)
- Tables (10,707 rows): `market/jolts_industry_monthly`, `market/jolts_industry_latest`, `place/jolts_state_monthly`, `market/industry_signals`, `market/sector_signals`, `place/states`
- Raw files: `data/sources/bls_jolts/` (33.1 MB downloaded, 33.1 MB kept on disk)

#### BLS Local Area Unemployment Statistics

- URL: https://download.bls.gov/pub/time.series/la/ ; https://api.bls.gov/publicAPI/v1/timeseries/data/
- Gives: Unemployment rate and labor force: metropolitan areas from the flat file, states from the keyless API.
- Status: metro file through web.archive.org (capture of 2026-10-12); states through the BLS API v1, live
- Tables (52,142 rows): `place/laus_metro_monthly`, `place/laus_state_monthly`, `place/states`, `place/metros`
- Raw files: `data/sources/bls_laus/` (40.4 MB downloaded, 40.4 MB kept on disk)
- Note: The API allows 25 queries a day without a key; a refresh uses three. The capture of the all-states file was cut off at 5 MB, which is why states come from the API.

#### BLS Quarterly Census of Employment and Wages, open data

- URL: https://data.bls.gov/cew/data/api/
- Gives: Employment, wages and establishments by industry and ownership for the US and every state, and totals for metropolitan areas: the latest quarter and six annual averages.
- Status: live, direct (data.bls.gov is not gated)
- Tables (63,694 rows): `market/qcew_industry_area`, `market/qcew_industry_annual`, `market/industry_signals`, `market/sector_signals`, `place/states`, `place/metros`
- Raw files: `data/sources/bls_qcew/` (368.2 MB downloaded, 12.1 MB kept on disk)
- Note: Chosen over CES: it is a complete count, is published by state at four-digit industries, and its files are open, while the CES flat files sit on the gated download host. Industry slices carry no metropolitan rows below all industries.

#### DOL ETA weekly unemployment insurance claims (ETA 539)

- URL: https://oui.doleta.gov/unemploy/csv/ar539.csv
- Gives: Initial and continued claims and the insured unemployment rate by state and week.
- Status: live
- Tables (21,062 rows): `place/ui_claims_state_weekly`, `place/states`
- Raw files: `data/sources/dol_ui/` (12.9 MB downloaded, 12.9 MB kept on disk)

#### Census NAICS 2022 codes and 2017 to 2022 concordance

- URL: https://www.census.gov/naics/
- Gives: Every NAICS code and title, and the successors of 2017 codes that older filings still use.
- Status: live
- Tables (2,434 rows): `market/naics_map`, `market/sector_map`
- Raw files: `data/sources/census_naics/` (139 KB downloaded, 139 KB kept on disk)

### Place

#### Census geography: state, county and place codes, CBSA delineation, population estimates

- URL: https://www2.census.gov/geo/docs/reference/ ; https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/ ; https://www2.census.gov/programs-surveys/popest/datasets/
- Gives: State and county FIPS codes, places by county, the July 2023 metropolitan and micropolitan delineation with principal cities, and 2025 population estimates for cities and counties.
- Status: live
- Tables (31,778 rows): `place/states`, `place/metros`, `place/place_names`
- Raw files: `data/sources/census_geo/` (18.5 MB downloaded, 18.5 MB kept on disk)

#### Internet Archive Wayback Machine

- URL: https://web.archive.org
- Gives: The route to BLS flat files: the closest capture of each file, with the capture time recorded beside the download.
- Status: live

### Employers outside the company index

#### NCES IPEDS institutional characteristics (HD2024), read for employer names

- URL: https://nces.ed.gov/ipeds/datacenter/data/HD2024.zip
- Gives: Every postsecondary institution with its name, aliases, state and level, so a typed college or university is recognised as an employer.
- Status: local, already downloaded for the school index
- Tables (45,363 rows): `companies/employers`, `companies/employer_aliases`
- Note: Read from data/vendor/ipeds; no request is made.

#### CMS Hospital General Information

- URL: https://data.cms.gov/provider-data/dataset/xubh-q36u
- Gives: Every Medicare-registered hospital with its name and state.
- Status: live
- Tables (25,365 rows): `companies/employers`
- Raw files: `data/sources/employers/` (1.4 MB downloaded, 1.4 MB kept on disk)
- Note: Names are upper case in the source and title-cased when staged.

#### Federal Register agency list

- URL: https://www.federalregister.gov/api/v1/agencies
- Gives: Federal departments and agencies with short names and parents.
- Status: live
- Tables (45,363 rows): `companies/employers`, `companies/employer_aliases`
- Raw files: `data/sources/employers/` (679 KB downloaded, 679 KB kept on disk)

#### Census Gazetteer 2024, unified school districts

- URL: https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/
- Gives: Every unified school district with its state.
- Status: live
- Tables (45,363 rows): `companies/employers`, `companies/employer_aliases`
- Raw files: `data/sources/employers/` (447 KB downloaded, 447 KB kept on disk)

#### Census 2020 ZCTA to county relationship file

- URL: https://www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_county20_natl.txt
- Gives: ZIP code tabulation areas with the counties they cross and the land in each, so a typed ZIP code finds a county, state and metro.
- Status: live
- Tables (33,642 rows): `place/zip_codes`
- Raw files: `data/sources/census_geo/` (6.5 MB downloaded, 6.5 MB kept on disk)

### Dead, gated, or looked at and not used

| Source | Status | What was tried |
|---|---|---|
| www.bls.gov and download.bls.gov, direct | gated | Every request from this host answers 403 with a generic client. BLS asks automated clients to carry a contact address, which this project does not send. Flat files come from Wayback captures, state unemployment from the keyless API v1, QCEW from data.bls.gov. Setting JHC_BLS_USER_AGENT switches the fetchers to direct. |
| BLS Current Employment Statistics by industry and state | not fetched | The task allowed QCEW or CES. The CES flat files (ce, sm) are on the gated download host; QCEW is open, a complete count and published at four-digit industries by state, so it is staged instead. |
| BLS la.data.3.AllStatesS (state unemployment flat file) | truncated capture | The Wayback capture ends at 5 MB. Replaced by three API v1 calls. |
| FRED (St. Louis Fed) | excluded | The API needs a key and the terms forbid scraping the site; every series wanted is at its first-party source. |
| Census Data API (api.census.gov) | gated | Returns the Missing Key page for keyless calls on 2026-11-30. Populations come from the static population estimate files. |
| Texas Workforce Commission WARN page | blocked | Refuses automated clients. Texas notices come from the APVentureEngine compilation, last refreshed 2026-09-24. |
| bchaps1999/warn-notice-register (research notes) | not found | The repository answers 404. |
| Indeed Hiring Lab generative AI postings file | dead link | Named in the ai-tracker README; not in the repository (404). The AI share staged is the national series of AI_posting.csv. |
| Lever boards in Common Crawl | absent | The index returns no captures under jobs.lever.co. Lever boards are found by trying a company's name forms against the Lever API, which answers 404 for a board that does not exist. |
| SimplifyJobs New-Grad-Positions and Summer internship lists | live, not used | The largest lists of their kind (17,616 listings in the internship file alone), but the repositories carry no license. The MIT-licensed vanshb03 lists are staged instead. |
| USCIS H-1B Employer Data Hub | blocked | 403 from this host for the page and for an export file. The LCA disclosure data covers the same employers in more detail. |
| OPM Federal Workforce Data (data.opm.gov) | live, not ingested | Monthly record-level files of federal employment, accessions and separations. The page source holds no file URL: downloads are started inside a web application. Worth a manual pull for the government sector. |
| OPM FedScope | blocked | 403 from this host. |
| Hacker News Who is hiring threads (Algolia API) | live, not ingested | Keyless and current, but free text: tying a comment to a company and a position is not reliable enough for a named fact. |
| NASDAQ Trader symbol directory | timed out | The request timed out. SEC company_tickers_exchange.json carries the same listing data. |
| GLEIF LEI API | live, not used | Reachable and keyless. Legal entity identifiers add nothing once a company is matched to SEC or Wikidata. |
| LinkedIn, Glassdoor, X, Reddit | out | Their terms forbid automated access. |

## What the engine compiles and serves (engine)

The engine makes no request to any outside host. `scripts/engine/compile.mjs` reads the staged tables of the two sections above, checks each against its manifest, and writes one set of read-only binary snapshots under `data/engine/store/`; the running service loads the set named in `data/engine/store/CURRENT` and swaps to a new one within two seconds of that file changing. `scripts/ingest/refresh.sh` runs the whole chain: fetch, stage, check, compile, gate, swap. This section is rewritten by `scripts/engine/sources_md.mjs` from the published set, so it describes what is being served.

Published set: `ref-20261130-26b3614c`, as of 2026-11-30, 21 tables, 37.83 MB, compiled from 65 of the 174 staged tables. Occupation stage generated 2026-11-30T13:29:35Z; entities stage generated 2026-11-30T13:45:24Z. Compiler warnings: none.

Sources behind the two stages, by status in the tables above: 46 fetched directly, 9 fetched through the Wayback Machine because the publisher blocks unattended clients, 2 local project files, 1 gated and not fetched.

### Source lines a visitor sees

Every reason in a score response names its source and the date of the data. The date is the `source_date` of the staged table named here, read at compile time.

| Line shown | Dated from staged table | Date shown |
|---|---|---|
| BLS Occupational Employment and Wage Statistics | `occ/oews_national` | May 2025 |
| DOL prevailing wage levels | `occ/oflc_wage_levels` | 1 July 2026 |
| O*NET 31.0 | `occ/onet_tasks` | August 2026 |
| Eloundou et al., GPTs are GPTs task ratings | `occ/x_eloundou_task` | March 2023 |
| Anthropic, What work can robots do | `occ/aei_robot_task` | 30 September 2026 |
| Seven published exposure measures, reconciled | `occ/exposure_occ` | 30 November 2026 |
| IMF complementarity method on O*NET 31.0 | `occ/complementarity` | 2026-08 |
| BLS Employment Projections 2025-35 | `occ/ep_occupations` | 27 August 2026 |
| METR time horizons | `occ/metr_horizons` | 8 September 2026 |
| OpenRouter list prices | `occ/model_prices` | 30 November 2026 |
| METR agent runs | `occ/metr_token_bins` | 6 March 2026 |
| Epoch AI benchmarking hub | `occ/epoch_benchmarks` | 30 November 2026 |
| Anthropic Economic Index | `occ/aei_occ` | May 2026 |
| Anthropic, Labor market impacts of AI | `occ/aei_job_exposure` | 5 March 2026 |
| Census Business Trends and Outlook Survey | `ent/market/btos_ai_latest` | 1 November 2026 |
| State WARN notices | `ent/companies/warn_summary` | 19 November 2026 |
| SEC EDGAR filings | `ent/companies/edgar_fulltext` | 30 November 2026 |
| DOL labor condition applications | `ent/companies/lca_pay` | FY2026 Q4 |
| Public job boards | `ent/companies/ats_summary` | 30 November 2026 |
| Community new-graduate and internship lists | `ent/companies/entry_listings_summary` | 30 November 2026 |
| BLS Local Area Unemployment Statistics | `ent/place/laus_state_monthly` | October 2026 |
| Indeed Hiring Lab postings tracker | `ent/market/indeed_sector_latest` | 13 November 2026 |
| Census American Community Survey microdata | `occ/acs_major_occ` | 2024 |
| New York Fed, Labor Market for Recent College Graduates | `occ/nyfed_majors` | 2024 |
| College Scorecard | `occ/scorecard_fos` | 15 October 2026 |
| BLS Current Population Survey | `occ/cps_young_trend` | 2025 |
| BLS Occupational Requirements Survey | `occ/ors_key` | 2025 |
| BLS Current Population Survey, licensing | `occ/cps_licensing` | 2025 |
| NCES IPEDS completions and BLS projected openings | `occ/soc_grad_supply` | June 2024 |
| DOL labor condition applications by title level | `ent/titles/seniority_evidence` | FY2026 Q4 |

### Staged tables compiled into the published set

| Staged table | Rows read | Size | Source date |
|---|---|---|---|
| `occ/occupations` | 867 | 0.17 MB | 2026-11-30 |
| `occ/soc` | 1,447 | 0.31 MB | 2018-01 (definitions updated 2020-04-15) |
| `occ/x_eloundou_task` | 19,265 | 0.59 MB | 2023-03 |
| `occ/onet_tasks` | 18,838 | 3.75 MB | 2026-08 |
| `occ/cost_test_task` | 18,838 | 5.05 MB | 2026-11-30 |
| `occ/exposure_occ` | 867 | 0.23 MB | 2026-11-30 |
| `occ/complementarity` | 786 | 0.04 MB | 2026-08 (O*NET 31.0) |
| `occ/cost_test_occ` | 798 | 0.17 MB | 2026-11-30 |
| `occ/ep_occupations` | 1,112 | 0.19 MB | 2026-08-27 |
| `occ/ep_factors` | 935 | 0.23 MB | 2026-08-27 |
| `occ/oews_national` | 1,394 | 0.15 MB | 2025-05 |
| `occ/ors_key` | 248 | 0.03 MB | 2025 |
| `occ/cps_licensing` | 30 | 0.00 MB | 2025 |
| `occ/cps_young_trend` | 563 | 0.07 MB | 2025 |
| `occ/soc_grad_supply` | 676 | 0.04 MB | 2024-06 |
| `occ/aei_occ` | 6,885 | 0.61 MB | 2026-05 |
| `ent/market/lca_soc_trend` | 610 | 0.04 MB | FY2026 Q4 |
| `ent/market/indeed_sector_latest` | 47 | 0.01 MB | 2026-11-13 |
| `ent/market/indeed_sector_soc` | 867 | 0.06 MB | 2026-11-13 |
| `occ/oflc_areas` | 530 | 0.02 MB | 2026-07-01 |
| `occ/oews_metro` | 198,712 | 24.14 MB | 2025-05 |
| `occ/oflc_wage_levels` | 447,681 | 20.34 MB | 2026-07-01 |
| `occ/oews_state` | 37,408 | 4.33 MB | 2025-05 |
| `ent/titles/seniority_evidence` | 7 | 0.00 MB | FY2026 Q4 |
| `ent/titles/role_map` | 15,308 | 4.69 MB | 2026-11-30 |
| `ent/titles/resolver_exact` | 111,181 | 7.76 MB | FY2026 Q4 |
| `ent/titles/resolver_grams` | 184,284 | 12.56 MB | FY2026 Q4 |
| `ent/titles/resolver_spec` | 1 | 0.10 MB | FY2026 Q4 |
| `ent/titles/seniority_rules` | 1 | 0.02 MB | FY2026 Q4 |
| `ent/market/btos_ai_latest` | 106 | 0.02 MB | 2026-11-01 |
| `ent/market/naics_map` | 2,386 | 0.18 MB | 2022 |
| `ent/market/sector_map` | 48 | 0.01 MB | 2022 |
| `ent/market/industry_signals` | 2,386 | 0.41 MB | 2026-11-01 |
| `ent/market/sector_signals` | 10 | 0.00 MB | 2026-11-01 |
| `ent/companies/identity` | 4,996 | 0.98 MB | 2026-11-30 |
| `ent/companies/warn_summary` | 1,688 | 0.10 MB | 2026-11-19 |
| `ent/companies/edgar_identity` | 1,281 | 0.27 MB | 2026-11-30 |
| `ent/companies/edgar_fulltext` | 3,843 | 0.24 MB | 2026-11-30 |
| `ent/companies/edgar_events` | 65,663 | 5.37 MB | 2026-11-30 |
| `ent/companies/edgar_facts` | 18,572 | 2.48 MB | 2026-11-30 |
| `ent/companies/ats_summary` | 291 | 0.04 MB | 2026-11-30 |
| `ent/companies/entry_listings_summary` | 816 | 0.03 MB | 2026-11-30 |
| `ent/companies/lca_trend` | 71,376 | 4.23 MB | FY2026 Q4 |
| `ent/companies/lca_pay` | 42,008 | 9.71 MB | FY2026 Q4 |
| `ent/companies/ats_positions` | 11,577 | 0.57 MB | 2026-11-30 |
| `ent/companies/aliases` | 12,351 | 0.47 MB | 2026-11-30 |
| `ent/place/states` | 51 | 0.02 MB | 2026-11-30 |
| `occ/aei_state` | 204 | 0.01 MB | 2026-05 |
| `ent/place/metros` | 935 | 0.10 MB | 2026-11-30 |
| `ent/place/place_names` | 22,084 | 1.21 MB | 2025 |
| `ent/degrees/cip_codes` | 2,325 | 0.16 MB | 2024 |
| `occ/nyfed_majors` | 74 | 0.00 MB | 2024 |
| `occ/cip_nyfed` | 2,144 | 0.06 MB | 2026-11-30 |
| `ent/degrees/school_programs` | 183,041 | 11.94 MB | 2024 |
| `ent/degrees/program_names` | 4,572 | 0.27 MB | 2024 |
| `ent/degrees/cip_soc_fit` | 111,512 | 8.80 MB | 2024 |
| `occ/scorecard_fos` | 75,190 | 5.52 MB | 2026-10-15 |
| `occ/scorecard_fos_national` | 1,680 | 0.13 MB | 2026-10-15 |
| `occ/scorecard_institution` | 6,272 | 0.66 MB | 2026-11-02 |
| `occ/params` | 1 | 0.01 MB | 2026-11-30 |
| `occ/model_tiers` | 3 | 0.00 MB | 2026-11-30 |
| `occ/capability_frontier` | 803 | 0.04 MB | 2026-11-30 |
| `occ/metr_horizons` | 59 | 0.01 MB | 2026-09-08 |
| `occ/epoch_eci` | 263 | 0.02 MB | 2026-11-20 |
| `occ/model_price_history` | 2,164 | 0.17 MB | 2026-11-30 |

### Compiled tables

| Table | Rows | Size |
|---|---|---|
| `occ` | 989 | 0.50 MB |
| `wage` | 530 | 5.15 MB |
| `roles` | 15,308 | 1.13 MB |
| `exact` | 111,181 | 5.45 MB |
| `grams` | 184,284 | 9.38 MB |
| `titlespec` | 867 | 0.05 MB |
| `industry` | 2,397 | 0.39 MB |
| `company` | 4,996 | 1.28 MB |
| `companytrend` | 11,896 | 0.53 MB |
| `companypay` | 42,008 | 2.26 MB |
| `companyopenings` | 2,297 | 0.06 MB |
| `state` | 51 | 0.01 MB |
| `metro` | 935 | 0.07 MB |
| `placename` | 22,058 | 0.91 MB |
| `cip` | 2,325 | 0.17 MB |
| `major` | 74 | 0.00 MB |
| `program` | 179,783 | 4.14 MB |
| `fit` | 111,512 | 3.87 MB |
| `fos` | 68,980 | 1.87 MB |
| `school` | 6,391 | 0.59 MB |
| `model` | 3 | 0.01 MB |

### Staged and not read by the compiler

109 staged tables are not read directly. They are inputs to staged tables that are read (the per-measure exposure files behind `occ/exposure_occ`, the task files behind `occ/cost_test_task`, the monthly series behind the latest-period tables), history kept so a trend can be drawn later, or evidence for the write-up: `occ/acs_fod`, `occ/acs_major`, `occ/acs_major_occ`, `occ/aei_job_exposure`, `occ/aei_major`, `occ/aei_overall`, `occ/aei_robot_occ`, `occ/aei_robot_task`, `occ/aei_state_major`, `occ/aei_task`, `occ/aei_task_penetration`, `occ/agent_cost_evidence`, `occ/cip_soc`, `occ/cps_occ_age`, `occ/cps_union`, `occ/ep_education_pay`, `occ/ep_industries`, `occ/ep_matrix`, `occ/ep_skills`, `occ/epoch_benchmarks`, `occ/exposure_group`, `occ/exposure_task`, `occ/gdpval_occ`, `occ/halluc_vectara`, `occ/halluc_vectara_history`, `occ/ipeds_completions`, `occ/ipeds_completions_state`, `occ/litellm_prices`, `occ/lmarena_agent`, `occ/lmarena_agent_history`, `occ/lmarena_text`, `occ/lmarena_text_history`, `occ/metr_fits`, `occ/metr_token_bins`, `occ/model_prices`, `occ/nyfed_series`, `occ/nyfed_wages`, `occ/occ_work_context`, `occ/oews_areas`, `occ/oews_industry`, `occ/oews_naics`, `occ/oews_occ`, `occ/oflc_area_county`, `occ/onet_dwa`, `occ/onet_education`, `occ/onet_element_ref`, `occ/onet_elements`, `occ/onet_emerging_tasks`, `occ/onet_occupations`, `occ/onet_related`, `occ/onet_software`, `occ/onet_task_dwa`, `occ/onet_titles`, `occ/onet_work_context`, `occ/onet_work_context_ref`, `occ/ors`, `occ/ors_estimates`, `occ/soc2010_soc2018`, `occ/soc_census`, `occ/soc_nem`, `occ/soc_oews`, `occ/soc_titles`, `occ/x_dingel_neiman_occ`, `occ/x_eisfeldt_occ`, `occ/x_eloundou_occ`, `occ/x_felten_geo`, `occ/x_felten_industry`, `occ/x_felten_occ`, `occ/x_ilo_isco`, `occ/x_ilo_occ`, `occ/x_msft_iwa`, `occ/x_msft_occ`, `occ/x_msft_physical_task`, `occ/x_prellm_occ`, `occ/x_workbank_task`, `occ/x_yale_effects`, `occ/x_yale_occ`, `ent/companies/ats_boards`, `ent/companies/ats_postings`, `ent/companies/entry_listings`, `ent/companies/lca_entities`, `ent/companies/warn`, `ent/market/btos_ai`, `ent/market/btos_ai_supplement`, `ent/market/challenger_industry_monthly`, `ent/market/challenger_monthly`, `ent/market/challenger_reason_monthly`, `ent/market/indeed_sector_monthly`, `ent/market/indeed_us_monthly`, `ent/market/jolts_industry_latest`, `ent/market/jolts_industry_monthly`, `ent/market/lca_soc_area`, `ent/market/qcew_industry_annual`, `ent/market/qcew_industry_area`, `ent/market/warn_notices`, `ent/place/challenger_state_monthly`, `ent/place/indeed_place_latest`, `ent/place/indeed_place_monthly`, `ent/place/jolts_state_monthly`, `ent/place/laus_metro_monthly`, `ent/place/laus_state_monthly`, `ent/place/ui_claims_state_weekly`, `ent/place/warn_state_monthly`, `ent/titles/heldout_writeins`, `ent/titles/resolver_eval`, `ent/titles/resolver_vectors`, `ent/titles/soc_census`, `ent/titles/soc_groups`, `ent/titles/spotcheck`.

### Cadence

No timer or service is installed. The cadence each source deserves is in the Refresh column of the two tables above. In practice: `scripts/ingest/refresh.sh daily` once a day covers model prices, capability measurements, layoff notices, filings and postings; `scripts/ingest/refresh.sh` (everything) once a week picks up the weekly and monthly series; the entities stage re-downloads each file when its own maximum age has passed (a day for layoff notices and listings, a week for filings, longer for the rest); the occupation stage always re-downloads prices and capability measurements and keeps every other file until a run with `--fresh`, so run `scripts/ingest/refresh.sh --fresh` when a publisher releases (wages each spring, projections and O*NET in late August, completions and the Scorecard in autumn). Each run ends at the gate: a compiled set that breaks more than five of the ninety sanity cases, reorders the five named positions, or moves positions by more than four points on average stays unpublished until someone reads the printed moves and reruns with `--force`.
