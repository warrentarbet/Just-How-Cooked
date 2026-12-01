import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

BASE = 'https://www.bls.gov/soc/2018/'
FILES = ['soc_structure_2018.xlsx', 'soc_2018_definitions.xlsx', 'soc_2018_direct_match_title_file.xlsx', 'soc_2010_to_2018_crosswalk.xlsx']
ISCO = 'https://www.bls.gov/soc/ISCO_SOC_Crosswalk.xls'


def main():
    for f in FILES:
        C.fetch('bls_soc', BASE + f)
    C.fetch('bls_soc', ISCO)

    defs = {}
    for row in C.xlsx_rows(C.src_path('bls_soc', 'soc_2018_definitions.xlsx')):
        if not row or len(row) < 4:
            continue
        g, code, title, d = row[0], row[1], row[2], row[3]
        if g in ('Major', 'Minor', 'Broad', 'Detailed') and code:
            defs[str(code).strip()] = (g.lower(), C.norm_text(title), C.norm_text(d))

    rows = []
    cur = {'major': '', 'minor': '', 'broad': ''}
    for row in C.xlsx_rows(C.src_path('bls_soc', 'soc_structure_2018.xlsx')):
        if not row or len(row) < 5:
            continue
        mj, mn, br, dt, title = row[0], row[1], row[2], row[3], row[4]
        code = None
        level = None
        for v, lv in ((mj, 'major'), (mn, 'minor'), (br, 'broad'), (dt, 'detailed')):
            if v and C.SOC_RE.match(str(v).strip()):
                code = str(v).strip()
                level = lv
        if not code:
            continue
        if level == 'major':
            cur = {'major': code, 'minor': '', 'broad': ''}
        elif level == 'minor':
            cur['minor'] = code
            cur['broad'] = ''
        elif level == 'broad':
            cur['broad'] = code
        d = defs.get(code, (level, C.norm_text(title), ''))
        rows.append({
            'soc': code,
            'level': level,
            'title': C.norm_text(title),
            'major': cur['major'] if level != 'major' else '',
            'minor': cur['minor'] if level in ('broad', 'detailed') else '',
            'broad': cur['broad'] if level == 'detailed' else '',
            'definition': d[2],
        })
    n_det = sum(1 for r in rows if r['level'] == 'detailed')
    if n_det != 867:
        raise SystemExit('expected 867 detailed SOC 2018 occupations, got %d' % n_det)
    src = 'BLS SOC 2018 structure and definitions (soc_structure_2018.xlsx, soc_2018_definitions.xlsx)'
    C.stage_csv('soc', [
        C.col('soc', 'string', desc='SOC 2018 code, NN-NNNN', nullable=False),
        C.col('level', 'string', desc='major, minor, broad or detailed', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('major', 'string', desc='parent major group code'),
        C.col('minor', 'string', desc='parent minor group code'),
        C.col('broad', 'string', desc='parent broad occupation code'),
        C.col('definition', 'string', desc='official SOC definition, detailed occupations only'),
    ], rows, ['soc'], src, '2018-01 (definitions updated 2020-04-15)',
        'SOC 2018 hierarchy: 23 major groups, 98 minor groups, 459 broad occupations, 867 detailed occupations', soc_col='soc')

    m = C.load_manifest()
    if not m.get('universe'):
        m['universe'] = {'soc2018_detailed': n_det}
        C.save_manifest(m)

    trows = []
    seen = set()
    for row in C.xlsx_rows(C.src_path('bls_soc', 'soc_2018_direct_match_title_file.xlsx')):
        if not row or len(row) < 3 or not row[0] or not C.SOC_RE.match(str(row[0]).strip()):
            continue
        code = str(row[0]).strip()
        t = C.norm_text(row[2])
        k = (code, C.norm_key(t))
        if not t or k in seen:
            continue
        seen.add(k)
        trows.append({'soc': code, 'title': t, 'norm': C.norm_key(t), 'illustrative': 1 if (len(row) > 3 and str(row[3] or '').strip().lower() == 'x') else 0})
    C.stage_csv('soc_titles', [
        C.col('soc', 'string', nullable=False),
        C.col('title', 'string', desc='job title that maps to exactly one SOC 2018 detailed occupation', nullable=False),
        C.col('norm', 'string', desc='title normalized by the CONTRACT section 4 rule', nullable=False),
        C.col('illustrative', 'bool', desc='1 when the title is one of the illustrative examples in the SOC manual', nullable=False),
    ], trows, ['soc', 'norm'], 'BLS SOC 2018 Direct Match Title File', '2018-01 (updated 2020-04-15)',
        'Titles BLS assigns to exactly one detailed occupation; the highest-precision title to SOC evidence there is', soc_col='soc')

    xr = []
    for row in C.xlsx_rows(C.src_path('bls_soc', 'soc_2010_to_2018_crosswalk.xlsx')):
        if not row or len(row) < 4 or not row[0] or not C.SOC_RE.match(str(row[0]).strip()):
            continue
        xr.append({'soc2010': str(row[0]).strip(), 'title2010': C.norm_text(row[1]), 'soc2018': str(row[2]).strip(), 'title2018': C.norm_text(row[3])})
    n10 = {}
    n18 = {}
    for r in xr:
        n10[r['soc2010']] = n10.get(r['soc2010'], 0) + 1
        n18[r['soc2018']] = n18.get(r['soc2018'], 0) + 1
    for r in xr:
        r['n_2018_per_2010'] = n10[r['soc2010']]
        r['n_2010_per_2018'] = n18[r['soc2018']]
    C.stage_csv('soc2010_soc2018', [
        C.col('soc2010', 'string', nullable=False),
        C.col('title2010', 'string'),
        C.col('soc2018', 'string', nullable=False),
        C.col('title2018', 'string'),
        C.col('n_2018_per_2010', 'int', desc='how many 2018 codes this 2010 code maps to', nullable=False),
        C.col('n_2010_per_2018', 'int', desc='how many 2010 codes map to this 2018 code', nullable=False),
    ], xr, ['soc2010', 'soc2018'], 'BLS SOC 2010 to 2018 crosswalk', '2017-11',
        'Crosswalk used to carry SOC 2010 based measures (Felten AIOE, Frey-Osborne, Webb, Dingel-Neiman, ILO via ISCO) to SOC 2018', soc_col='soc2018')

    C.register_source('bls_soc', name='BLS Standard Occupational Classification 2018', url='https://www.bls.gov/soc/2018/',
        gives='SOC 2018 hierarchy and definitions, direct match title file (6,519 titles), SOC 2010 to 2018 crosswalk, ISCO-08 to SOC 2010 crosswalk',
        license='Public domain (US government work)', vintage='2018 SOC, files updated 2020-04-15', cadence='on SOC revision (next: 2028)',
        status='live, fetched through web.archive.org', files=FILES + ['ISCO_SOC_Crosswalk.xls'],
        note='www.bls.gov answers 403 to every unidentified automated client from this host; the BLS policy asks for a contact address in the User-Agent, which this project does not send. Files are taken from the Wayback Machine capture named in data/sources/bls_soc/_fetch.json. Drop a compliant User-Agent in .bls-user-agent to fetch direct.',
        tables=['soc', 'soc_titles', 'soc2010_soc2018'])


if __name__ == '__main__':
    main()
