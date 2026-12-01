import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

CPS = 'https://www.bls.gov/cps/'
AGE_FILES = [
    (2025, 'cpsaat11b_2025.xlsx', CPS + 'cpsaat11b.xlsx', None),
    (2024, 'cpsaat11b_2024.xlsx', CPS + 'cpsaat11b.xlsx', '20250201004602'),
    (2023, 'cpsaat11b_2023.xlsx', CPS + 'cpsaat11b.xlsx', '20240926213412'),
    (2022, 'cpsaat11b_2022.xlsx', CPS + 'aa2022/cpsaat11b.xlsx', None),
    (2021, 'cpsaat11b_2021.xlsx', CPS + 'aa2021/cpsaat11b.xlsx', None),
    (2020, 'cpsaat11b_2020.xlsx', CPS + 'aa2020/cpsaat11b.xlsx', None),
    (2019, 'cpsaat11b_2019.xlsx', CPS + 'aa2019/cpsaat11b.xlsx', None),
]
ORS_URL = 'https://www.bls.gov/web/ors/ors-complete-dataset.xlsx'
BANDS = ['a16_19', 'a20_24', 'a25_34', 'a35_44', 'a45_54', 'a55_64', 'a65_up']


def tkey(s):
    s = re.sub(r'\(\d+\)|\[\d+\]', '', str(s))
    return C.norm_key(s)


CENSUS_URL = 'https://www2.census.gov/programs-surveys/demo/guidance/industry-occupation/2018-occupation-code-list-and-crosswalk.xlsx'


def census_list():
    import openpyxl
    p = C.fetch('census_occ', CENSUS_URL)
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    ws = wb['2018 Census Occ Code List']
    rows = []
    for row in ws.iter_rows(min_row=1, max_col=6, values_only=True):
        vals = [c for c in row if c is not None]
        if len(vals) >= 3 and re.match(r'^\d{4}$', str(vals[1]).strip()):
            rows.append((C.norm_text(vals[0]), str(vals[1]).strip(), C.norm_text(vals[2])))
    wb.close()
    if len(rows) != 570:
        raise SystemExit('expected 570 census occupation codes, got %d' % len(rows))
    return rows


def census_map(uni):
    rows = census_list()
    assigned = {}
    titles = {}
    for t, c, s in rows:
        titles[c] = t
        if re.match(r'^\d{2}-\d{4}$', s) and s in uni:
            assigned[s] = c
    groups = []
    for t, c, s in rows:
        if re.match(r'^\d{2}-\d{3}0$', s) and s not in uni:
            pre = s[:3] + s[3:].rstrip('0')
            groups.append((-len(pre), pre, c))
    groups.sort()
    for _, pre, c in groups:
        for u in uni:
            if u.startswith(pre) and u not in assigned:
                assigned[u] = c
    pats = [(s.count('X'), t, c, s) for t, c, s in rows if 'X' in s]
    pats.sort()
    for _, t, c, s in pats:
        rx = re.compile('^' + s.replace('X', r'\d') + '$')
        for u in uni:
            if u not in assigned and rx.match(u):
                assigned[u] = c
    return assigned, titles


def cps_map():
    uni = C.soc_universe()
    assigned, titles = census_map(uni)
    by_title = {tkey(t): c for c, t in titles.items()}
    by_code = collections.defaultdict(set)
    for s, c in assigned.items():
        by_code[c].add(s)
    extra = {}
    for row in C.xlsx_rows(C.src_path('bls_ep', 'nem-occcode-cps-crosswalk.xlsx')):
        if not row or len(row) < 5 or not row[1] or not re.match(r'^\d{2}-\d{4}$', str(row[1]).strip()):
            continue
        if row[3] is None or not str(row[3]).strip().isdigit():
            continue
        cps = '%04d' % int(row[3])
        k = tkey(row[4])
        if k not in by_title and cps in titles:
            extra[k] = cps
    by_title.update(extra)
    return by_title, by_code, titles, assigned


