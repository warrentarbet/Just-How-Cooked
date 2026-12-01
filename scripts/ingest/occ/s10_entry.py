import collections
import csv
import io
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

XW_URL = 'https://nces.ed.gov/ipeds/cipcode/Files/CIP2020_SOC2018_Crosswalk.xlsx'
NYFED = 'https://www.newyorkfed.org/medialibrary/research/interactives/data/college-labor-market/'
NYFED_FILES = ['college-labor-chart-meta.json', 'college-labor-outcomes-by-major-data.csv', 'college-labor-underemployment-data.csv', 'college-labor-unemployment-data.csv', 'college-labor-wages-data.csv']
LEVEL = {'3': 'A', '5': 'B', '7': 'M', '17': 'D', '18': 'D', '19': 'D', '1': 'C', '2': 'C', '4': 'C', '6': 'C', '8': 'C', '20': 'C', '21': 'C'}
IPEDS = os.path.join(C.VENDOR, 'ipeds')
CIP_RE = re.compile(r'^\d\d\.\d{4}$')


def major_rules():
    with open(os.path.join(C.HERE, 'nyfed_major_cip.json'), encoding='utf-8') as f:
        j = json.load(f)
    rules = sorted(j['rules'], key=lambda r: -len(r[0]))
    return rules


def major_of(cip, rules):
    for pre, major in rules:
        if cip.startswith(pre):
            return major, pre
    return 'Overall', ''


def completions(reader):
    out = collections.defaultdict(lambda: [0, 0, set()])
    for r in reader:
        cip = r['CIPCODE'].strip().strip('"')
        lv = LEVEL.get(r['AWLEVEL'].strip())
        if not lv or not CIP_RE.match(cip):
            continue
        n = int(r['CTOTALT'] or 0)
        cell = out[(r['UNITID'].strip(), cip, lv)]
        if r['MAJORNUM'].strip() == '1':
            cell[0] += n
        else:
            cell[1] += n
    return out


def mdy(s):
    m, d, y = s.split('/')
    return '%04d-%02d-%02d' % (int(y), int(m), int(d))


