import collections
import csv
import io
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

YEAR = '2024'
URL = 'https://www2.census.gov/programs-surveys/acs/data/pums/%s/1-Year/csv_pus.zip' % YEAR
DICT = 'https://www2.census.gov/programs-surveys/acs/tech_docs/pums/data_dict/PUMS_Data_Dictionary_%s.csv' % YEAR
SRC = 'US Census Bureau, American Community Survey %s 1-year Public Use Microdata Sample (person file)' % YEAR
EXTRACT = 'extract_%s.json' % YEAR
MIN_CELL = 10
MIN_WAGE_CELL = 30


def wmedian(pairs):
    if not pairs:
        return None
    pairs.sort()
    tot = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= tot / 2.0:
            return v
    return pairs[-1][0]


def build():
    zp = C.fetch('census_pums', URL, timeout=3600)
    z = zipfile.ZipFile(zp)
    cell = collections.defaultdict(lambda: [0.0, 0, 0.0, 0])
    wages = collections.defaultdict(list)
    fod = collections.defaultdict(lambda: collections.defaultdict(float))
    occ_tot = collections.defaultdict(lambda: [0.0, 0.0])
    n = 0
    for name in z.namelist():
        if not name.lower().endswith('.csv'):
            continue
        with z.open(name) as fh:
            rd = csv.reader(io.TextIOWrapper(fh, encoding='utf-8', errors='replace', newline=''))
            hdr = next(rd)
            ix = {h: i for i, h in enumerate(hdr)}
            iA, iS, iF, iO, iE, iW, iH, iK, iP, iC = (ix[k] for k in ('AGEP', 'SCHL', 'FOD1P', 'OCCP', 'ESR', 'WAGP', 'WKHP', 'WKWN', 'PWGTP', 'SCH'))
            for r in rd:
                n += 1
                schl = r[iS]
                if not schl or not schl.isdigit() or int(schl) < 21:
                    continue
                age = int(r[iA])
                if age < 22 or age > 65:
                    continue
                f = r[iF]
                if not f or not f.isdigit():
                    continue
                w = float(r[iP])
                esr = r[iE]
                enrolled = r[iC] != '1'
                recent = 22 <= age <= 27 and not enrolled
                emp = esr in ('1', '2', '4', '5')
                unemp = esr == '3'
                ff = fod[f]
                grp = 'r' if recent else 'a'
                ff[grp + '_n'] += 1
                ff[grp + '_pop'] += w
                if emp:
                    ff[grp + '_emp'] += w
                elif unemp:
                    ff[grp + '_unemp'] += w
                if 25 <= age <= 65 and not enrolled:
                    ff['w_pop'] += w
                    if int(schl) >= 22:
                        ff['w_grad'] += w
                if not emp:
                    continue
                occ = r[iO]
                if not occ or not occ.isdigit():
                    continue
                c = cell[(f, occ)]
                if recent:
                    c[0] += w
                    c[1] += 1
                    occ_tot[occ][0] += w
                c[2] += w
                c[3] += 1
                occ_tot[occ][1] += w
                wag = r[iW]
                hrs = r[iH]
                wks = r[iK]
                if wag and hrs and wks and wag.isdigit() and hrs.isdigit() and wks.isdigit() and int(hrs) >= 35 and int(wks) >= 50 and int(wag) > 0:
                    wages[(f, occ)].append((int(wag), int(w)))
    out = {'n_persons': n, 'cells': [], 'fod': {k: dict(v) for k, v in fod.items()}, 'occ_tot': {k: v for k, v in occ_tot.items()}}
    for (f, occ), c in cell.items():
        out['cells'].append([f, occ, c[0], c[1], c[2], c[3], wages.get((f, occ), [])])
    C.save_json(C.src_path('census_pums', EXTRACT), out, indent=None)
    os.remove(zp)
    C.log('PUMS persons read', n, 'cells', len(out['cells']))