def read_age(year, name):
    out = []
    started = False
    for row in C.xlsx_rows(C.src_path('bls_cps', name)):
        if not row or row[0] is None:
            continue
        t = str(row[0]).strip()
        if t.startswith('Total employed'):
            started = True
        if not started or len(row) < 10:
            continue
        nums = [C.fnum(c) if not (isinstance(c, str) and c.strip() in ('–', '-', '—')) else None for c in row[1:10]]
        if nums[0] is None:
            continue
        out.append((C.norm_text(re.sub(r'\(\d+\)', '', t)), nums))
    return out


def main():
    if not os.path.exists(C.src_path('bls_ep', 'nem-occcode-cps-crosswalk.xlsx')):
        C.fetch('bls_ep', 'https://www.bls.gov/emp/classifications-crosswalks/nem-occcode-cps-crosswalk.xlsx')
    for year, name, url, snap in AGE_FILES:
        C.fetch('bls_cps', url, name=name, snapshot=snap, via='wayback' if snap else None)
    for n in ('cpsaat53.xlsx', 'cpsaat42.xlsx'):
        C.fetch('bls_cps', CPS + n)

    by_title, by_code, ctitles, assigned = cps_map()
    xw = []
    for s, c in assigned.items():
        xw.append({'soc': s, 'census_code': c, 'census_title': ctitles[c], 'n_soc_in_code': len(by_code[c])})
    C.stage_csv('soc_census', [
        C.col('soc', 'string', nullable=False),
        C.col('census_code', 'string', desc='2018 Census occupation code, four digits: the occupation key of the Current Population Survey and of ACS (OCCP)', nullable=False),
        C.col('census_title', 'string', nullable=False),
        C.col('n_soc_in_code', 'int', desc='how many SOC detailed occupations share this Census occupation', nullable=False),
    ], xw, ['soc'], 'US Census Bureau, 2018 Census Occupation Code List with SOC equivalents (2019-09-26)', '2019-09-26',
        'SOC 2018 detailed occupation to the Census occupation that contains it; the bridge to every CPS and ACS table', soc_col='soc',
        notes='Exact SOC matches first, then broad-group codes, then the Census X patterns (for example 15-124X) from most to least specific.')

    arow = []
    unmatched = collections.Counter()
    for year, name, url, snap in AGE_FILES:
        check = None
        for row in C.xlsx_rows(C.src_path('bls_cps', name)):
            if row and len(row) > 1 and row[0] == 'Occupation':
                check = int(str(row[1]).strip()) if str(row[1]).strip().isdigit() else None
                break
        if check != year:
            raise SystemExit('%s holds year %s, expected %s' % (name, check, year))
        seen = set()
        for title, nums in read_age(year, name):
            cps = by_title.get(tkey(title))
            if title.startswith('Total employed'):
                cps = '0000'
            if not cps:
                unmatched[year] += 1
                continue
            if (cps, year) in seen:
                continue
            seen.add((cps, year))
            tot = nums[0]
            r = {'census_code': cps, 'year': year, 'title': title, 'employed': tot, 'median_age': nums[8]}
            for i, b in enumerate(BANDS):
                r[b] = nums[1 + i]
            if tot and tot > 0 and all(nums[1 + i] is not None for i in range(7)):
                r['share_under_25'] = 100.0 * (nums[1] + nums[2]) / tot
                r['share_25_34'] = 100.0 * nums[3] / tot
                r['share_55_up'] = 100.0 * (nums[6] + nums[7]) / tot
            arow.append(r)
    C.log('CPS age rows', len(arow), 'unmatched titles by year', dict(unmatched))
    cols = [
        C.col('census_code', 'string', desc='2018 Census occupation code; 0000 is all occupations; join soc_census', nullable=False),
        C.col('year', 'int', nullable=False), C.col('title', 'string', nullable=False),
        C.col('employed', 'float', unit='thousand persons', desc='annual average employed, 16 and over'),
        C.col('median_age', 'float', unit='years'),
    ]
    for b, nm in zip(BANDS, ['16 to 19', '20 to 24', '25 to 34', '35 to 44', '45 to 54', '55 to 64', '65 and over']):
        cols.append(C.col(b, 'float', unit='thousand persons', desc='employed aged ' + nm))
    cols += [
        C.col('share_under_25', 'float', unit='percent 0-100', desc='derived: employed aged 16-24 over all employed in the occupation'),
        C.col('share_25_34', 'float', unit='percent 0-100', desc='derived'),
        C.col('share_55_up', 'float', unit='percent 0-100', desc='derived'),
    ]
    C.stage_csv('cps_occ_age', cols, arow, ['census_code', 'year'], 'BLS Current Population Survey, annual averages table 11b, 2019-2025', '2025',
        'Employment by detailed occupation and age band, yearly 2019 to 2025: who holds the job by seniority proxy, and whether the entry-age share is shrinking',
        notes='Cells are thousands of persons; BLS does not publish medians for small bases and small cells are noisy: require employed >= 50 before reading a share. 2019 uses the 2010 Census occupation list, matched to today\'s codes by title, so some occupations have no 2019 row. Occupation titles carry no code in the BLS table; the code is attached by exact normalized title against the Census 2018 occupation list.')

    by = collections.defaultdict(dict)
    for r in arow:
        by[r['census_code']][r['year']] = r
    trow = []
    for code, yrs in by.items():
        a = yrs.get(2022)
        b = yrs.get(2025)
        if not a or not b or not a['employed'] or not b['employed']:
            continue
        if any(a.get(k) is None or b.get(k) is None for k in ('a16_19', 'a20_24', 'a25_34')):
            continue
        ya = a['a16_19'] + a['a20_24']
        yb = b['a16_19'] + b['a20_24']
        row = {'census_code': code, 'title': b['title'], 'employed_2022': a['employed'], 'employed_2025': b['employed'],
               'under25_2022': ya, 'under25_2025': yb, 'a25_34_2022': a['a25_34'], 'a25_34_2025': b['a25_34'],
               'share_under25_2022': 100.0 * ya / a['employed'], 'share_under25_2025': 100.0 * yb / b['employed'],
               'share_25_34_2022': 100.0 * a['a25_34'] / a['employed'], 'share_25_34_2025': 100.0 * b['a25_34'] / b['employed'],
               'total_growth': 100.0 * (b['employed'] / a['employed'] - 1.0),
               'median_age_2022': a['median_age'], 'median_age_2025': b['median_age']}
        row['share_under25_change'] = row['share_under25_2025'] - row['share_under25_2022']
        row['share_under35_change'] = (row['share_under25_2025'] + row['share_25_34_2025']) - (row['share_under25_2022'] + row['share_25_34_2022'])
        if ya >= 5:
            row['under25_growth'] = 100.0 * (yb / ya - 1.0)
            row['under25_minus_total_growth'] = row['under25_growth'] - row['total_growth']
        c = yrs.get(2019)
        if c and c['employed'] and c.get('a16_19') is not None and c.get('a20_24') is not None:
            row['share_under25_2019'] = 100.0 * (c['a16_19'] + c['a20_24']) / c['employed']
        row['reliable'] = 1 if (a['employed'] >= 50 and b['employed'] >= 50) else 0
        trow.append(row)
    C.stage_csv('cps_young_trend', [
        C.col('census_code', 'string', desc='2018 Census occupation code; 0000 is all occupations; join soc_census', nullable=False), C.col('title', 'string'),
        C.col('employed_2022', 'float', unit='thousand persons'), C.col('employed_2025', 'float', unit='thousand persons'),
        C.col('under25_2022', 'float', unit='thousand persons', desc='employed aged 16-24'), C.col('under25_2025', 'float', unit='thousand persons'),
        C.col('a25_34_2022', 'float', unit='thousand persons'), C.col('a25_34_2025', 'float', unit='thousand persons'),
        C.col('share_under25_2019', 'float', unit='percent 0-100'), C.col('share_under25_2022', 'float', unit='percent 0-100'), C.col('share_under25_2025', 'float', unit='percent 0-100'),
        C.col('share_25_34_2022', 'float', unit='percent 0-100'), C.col('share_25_34_2025', 'float', unit='percent 0-100'),
        C.col('share_under25_change', 'float', unit='percentage points', desc='2025 minus 2022 share of the occupation aged under 25; negative means the entry-age share shrank'),
        C.col('share_under35_change', 'float', unit='percentage points'),
        C.col('total_growth', 'float', unit='percent', desc='change in employment 2022 to 2025'),
        C.col('under25_growth', 'float', unit='percent', desc='change in employment of those under 25, 2022 to 2025; empty when the 2022 base is under 5 thousand'),
        C.col('under25_minus_total_growth', 'float', unit='percentage points', desc='under25_growth minus total_growth: young workers gaining or losing ground against the occupation as a whole'),
        C.col('median_age_2022', 'float', unit='years'), C.col('median_age_2025', 'float', unit='years'),
        C.col('reliable', 'bool', desc='1 when employment is at least 50 thousand in both years, the base BLS requires before it publishes a median', nullable=False),
    ], trow, ['census_code'], 'Derived from cps_occ_age: BLS Current Population Survey annual averages, 2022 against 2025 (2022 is the last full year before ChatGPT)', '2025',
        'Whether the entry-age share of each occupation has shrunk since 2022: the measured version of "juniors are losing ground"',
        notes='Household survey cells in thousands; small occupations swing year to year, so read only reliable = 1 and prefer under25_minus_total_growth. Row 0000 is the whole economy, the baseline to compare with.')

    lic = []
    started = False
    for row in C.xlsx_rows(C.src_path('bls_cps', 'cpsaat53.xlsx')):
        if not row or row[0] is None:
            continue
        t = C.norm_text(re.sub(r'\(\d+\)', '', str(row[0])))
        if t.startswith('Total, 16 years'):
            started = True
        if not started or len(row) < 7 or C.fnum(row[1]) is None:
            continue
        lic.append({'occupation_group': t, 'employed': C.fnum(row[1]), 'pct_cert_or_license': C.fnum(row[3]), 'pct_cert_only': C.fnum(row[4]), 'pct_license': C.fnum(row[5]), 'pct_none': C.fnum(row[6])})
    soc = C.read_stage('soc')
    major = {tkey(r['title']): r['soc'] for r in soc if r['level'] == 'major'}
    for r in lic:
        r['soc_major'] = major.get(tkey(r['occupation_group']), '')
    C.stage_csv('cps_licensing', [
        C.col('occupation_group', 'string', nullable=False),
        C.col('soc_major', 'string', desc='SOC major group code when the row is one; empty for CPS summary groups'),
        C.col('employed', 'float', unit='thousand persons'),
        C.col('pct_cert_or_license', 'float', unit='percent 0-100', desc='employed holding an active professional certification or license'),
        C.col('pct_cert_only', 'float', unit='percent 0-100'),
        C.col('pct_license', 'float', unit='percent 0-100', desc='employed holding a government-issued license'),
        C.col('pct_none', 'float', unit='percent 0-100'),
    ], lic, ['occupation_group'], 'BLS Current Population Survey, annual averages table 53, 2025', '2025',
        'Share of workers holding a license or certification, by occupation group: a legal barrier to substituting the worker')

    un = []
    started = False
    for row in C.xlsx_rows(C.src_path('bls_cps', 'cpsaat42.xlsx')):
        if not row or row[0] is None:
            continue
        t = C.norm_text(re.sub(r'\(\d+\)', '', str(row[0])))
        if t.lower().startswith('occupation') and len(t) < 14:
            started = True
            continue
        if t.lower().startswith('industry'):
            break
        if not started or len(row) < 11 or C.fnum(row[6]) is None:
            continue
        un.append({'occupation_group': t, 'soc_major': major.get(tkey(t), ''), 'employed_2025': C.fnum(row[6]), 'pct_union_members_2025': C.fnum(row[8]), 'pct_union_represented_2025': C.fnum(row[10]),
                   'employed_2024': C.fnum(row[1]), 'pct_union_members_2024': C.fnum(row[3]), 'pct_union_represented_2024': C.fnum(row[5])})
    C.stage_csv('cps_union', [
        C.col('occupation_group', 'string', nullable=False), C.col('soc_major', 'string'),
        C.col('employed_2025', 'float', unit='thousand wage and salary workers'),
        C.col('pct_union_members_2025', 'float', unit='percent 0-100'), C.col('pct_union_represented_2025', 'float', unit='percent 0-100'),
        C.col('employed_2024', 'float', unit='thousand wage and salary workers'),
        C.col('pct_union_members_2024', 'float', unit='percent 0-100'), C.col('pct_union_represented_2024', 'float', unit='percent 0-100'),
    ], un, ['occupation_group'], 'BLS Current Population Survey, annual averages table 42, 2024-2025', '2025',
        'Union membership and representation by occupation group')

    C.fetch('bls_ors', ORS_URL, timeout=900)
    hdr = None
    orow = []
    est = collections.OrderedDict()
    onames = {}
    for row in C.xlsx_rows(C.src_path('bls_ors', 'ors-complete-dataset.xlsx'), 'ORS 2025 dataset'):
        if hdr is None:
            hdr = [str(c).strip() for c in row]
            continue
        d = dict(zip(hdr, row))
        code = str(d['2018 SOC CODE']).strip()
        soc = code[:2] + '-' + code[2:]
        ec = str(d['ESTIMATE CODE']).strip()
        est[ec] = {'estimate_code': ec, 'estimate': C.norm_text(d['ESTIMATE TEXT']), 'requirement': C.norm_text(d['REQUIREMENT']), 'category': C.norm_text(d['CATEGORY']),
                   'datatype': C.norm_text(d['DATATYPE']).lower()}
        onames[soc] = C.norm_text(d['OCCUPATION'])
        raw = str(d['ESTIMATE']).strip()
        v = lt = gt = None
        if raw.startswith('<'):
            lt = C.fnum(raw[1:])
        elif raw.startswith('>'):
            gt = C.fnum(raw[1:])
        else:
            v = C.fnum(raw)
        mid = v
        if mid is None and lt is not None:
            mid = lt / 2.0
        if mid is None and gt is not None:
            mid = (gt + 100.0) / 2.0 if est[ec]['datatype'] == 'percentage' else gt
        fn = str(d['DATA FOOTNOTE'] or '')
        orow.append({'soc': soc, 'estimate_code': ec, 'value': v, 'less_than': lt, 'greater_than': gt, 'value_mid': mid,
                     'std_error': C.fnum(d['STANDARD ERROR']), 'is_mode': 1 if '7' in [x.strip() for x in fn.split(',')] else 0})
    C.stage_csv('ors', [
        C.col('soc', 'string', desc='SOC 2018 code: a detailed occupation, a group, or 00-0000 for all workers', nullable=False),
        C.col('estimate_code', 'string', desc='ORS estimate code; join ors_estimates', nullable=False),
        C.col('value', 'float', unit='see ors_estimates.datatype', desc='published estimate; empty when BLS published only a bound'),
        C.col('less_than', 'float', desc='upper bound when BLS printed <x'),
        C.col('greater_than', 'float', desc='lower bound when BLS printed >x'),
        C.col('value_mid', 'float', desc='value, or the midpoint of the bound (x/2 for <x; (x+100)/2 for a >x percentage): an assumption for arithmetic only'),
        C.col('std_error', 'float'),
        C.col('is_mode', 'bool', desc='1 when BLS marks the estimate as the modal category of its group', nullable=False),
    ], orow, ['soc', 'estimate_code'], 'BLS Occupational Requirements Survey, 2025 estimates (released 2026-01-16)', '2025',
        'What the work requires, measured by BLS field economists: telework, pace, supervision, verbal interaction, credentials, education, experience, training, physical demands, environment', soc_col='soc',
        notes='ORS publishes 226 detailed occupations; the rest must fall back to the group rows (xx-0000) or to O*NET work context. The 2025 estimates are preliminary (first two sample years).')
    C.stage_csv('ors_estimates', [
        C.col('estimate_code', 'string', nullable=False), C.col('estimate', 'string', nullable=False), C.col('requirement', 'string', nullable=False),
        C.col('category', 'string', nullable=False), C.col('datatype', 'string', desc='percentage, hours, days or pounds', nullable=False),
    ], list(est.values()), ['estimate_code'], 'BLS Occupational Requirements Survey, 2025 estimates', '2025', 'The 320 ORS estimates')

    pick = {
        'telework': 'Percent of workers that had the ability to telework',
        'license_required': 'Percent of workers that required a license or certification',
        'supervises': 'Percent of workers that were required to perform supervisory duties',
        'supervisor_present': 'Percent of workers that had a supervisor present',
        'pace_by_machine': 'Percent of workers that had workload controlled by machinery, equipment, or software',
        'self_paced': 'Percent of workers that had a self-paced workload',
        'external_verbal_daily': 'Percent of workers that required external verbal interactions at least once per day',
        'more_than_basic_people_skills': 'Percent of workers that required more than basic people skills',
        'crowds': 'Percent of workers that required working around crowds',
        'outdoors': 'Percent of workers that were exposed to outdoors',
        'driving': 'Percent of workers that required driving',
        'sitting_hours_mean': 'Hours of the day that workers were required to sit, mean',
        'standing_hours_mean': 'Hours of the day that workers were required to stand, mean',
        'prior_experience_days_mean': 'Days that were required for prior work experience, mean',
        'ojt_days_mean': 'Days that were required for on-the-job training, mean',
        'min_edu_bachelors': 'Percent of workers that required a bachelors degree as the minimum education level',
        'no_min_edu': 'Percent of workers that had no minimum education requirement',
        'strength_heavy': 'Percent of workers that required a heavy strength level',
        'strength_sedentary': 'Percent of workers that required a sedentary strength level',
    }
    by_text = {v['estimate'].lower(): k for k, v in est.items()}
    chosen = {}
    for colname, text in pick.items():
        ec = by_text.get(text.lower())
        if ec:
            chosen[colname] = ec
        else:
            C.log('ORS estimate not found:', text)
    wide = collections.defaultdict(dict)
    rev = {v: k for k, v in chosen.items()}
    for r in orow:
        cn = rev.get(r['estimate_code'])
        if cn and r['value_mid'] is not None:
            wide[r['soc']][cn] = r['value_mid']
    wrows = [dict(soc=s, title=onames.get(s, ''), **v) for s, v in wide.items()]
    wcols = [C.col('soc', 'string', nullable=False), C.col('title', 'string')]
    for cn, ec in chosen.items():
        wcols.append(C.col(cn, 'float', unit=est[ec]['datatype'], desc=est[ec]['estimate'] + ' (estimate ' + ec + '; bound midpoints where BLS gave a bound)'))
    C.stage_csv('ors_key', wcols, wrows, ['soc'], 'BLS Occupational Requirements Survey, 2025 estimates', '2025',
        'A wide cut of the ORS items that bear on whether software can take the work: telework, licensing, supervision, pace, public contact, sitting, experience', soc_col='soc')

    C.register_source('bls_cps', name='BLS Current Population Survey annual average tables', url='https://www.bls.gov/cps/tables.htm',
        gives='Employed by detailed occupation and age band 2019-2025 (table 11b), certification and licensing by occupation group (53), union affiliation by occupation group (42)',
        license='Public domain (US government work)', vintage='2025 annual averages (published 2026-01, files dated 2026-06-16)', cadence='annual, January',
        status='live, fetched through web.archive.org', files=[a[1] for a in AGE_FILES] + ['cpsaat53.xlsx', 'cpsaat42.xlsx'],
        note='2023 and 2024 tables are the Wayback captures of the then-current file (2024-09-26 and 2025-02-01); BLS keeps no archive URL the Wayback Machine holds for those years.',
        tables=['cps_occ_age', 'cps_young_trend', 'cps_licensing', 'cps_union'])
    C.register_source('census_occ', name='Census 2018 Occupation Code List and Crosswalk', url='https://www.census.gov/topics/employment/industry-occupation/guidance/code-lists.html',
        gives='570 Census occupation codes with their SOC 2018 equivalents; the key that ties CPS and ACS tables to SOC',
        license='Public domain (US government work)', vintage='2018 list, posted 2019-09-26', cadence='on Census occupation list revision', status='live',
        files=['2018-occupation-code-list-and-crosswalk.xlsx'], tables=['soc_census'])
    C.register_source('bls_ors', name='BLS Occupational Requirements Survey', url='https://www.bls.gov/ors/',
        gives='320 measured job requirements (telework, pace, supervision, interaction, credentials, education, experience, physical demands, environment) for 226 detailed occupations and all groups',
        license='Public domain (US government work)', vintage='2025 estimates, released 2026-01-16 (preliminary)', cadence='annual, winter',
        status='live, fetched through web.archive.org', files=['ors-complete-dataset.xlsx'], tables=['ors', 'ors_estimates', 'ors_key'])


if __name__ == '__main__':
    main()