def main():
    C.fetch('nces_cip', XW_URL)
    uni = C.soc_universe()
    pairs = []
    titles = {}
    for row in C.xlsx_rows(C.src_path('nces_cip', 'CIP2020_SOC2018_Crosswalk.xlsx'), 'CIP-SOC'):
        if not row or not row[0] or not CIP_RE.match(str(row[0]).strip()):
            continue
        cip = str(row[0]).strip()
        soc = str(row[2]).strip()
        titles[cip] = C.norm_text(row[1]).rstrip('.')
        if soc in uni:
            pairs.append((cip, soc))
    pairs = sorted(set(pairs))
    n_soc = collections.Counter(c for c, s in pairs)
    n_cip = collections.Counter(s for c, s in pairs)
    C.stage_csv('cip_soc', [
        C.col('cip', 'string', desc='CIP 2020 six-digit code, NN.NNNN', nullable=False),
        C.col('soc', 'string', nullable=False),
        C.col('cip4', 'string', desc='CIP four-digit prefix NN.NN, the grain of College Scorecard field-of-study data', nullable=False),
        C.col('cip2', 'string', desc='CIP two-digit family', nullable=False),
        C.col('n_soc_per_cip', 'int', desc='occupations this program is mapped to', nullable=False),
        C.col('n_cip_per_soc', 'int', desc='programs mapped to this occupation', nullable=False),
    ], [{'cip': c, 'soc': s, 'cip4': c[:5], 'cip2': c[:2], 'n_soc_per_cip': n_soc[c], 'n_cip_per_soc': n_cip[s]} for c, s in pairs],
        ['cip', 'soc'], 'NCES and BLS, CIP 2020 to SOC 2018 Crosswalk', '2020-04-30',
        'Which occupations each instructional program prepares for, as judged by NCES and BLS: the degree to occupation link', soc_col='soc',
        notes='A curated many-to-many mapping of what a program prepares for, not a measure of where graduates end up; acs_major_occ carries the measured flows where it is staged.')

    with open(os.path.join(IPEDS, 'C2024_a.csv'), encoding='utf-8-sig', newline='') as f:
        c24 = completions(csv.DictReader(f))
    c23 = {}
    zp = os.path.join(IPEDS, 'C2023_A.zip')
    if os.path.exists(zp):
        z = zipfile.ZipFile(zp)
        name = 'C2023_a_RV.csv' if 'C2023_a_RV.csv' in z.namelist() else 'C2023_a.csv'
        with z.open(name) as f:
            c23 = completions(csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig', newline='')))
    state = {}
    with open(os.path.join(IPEDS, 'HD2024.csv'), encoding='latin-1', newline='') as f:
        for r in csv.DictReader(f):
            uid = r.get('UNITID') or r.get('﻿UNITID') or list(r.values())[0]
            state[uid.strip()] = r['STABBR'].strip()

    nat = collections.defaultdict(lambda: {'a24': 0, 'a24_2': 0, 'a23': 0, 'schools': set()})
    st = collections.defaultdict(int)
    for (uid, cip, lv), (n1, n2, _) in c24.items():
        k = (cip, lv)
        nat[k]['a24'] += n1
        nat[k]['a24_2'] += n2
        if n1 + n2 > 0:
            nat[k]['schools'].add(uid)
        s = state.get(uid)
        if s:
            st[(s, cip, lv)] += n1
    for (uid, cip, lv), (n1, n2, _) in c23.items():
        nat[(cip, lv)]['a23'] += n1
    rules = major_rules()
    rows = []
    for (cip, lv), v in nat.items():
        rows.append({'cip': cip, 'level': lv, 'awards_2024': v['a24'], 'awards_2024_second_major': v['a24_2'], 'awards_2023': v['a23'] if c23 else None,
                     'schools_2024': len(v['schools']), 'cip4': cip[:5], 'cip2': cip[:2]})
    C.stage_csv('ipeds_completions', [
        C.col('cip', 'string', nullable=False),
        C.col('level', 'string', desc="A associate, B bachelor's, M master's, D doctorate (research, professional and other), C certificate of any length", nullable=False),
        C.col('awards_2024', 'int', unit='awards', desc='awards conferred July 2023 to June 2024, first majors, all US institutions'),
        C.col('awards_2024_second_major', 'int', unit='awards', desc='second majors reported in the same year'),
        C.col('awards_2023', 'int', unit='awards', desc='awards conferred July 2022 to June 2023 (revised file), first majors'),
        C.col('schools_2024', 'int', unit='institutions', desc='institutions conferring at least one'),
        C.col('cip4', 'string', nullable=False), C.col('cip2', 'string', nullable=False),
    ], rows, ['cip', 'level'], 'NCES IPEDS Completions, C2024_A (provisional) and C2023_A (revised)', '2024-06',
        'New graduates per field and level, nationally: the supply side of entry into an occupation',
        notes='Only the grand total column (CTOTALT) is read. The same six-digit CIP and A/B/M/D levels as the site school index (data/work/ipeds/programs.json).')

    C.stage_csv('ipeds_completions_state', [
        C.col('state', 'string', desc='USPS code of the institution', nullable=False),
        C.col('cip', 'string', nullable=False), C.col('level', 'string', nullable=False),
        C.col('awards_2024', 'int', unit='awards', nullable=False),
    ], [{'state': s, 'cip': c, 'level': lv, 'awards_2024': n} for (s, c, lv), n in st.items() if n > 0], ['state', 'cip', 'level'],
        'NCES IPEDS Completions C2024_A joined to HD2024', '2024-06', 'New graduates per field and level by state of the institution')

    emp = {}
    openings = {}
    for r in C.read_stage('ep_occupations'):
        emp[r['nem_code']] = C.fnum(r['emp_2025'])
        openings[r['nem_code']] = C.fnum(r['openings'])
    nem = {r['soc']: r['nem_code'] for r in C.read_stage('soc_nem')}
    nem_members = collections.Counter(v for v in nem.values() if v)

    def soc_emp(s):
        n = nem.get(s)
        if not n or emp.get(n) is None:
            return None
        return emp[n] / nem_members[n]

    by_cip = collections.defaultdict(list)
    for c, s in pairs:
        by_cip[c].append(s)
    sup = collections.defaultdict(lambda: collections.defaultdict(float))
    for (cip, lv), v in nat.items():
        socs = by_cip.get(cip)
        if not socs or v['a24'] <= 0:
            continue
        w = [soc_emp(s) or 0.0 for s in socs]
        tot = sum(w)
        for s, wi in zip(socs, w):
            share = (wi / tot) if tot > 0 else 1.0 / len(socs)
            sup[s]['alloc_' + lv] += v['a24'] * share
            sup[s]['linked_' + lv] += v['a24']
    srows = []
    for s in sorted(uni):
        d = sup.get(s)
        if not d:
            continue
        n = nem.get(s)
        op = openings.get(n) if n else None
        op_jobs = (op * 1000.0 / nem_members[n]) if op is not None else None
        alloc_all = sum(d.get('alloc_' + lv, 0.0) for lv in 'ABMDC')
        row = {'soc': s, 'linked_bachelor': d.get('linked_B', 0.0), 'alloc_bachelor': d.get('alloc_B', 0.0), 'alloc_associate': d.get('alloc_A', 0.0),
               'alloc_master': d.get('alloc_M', 0.0), 'alloc_doctorate': d.get('alloc_D', 0.0), 'alloc_certificate': d.get('alloc_C', 0.0),
               'alloc_all': alloc_all, 'openings': op_jobs, 'alloc_per_opening': (alloc_all / op_jobs) if op_jobs else None}
        srows.append(row)
    C.stage_csv('soc_grad_supply', [
        C.col('soc', 'string', nullable=False),
        C.col('linked_bachelor', 'float', unit='awards/year', desc="bachelor's awards in every program the crosswalk links to the occupation; an upper bound, programs link to several occupations"),
        C.col('alloc_bachelor', 'float', unit='awards/year', desc="derived: bachelor's awards allocated to the occupation, each program split across its linked occupations in proportion to their 2025 employment"),
        C.col('alloc_associate', 'float', unit='awards/year'), C.col('alloc_master', 'float', unit='awards/year'),
        C.col('alloc_doctorate', 'float', unit='awards/year'), C.col('alloc_certificate', 'float', unit='awards/year'),
        C.col('alloc_all', 'float', unit='awards/year', desc='derived: sum of the allocated awards at every level'),
        C.col('openings', 'float', unit='openings/year', desc='BLS projected annual openings 2025-35 (an aggregate row is split evenly over its SOC members)'),
        C.col('alloc_per_opening', 'float', unit='ratio', desc='derived: allocated new graduates per projected opening; above 1 means more trained entrants than openings'),
    ], srows, ['soc'], 'Derived from IPEDS Completions 2024, the NCES CIP-SOC crosswalk and BLS Employment Projections 2025-35', '2024-06',
        'New graduates competing for each occupation against its projected openings', soc_col='soc',
        notes='A model, not a measurement: the allocation rule (split by employment share) is an assumption. Use for ranking and for the sign of crowding, and show only the raw counts.')

    for f in NYFED_FILES:
        C.fetch('nyfed', NYFED + f)
    with open(C.src_path('nyfed', 'college-labor-chart-meta.json'), encoding='utf-8') as f:
        meta = json.load(f)
    rel = meta.get('releaseDateInfo', '')
    mrows = []
    with open(C.src_path('nyfed', 'college-labor-outcomes-by-major-data.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            mrows.append({'major': C.norm_text(r['Major']), 'unemployment_rate': C.fnum(r['Unemployment Rate']), 'underemployment_rate': C.fnum(r['Underemployment Rate']),
                          'median_wage_early': C.fnum(r['Median Wage Early Career']), 'median_wage_mid': C.fnum(r['Median Wage Mid-Career']), 'share_grad_degree': C.fnum(r['Share with Graduate Degree'])})
    names = set(r['major'] for r in mrows)
    for pre, major in rules:
        if major not in names:
            raise SystemExit('nyfed_major_cip.json names an unknown major: ' + major)
    ranked = sorted([r for r in mrows if r['major'] != 'Overall'], key=lambda r: r['unemployment_rate'])
    for i, r in enumerate(ranked):
        r['unemployment_rank'] = i + 1
    ranked = sorted([r for r in mrows if r['major'] != 'Overall'], key=lambda r: r['underemployment_rate'])
    for i, r in enumerate(ranked):
        r['underemployment_rank'] = i + 1
    C.stage_csv('nyfed_majors', [
        C.col('major', 'string', desc='New York Fed major group; Overall is all majors', nullable=False),
        C.col('unemployment_rate', 'float', unit='percent', desc='recent graduates (22-27, bachelor\'s or higher), 2024'),
        C.col('underemployment_rate', 'float', unit='percent', desc='recent graduates working in jobs that typically do not require a degree, 2024'),
        C.col('median_wage_early', 'float', unit='USD/year', desc="full-time workers 22-27 with a bachelor's only, 2024"),
        C.col('median_wage_mid', 'float', unit='USD/year', desc="full-time workers 35-45 with a bachelor's only, 2024"),
        C.col('share_grad_degree', 'float', unit='percent', desc='share of holders 25-65 with a graduate degree'),
        C.col('unemployment_rank', 'int', desc='1 is the lowest unemployment among the 73 majors'),
        C.col('underemployment_rank', 'int', desc='1 is the lowest underemployment among the 73 majors'),
    ], mrows, ['major'], 'Federal Reserve Bank of New York, The Labor Market for Recent College Graduates (release of ' + rel + '); outcomes by major are for 2024', '2024',
        'Unemployment, underemployment and wages of recent graduates by major')

    cips = set(c for (c, lv) in nat) | set(titles)
    crow = []
    for c in sorted(cips):
        major, pre = major_of(c, rules)
        crow.append({'cip': c, 'major': major, 'rule': pre})
    C.stage_csv('cip_nyfed', [
        C.col('cip', 'string', nullable=False),
        C.col('major', 'string', desc='New York Fed major group, or Overall when no rule matches', nullable=False),
        C.col('rule', 'string', desc='the CIP prefix rule that matched'),
    ], crow, ['cip'], 'Curated by this project (scripts/ingest/occ/nyfed_major_cip.json)', C.today(),
        'CIP 2020 program to New York Fed major group',
        notes='An assumption: the New York Fed publishes no CIP mapping. Rules follow the ACS field-of-degree groups behind its majors; longest prefix wins.')

    ser = collections.OrderedDict()
    with open(C.src_path('nyfed', 'college-labor-unemployment-data.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            d = mdy(r['Date'])[:7]
            ser[d] = {'month': d, 'unemp_young_workers': C.fnum(r['Young workers']), 'unemp_all_workers': C.fnum(r['All workers']),
                      'unemp_recent_grads': C.fnum(r['Recent graduates']), 'unemp_college_grads': C.fnum(r['College graduates'])}
    with open(C.src_path('nyfed', 'college-labor-underemployment-data.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            d = mdy(r['Date'])[:7]
            ser.setdefault(d, {'month': d})
            ser[d]['underemp_recent_grads'] = C.fnum(r['Recent graduates'])
            ser[d]['underemp_college_grads'] = C.fnum(r['College graduates'])
    last = max(ser)
    C.stage_csv('nyfed_series', [
        C.col('month', 'string', unit='YYYY-MM', nullable=False),
        C.col('unemp_young_workers', 'float', unit='percent', desc='22-27 without a bachelor\'s degree'),
        C.col('unemp_all_workers', 'float', unit='percent', desc='16-65'),
        C.col('unemp_recent_grads', 'float', unit='percent', desc='22-27 with a bachelor\'s degree or higher'),
        C.col('unemp_college_grads', 'float', unit='percent', desc='22-65 with a bachelor\'s degree or higher'),
        C.col('underemp_recent_grads', 'float', unit='percent'),
        C.col('underemp_college_grads', 'float', unit='percent'),
    ], list(ser.values()), ['month'], 'Federal Reserve Bank of New York, The Labor Market for Recent College Graduates (release of ' + rel + ')', last,
        'Monthly unemployment and underemployment of recent graduates against all graduates and all workers, 1990 to ' + last,
        notes='Seasonally adjusted, three-month moving average. October 2025 is estimated by the New York Fed (missing CPS month).')

    wr = []
    with open(C.src_path('nyfed', 'college-labor-wages-data.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            wr.append({'year': int(mdy(r['Date'])[:4]), 'ba_p25': C.fnum(r["Bachelor's degree 25th percentile"]), 'ba_median': C.fnum(r["Bachelor's degree median"]),
                       'ba_p75': C.fnum(r["Bachelor's degree 75th percentile"]), 'hs_median': C.fnum(r['High school diploma: median'])})
    C.stage_csv('nyfed_wages', [
        C.col('year', 'int', nullable=False),
        C.col('ba_p25', 'float', unit='USD/year, constant 2025 dollars', desc="full-time workers 22-27 with a bachelor's only"),
        C.col('ba_median', 'float', unit='USD/year, constant 2025 dollars'), C.col('ba_p75', 'float', unit='USD/year, constant 2025 dollars'),
        C.col('hs_median', 'float', unit='USD/year, constant 2025 dollars', desc='full-time workers 22-27 with a high school diploma only'),
    ], wr, ['year'], 'Federal Reserve Bank of New York, The Labor Market for Recent College Graduates', str(wr[-1]['year']),
        'Annual wages of recent graduates against high school graduates of the same age, 1990 on')

    C.register_source('nces_cip', name='NCES CIP 2020 to SOC 2018 Crosswalk', url='https://nces.ed.gov/ipeds/cipcode/resources.aspx?y=56',
        gives='6,097 program to occupation links between CIP 2020 six-digit codes and SOC 2018 detailed occupations',
        license='Public domain (US government work)', vintage='CIP 2020 x SOC 2018, file dated 2020-04-30', cadence='on CIP or SOC revision', status='live',
        files=['CIP2020_SOC2018_Crosswalk.xlsx'], tables=['cip_soc'])
    C.register_source('ipeds', name='NCES IPEDS Completions and Institutional Characteristics', url='https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx',
        gives='Awards conferred by institution, six-digit CIP and award level, 2022-23 and 2023-24',
        license='Public domain (US government work)', vintage='C2024_A provisional (2023-24), C2023_A revised (2022-23), HD2024', cadence='annual, autumn',
        status='live; already vendored by the data workstream in data/vendor/ipeds, not fetched again', files=['C2024_a.csv', 'C2023_A.zip', 'HD2024.csv'],
        tables=['ipeds_completions', 'ipeds_completions_state', 'soc_grad_supply'])
    C.register_source('nyfed', name='New York Fed, The Labor Market for Recent College Graduates', url='https://www.newyorkfed.org/research/college-labor-market',
        gives='Unemployment, underemployment, early and mid-career wages for 73 majors; monthly unemployment and underemployment of recent graduates since 1990; annual wage percentiles',
        license='Public; cite the Federal Reserve Bank of New York', vintage='release of ' + rel + '; by-major figures are 2024',
        cadence='quarterly (February, May, August, November); by-major tables each February', status='live', files=NYFED_FILES,
        note='The page is an Angular app; the CSV endpoints were read out of its bundle and are not linked in the HTML.',
        tables=['nyfed_majors', 'cip_nyfed', 'nyfed_series', 'nyfed_wages'])


if __name__ == '__main__':
    main()
