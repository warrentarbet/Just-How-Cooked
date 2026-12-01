import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

DOC = os.path.join(C.ROOT, 'docs', 'SOURCES.md')
TITLE = '## Occupation, wage, education and AI capability sources (occupation stage)'
ORDER = ['bls_soc', 'onet', 'bls_oews', 'dol_oflc_wages', 'bls_ep', 'bls_cps', 'bls_ors', 'census_occ', 'nces_cip', 'ipeds', 'nyfed', 'scorecard', 'census_pums',
         'aei', 'gpts_are_gpts', 'felten_aioe', 'msft_working_with_ai', 'ilo_genai', 'eisfeldt_genai', 'yale_budget_lab', 'workbank', 'gdpval', 'dingel_neiman',
         'openrouter', 'litellm', 'vectara', 'metr', 'epoch', 'lmarena', 'bls_api', 'census_api']
NOT_USED = [
    ('www.bls.gov and download.bls.gov, direct', 'gated', 'Every request from this host answers 403 "bot activity that doesn\'t conform to BLS usage policy", with a default, a generic and a browser User-Agent alike. BLS asks automated clients for a contact address in the User-Agent, which this project does not send. All BLS files here come from Wayback Machine captures (the capture time is in each `_fetch.json`). Setting `JHC_BLS_USER_AGENT`, or putting a compliant User-Agent in `.bls-user-agent`, switches the fetcher to direct.'),
    ('collegescorecard.ed.gov and ed-public-download.scorecard.network, direct', 'blocked from this host', 'CloudFront answers 403 "Request blocked" with a generic and with a browser User-Agent, for the data page and for the archives. Fetched from Wayback Machine captures instead. The Scorecard API (api.data.gov) needs a key and is not used.'),
    ('Census Data API (api.census.gov)', 'gated', 'Listed as keyless in the research notes. On 2026-11-30 a plain ACS table call and the microdata tabulate endpoint both returned the "Missing Key" page. Replaced by the bulk PUMS file on www2.census.gov, which is open.'),
    ('METR "lifecycle cost horizon" (research notes: update of 2026-11-20)', 'not found', 'The time-horizons page says "no longer actively updated", last updated 2026-09-08, and its assets end at Claude Mythos Preview (2026-04-07). No cost-horizon data is on the page, in the assets or in the GitHub repository. The GPT-5.6 Sol report (2026-06-26) gives about 11 hours and says the number is not robust; the Claude Opus 5.5 report (2026-09-22) gives no horizon.'),
    ('IMF complementarity-adjusted exposure (Pizzinelli et al., WP/23/216)', 'no data file', 'The IMF publishes the method, not an occupation file. The complementarity index is replicated here from the published method on O*NET 31.0 (`complementarity`); the replication puts the minimum at the same occupation the paper names (hand cutters and trimmers).'),
    ('Webb (2020), Brynjolfsson-Mitchell-Rock SML, Frey-Osborne', 'live, second-hand', 'No first-party keyless file was found for any of the three. They are read from the comparison file OpenAI compiled for "GPTs are GPTs" (`data/autoScores.csv`, SOC 2010, MIT license) and staged in `x_prellm_occ`.'),
    ('Brookings generative AI exposure reports', 'not pursued', 'No Brookings data file was fetched; its generative AI exposure work is built on the Eloundou et al. ratings, which are staged from the primary source.'),
    ('Pew Research, exposure of occupations to AI (2023)', 'no data file found', 'A web search turned up chart pages only, no occupation-level file.'),
    ('Eisfeldt et al. firm-level exposure', 'not joinable', 'Keyed by Compustat GVKEY only; there is no keyless GVKEY to CIK or name link.'),
    ('Zenodo "Open-Data Pipeline for Measuring Occupational AI Vulnerability" (records 20629914, 20653245)', 'live, not used', 'An individual\'s replication of an adaptive-capacity index on 388 SIPP occupations; coarser than SOC and built on household wealth, which this engine does not use.'),
    ('The Budget Lab at Yale, exposure workbook: PCA consensus', 'live, used as a check only', 'Its Eisfeldt column is zero for 27 SOC 2018 occupations whose SOC 2010 mapping is many-to-many (software developers among them) and inflated for a few merged codes, so its consensus is wrong there. Compared against ours (Spearman 0.964) and not used as an input.'),
    ('Artificial Analysis', 'dead endpoint', 'https://artificialanalysis.ai/api/v2/data/llms/models answers 410 Gone ("retired on 04 Nov 2026") and points to a new data API, which was not tried. Still unconfirmed as keyless; Epoch and LMArena cover the same ground.'),
    ('Vectara HHEM-2.1-Open model weights', 'not attempted', 'Listed as identity-gated on Hugging Face in the research notes. Only needed to score our own outputs; the published leaderboard is open and staged.'),
    ('Stanford "Canaries in the Coal Mine" (ADP payroll data)', 'paper only', 'The publication page is live; the research notes record that the payroll microdata is not public and no data file was looked for beyond that. The measured entry-level signal staged instead is `cps_occ_age` and `cps_young_trend` (BLS, by occupation and age, 2019 to 2025) and `x_yale_effects`.'),
    ('NACE first-destination survey', 'not attempted', 'Member-gated; Scorecard, the New York Fed and ACS cover outcomes by field.'),
    ('Stanford AI Index, HAL (Princeton), arXiv API, Erdos Problems', 'live, not ingested', 'All four answered 200 on 2026-11-30 and were not explored further: none is needed for an occupation, price or capability table that is not already staged from its owner.'),
]