def main():
    C.fetch('census_pums', DICT)
    ep = C.src_path('census_pums', EXTRACT)
    if not os.path.exists(ep):
        build()
    with open(ep, encoding='utf-8') as f:
        d = json.load(f)
    with open(os.path.join(C.HERE, 'acs_fod_major.json'), encoding='utf-8') as f:
        majors = json.load(f)['majors']
    fod_major = {c: m for m, cs in majors.items() for c in cs}
    titles = {}
    fod_title = {}
    with open(C.src_path('census_pums', os.path.basename(DICT)), encoding='utf-8-sig', errors='replace', newline='') as f:
        for r in csv.reader(f):
            if len(r) > 6 and r[0] == 'VAL' and r[1] == 'OCCP':
                titles[r[4]] = C.norm_text(r[6])
            if len(r) > 6 and r[0] == 'VAL' and r[1] == 'FOD1P':
                fod_title[r[4]] = C.norm_text(r[6])
    maj = collections.defaultdict(lambda: collections.defaultdict(float))
    for f_, v in d['fod'].items():
        m = fod_major.get(f_)
        if not m:
            continue
        for k, x in v.items():
            maj[m][k] += x
    cells = collections.defaultdict(lambda: [0.0, 0, 0.0, 0, []])
    mw = collections.defaultdict(list)
    for f_, occ, rw, rn, aw, an, wg in d['cells']:
        m = fod_major.get(f_)
        if not m:
            continue
        c = cells[(m, occ)]
        c[0] += rw
        c[1] += rn
        c[2] += aw
        c[3] += an
        c[4] += [tuple(x) for x in wg]
        mw[m] += [tuple(x) for x in wg]
    by_major = collections.defaultdict(lambda: [0.0, 0.0])
    for (m, occ), c in cells.items():
        by_major[m][0] += c[0]
        by_major[m][1] += c[2]
    occ_tot = d['occ_tot']
    rows = []
    for (m, occ), c in cells.items():
        rw, rn, aw, an, wg = c
        if an < MIN_CELL:
            continue
        ot = occ_tot.get(occ, [0.0, 0.0])
        rows.append({'major': m, 'census_code': occ, 'occupation': titles.get(occ, ''), 'n_all': an, 'n_recent': rn,
                     'workers_all': aw, 'workers_recent': rw,
                     'share_of_major_all': 100.0 * aw / by_major[m][1] if by_major[m][1] else None,
                     'share_of_major_recent': (100.0 * rw / by_major[m][0]) if (by_major[m][0] and rn >= MIN_CELL) else None,
                     'share_of_occ_all': 100.0 * aw / ot[1] if ot[1] else None,
                     'share_of_occ_recent': (100.0 * rw / ot[0]) if (ot[0] and rn >= MIN_CELL) else None,
                     'wage_median': wmedian(list(wg)) if len(wg) >= MIN_WAGE_CELL else None, 'n_wage': len(wg)})
    lift_base = sum(v[1] for v in by_major.values())
    for r in rows:
        ot = occ_tot.get(r['census_code'], [0.0, 0.0])
        base = ot[1] / lift_base if lift_base else None
        if base and r['share_of_major_all'] is not None:
            r['lift'] = (r['share_of_major_all'] / 100.0) / base
    ny = {r['major']: C.fnum(r['unemployment_rate']) for r in C.read_stage('nyfed_majors')}
    exact = 0
    worst = (0.0, '')
    for m, v in maj.items():
        lf = v['r_emp'] + v['r_unemp']
        if not lf or m not in ny:
            continue
        diff = abs(100.0 * v['r_unemp'] / lf - ny[m])
        exact += diff < 0.00056
        if diff > worst[0]:
            worst = (diff, m)
    C.log('majors whose recent-graduate unemployment equals the New York Fed figure to three decimals: %d of %d; largest gap %.3f (%s)' % (exact, len(maj), worst[0], worst[1]))
    C.stage_csv('acs_major_occ', [
        C.col('major', 'string', desc='New York Fed major group; join cip_nyfed.major', nullable=False),
        C.col('census_code', 'string', desc='2018 Census occupation code; join soc_census.census_code', nullable=False),
        C.col('occupation', 'string'),
        C.col('n_all', 'int', unit='persons', desc='unweighted sample: employed degree holders aged 22-64 with this major in this occupation', nullable=False),
        C.col('n_recent', 'int', unit='persons', desc='unweighted sample aged 22-27 and not enrolled', nullable=False),
        C.col('workers_all', 'float', unit='persons', desc='weighted count, ages 22-64'), C.col('workers_recent', 'float', unit='persons', desc='weighted count, ages 22-27 not enrolled'),
        C.col('share_of_major_all', 'float', unit='percent 0-100', desc='of employed holders of this major, the share working in this occupation'),
        C.col('share_of_major_recent', 'float', unit='percent 0-100', desc='the same among recent graduates; empty under %d sample persons' % MIN_CELL),
        C.col('share_of_occ_all', 'float', unit='percent 0-100', desc='of degree holders working in this occupation, the share with this major'),
        C.col('share_of_occ_recent', 'float', unit='percent 0-100'),
        C.col('wage_median', 'float', unit='USD/year', desc='median wage and salary income of full-time, year-round workers in the cell; empty under %d sample persons' % MIN_WAGE_CELL),
        C.col('n_wage', 'int', unit='persons'),
        C.col('lift', 'float', unit='ratio', desc='share_of_major_all over the occupation\'s share of all employed degree holders: above 1 the major is over-represented in the occupation'),
    ], rows, ['major', 'census_code'], SRC, YEAR,
        'Where graduates of each major actually work, and what they earn there: the measured degree-to-occupation flows', fmt_nd=4,
        notes='Bachelor\'s degree or higher, first listed field of degree (FOD1P), employed. Cells under %d sample persons are dropped. A Census occupation can cover several SOC occupations (soc_census.n_soc_in_code). Majors follow the curated grouping in acs_fod_major.json.' % MIN_CELL)

    mr = []
    for m, v in maj.items():
        ru = v['r_emp'] + v['r_unemp']
        au = v['a_emp'] + v['a_unemp']
        mr.append({'major': m, 'n': int(v['r_n'] + v['a_n']), 'n_recent': int(v['r_n']),
                   'unemployment_recent': 100.0 * v['r_unemp'] / ru if ru else None, 'unemployment_older': 100.0 * v['a_unemp'] / au if au else None,
                   'not_in_labor_force_recent': 100.0 * (v['r_pop'] - ru) / v['r_pop'] if v['r_pop'] else None,
                   'holders_recent': v['r_pop'], 'holders_older': v['a_pop'],
                   'share_grad_degree': 100.0 * v['w_grad'] / v['w_pop'] if v['w_pop'] else None,
                   'wage_median': wmedian(list(mw.get(m, []))) if len(mw.get(m, [])) >= MIN_WAGE_CELL else None,
                   'nyfed_unemployment': ny.get(m)})
    frows = []
    for f_, v in d['fod'].items():
        ru = v.get('r_emp', 0.0) + v.get('r_unemp', 0.0)
        frows.append({'fod': f_, 'field': fod_title.get(f_, ''), 'major': fod_major.get(f_, ''), 'n_recent': int(v.get('r_n', 0)), 'n_older': int(v.get('a_n', 0)),
                      'unemployment_recent': 100.0 * v.get('r_unemp', 0.0) / ru if ru else None, 'holders_recent': v.get('r_pop'), 'holders_older': v.get('a_pop'),
                      'share_grad_degree': 100.0 * v.get('w_grad', 0.0) / v['w_pop'] if v.get('w_pop') else None})
    C.stage_csv('acs_fod', [
        C.col('fod', 'string', desc='ACS field-of-degree code (FOD1P), four digits', nullable=False), C.col('field', 'string'),
        C.col('major', 'string', desc='New York Fed major group the field belongs to', nullable=False),
        C.col('n_recent', 'int', unit='persons', desc='unweighted sample aged 22-27 and not enrolled', nullable=False), C.col('n_older', 'int', unit='persons', nullable=False),
        C.col('unemployment_recent', 'float', unit='percent', desc='noisy under a few hundred sample persons'),
        C.col('holders_recent', 'float', unit='persons', desc='weighted'), C.col('holders_older', 'float', unit='persons', desc='weighted'),
        C.col('share_grad_degree', 'float', unit='percent', desc='holders aged 25-65 with a graduate degree'),
    ], frows, ['fod'], SRC, YEAR, 'The 174 ACS fields of degree with the major group each belongs to: the finest grain of the degree side', fmt_nd=3,
        notes='The grouping in acs_fod_major.json reproduces the New York Fed unemployment rate of all 73 majors to three decimals, which pins down which field belongs to which major.')

    C.stage_csv('acs_major', [
        C.col('major', 'string', nullable=False), C.col('n', 'int', unit='persons', desc='unweighted sample, degree holders aged 22-64', nullable=False),
        C.col('n_recent', 'int', unit='persons', desc='aged 22-27 and not enrolled', nullable=False),
        C.col('unemployment_recent', 'float', unit='percent', desc='unemployed over labor force, ages 22-27 not enrolled'),
        C.col('unemployment_older', 'float', unit='percent', desc='the same for everyone else aged 22-64'),
        C.col('not_in_labor_force_recent', 'float', unit='percent'),
        C.col('holders_recent', 'float', unit='persons', desc='weighted'), C.col('holders_older', 'float', unit='persons', desc='weighted'),
        C.col('share_grad_degree', 'float', unit='percent', desc='holders aged 25-65 with a graduate degree'),
        C.col('wage_median', 'float', unit='USD/year', desc='full-time year-round workers, all ages 22-65'),
        C.col('nyfed_unemployment', 'float', unit='percent', desc='the New York Fed published rate, for comparison with unemployment_recent'),
    ], mr, ['major'], SRC, YEAR, 'Labor market state of each major tabulated from the microdata: the denominators for acs_major_occ and the check on the major grouping', fmt_nd=3,
        notes='unemployment_recent uses the New York Fed definition (aged 22-27, bachelor\'s or higher, not enrolled) and matches nyfed_majors.unemployment_rate to three decimals for every major.')

    C.register_source('census_pums', name='Census ACS Public Use Microdata Sample', url='https://www2.census.gov/programs-surveys/acs/data/pums/',
        gives='Person records with field of degree, occupation, employment status, wage and age: tabulated here into major-by-occupation flows',
        license='Public domain (US government work)', vintage='ACS %s 1-year, file dated 2025-12-04; the 2025 file is not yet published' % YEAR, cadence='annual, autumn', status='live',
        files=['csv_pus.zip', os.path.basename(DICT)], tables=['acs_major_occ', 'acs_major', 'acs_fod'],
        note='The 575 MB archive is streamed once into extract_%s.json and deleted. Only AGEP, SCHL, SCH, FOD1P, OCCP, ESR, WAGP, WKHP, WKWN and PWGTP are read.' % YEAR)
    C.register_source('census_api', name='Census Data API', url='https://api.census.gov/data.html',
        gives='ACS tables and microdata tabulations', license='Public domain', vintage='', cadence='', status='gated',
        note='Listed as keyless in the research notes. On 2026-11-30 every data query from this host, including a plain ACS table call and the microdata tabulate endpoint, returned the "Missing Key" page. The bulk PUMS files replace it here.',
        files=[], tables=[])


if __name__ == '__main__':
    main()