def size(n):
    if not n:
        return ''
    if n >= 1 << 20:
        return '%.1f MB' % (n / (1 << 20))
    return '%.0f KB' % (n / 1024.0)


def main():
    with open(C.REGISTRY, encoding='utf-8') as f:
        reg = json.load(f)
    ids = [i for i in ORDER if i in reg] + sorted(i for i in reg if i not in ORDER)
    with open(C.MANIFEST, encoding='utf-8') as f:
        man = json.load(f)
    lines = [TITLE, '']
    lines.append('Staged in `data/engine/stage/occ/` by `scripts/ingest/occ/`; every table is described in `MANIFEST.json` there. Refresh with `scripts/ingest/occ/refresh.sh`, validate with `scripts/ingest/occ/check.py`. Raw downloads live under `data/sources/<id>/`, each with a `_fetch.json` holding the exact URL, time, size and SHA-256 of every file. Size is what was downloaded; where less is kept on disk, the raw file was parsed once into an extract and deleted, and can be fetched again.')
    lines.append('')
    lines.append('| Source | Status | Vintage of the data | Fetched | Size | Refresh | License |')
    lines.append('|---|---|---|---|---|---|---|')
    detail = []
    total = 0
    for sid in ids:
        s = reg[sid]
        meta = C.load_meta(sid)
        files = s.get('files') or []
        got = [meta[f] for f in files if f in meta]
        if not got:
            got = list(meta.values())
        nbytes = sum(m.get('bytes') or 0 for m in got)
        fetched = max((m.get('fetched_at') or '')[:10] for m in got) if got else ''
        on_disk = C.dir_bytes(sid)
        if sid == 'ipeds':
            vend = [os.path.join(C.VENDOR, 'ipeds', f) for f in files if os.path.exists(os.path.join(C.VENDOR, 'ipeds', f))]
            nbytes = sum(os.path.getsize(v) for v in vend)
            on_disk = nbytes
            fetched = max(datetime.date.fromtimestamp(os.path.getmtime(v)).isoformat() for v in vend) if vend else ''
            got = vend
        total += nbytes
        lines.append('| %s | %s | %s | %s | %s | %s | %s |' % (s.get('name', sid), s.get('status', ''), s.get('vintage', ''), fetched, size(nbytes), s.get('cadence', ''), s.get('license', '')))
        d = ['### %s' % s.get('name', sid), '']
        d.append('- URL: %s' % s.get('url', ''))
        d.append('- Gives: %s' % s.get('gives', ''))
        if s.get('tables'):
            rows = sum(man['tables'][t]['rows'] for t in s['tables'] if t in man['tables'])
            d.append('- Tables (%s rows): %s' % (format(rows, ','), ', '.join('`%s`' % t for t in s['tables'])))
        via = sorted(set(m.get('snapshot') for m in got if isinstance(m, dict) and m.get('via')))
        if via:
            d.append('- Wayback captures used: %s to %s' % (via[0], via[-1]) if len(via) > 1 else '- Wayback capture used: %s' % via[0])
        if got:
            d.append('- Raw files: `%s` (%s downloaded, %s kept on disk)' % ('data/vendor/ipeds/' if sid == 'ipeds' else 'data/sources/%s/' % sid, size(nbytes), size(on_disk) or '0 KB'))
        if s.get('note'):
            d.append('- Note: %s' % s['note'])
        d.append('')
        detail += d
    lines.append('')
    lines.append('Downloaded in all: %s. Kept on disk: %s.' % (size(total), size(sum(C.dir_bytes(i) for i in ids))))
    lines.append('')
    lines += detail
    lines.append('### Dead, gated, or looked at and not used')
    lines.append('')
    lines.append('| Source | Status | What was tried |')
    lines.append('|---|---|---|')
    for name, status, tried in NOT_USED:
        lines.append('| %s | %s | %s |' % (name, status, tried))
    block = '\n'.join(lines).rstrip('\n') + '\n'
    text = ''
    if os.path.exists(DOC):
        with open(DOC, encoding='utf-8') as f:
            text = f.read()
    doc = text.split('\n')
    start = None
    for i, line in enumerate(doc):
        if line.strip() == TITLE:
            start = i
            break
    if start is not None:
        stop = len(doc)
        for i in range(start + 1, len(doc)):
            if doc[i].startswith('## '):
                stop = i
                break
        head = '\n'.join(doc[:start]).rstrip('\n')
        tail = '\n'.join(doc[stop:]).strip('\n')
        text = (head + '\n\n' if head else '') + block + ('\n' + tail + '\n' if tail else '')
    else:
        if not text.strip():
            text = '# Sources\n\nEvery source the backend reads: URL, what it gives, license, fetch date, size, refresh cadence and status. One section per stage owner.\n'
        text = text.rstrip('\n') + '\n\n' + block
    tmp = DOC + '.tmp.%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text if text.endswith('\n') else text + '\n')
    os.replace(tmp, DOC)
    C.log('wrote occupation section of docs/SOURCES.md:', len(ids), 'sources')


if __name__ == '__main__':
    main()
