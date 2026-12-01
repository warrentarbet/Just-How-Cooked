import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

URL = 'https://www.bls.gov/oes/special-requests/oesm25all.zip'
ZIP = 'oesm25all.zip'
MEMBER = 'oesm25all/all_data_M_2025.xlsx'
SRC = 'BLS Occupational Employment and Wage Statistics, May 2025 (all_data_M_2025.xlsx)'
SRC_DATE = '2025-05'
TOP_H = 115.00
TOP_A = 239200.0
HOURS = 2080.0

AGG = {
    '13-1020': ['13-1021', '13-1022', '13-1023'],
    '13-2020': ['13-2022', '13-2023'],
    '21-1018': ['21-1011', '21-1014'],
    '25-2052': ['25-2055', '25-2056'],
    '25-9045': ['25-9042', '25-9043', '25-9049'],
    '29-2010': ['29-2011', '29-2012'],
    '31-1120': ['31-1121', '31-1122'],
    '39-7010': ['39-7011', '39-7012'],
    '47-4090': ['47-4091', '47-4099'],
    '51-2028': ['51-2022', '51-2023'],
    '51-2090': ['51-2092', '51-2099'],
    '53-1047': ['53-1042', '53-1043', '53-1044', '53-1049'],
}

WAGE = ['h_mean', 'a_mean', 'h_p10', 'h_p25', 'h_median', 'h_p75', 'h_p90', 'a_p10', 'a_p25', 'a_median', 'a_p75', 'a_p90']
RAW = {'h_mean': 'H_MEAN', 'a_mean': 'A_MEAN', 'h_p10': 'H_PCT10', 'h_p25': 'H_PCT25', 'h_median': 'H_MEDIAN', 'h_p75': 'H_PCT75', 'h_p90': 'H_PCT90',
       'a_p10': 'A_PCT10', 'a_p25': 'A_PCT25', 'a_median': 'A_MEDIAN', 'a_p75': 'A_PCT75', 'a_p90': 'A_PCT90'}
PAIRS = [('h_mean', 'a_mean'), ('h_p10', 'a_p10'), ('h_p25', 'a_p25'), ('h_median', 'a_median'), ('h_p75', 'a_p75'), ('h_p90', 'a_p90')]
BIT = {'mean': 1, 'p10': 2, 'p25': 4, 'median': 8, 'p75': 16, 'p90': 32}


def wage_cols():
    cols = [
        C.col('tot_emp', 'float', unit='jobs', desc='employment, rounded to 10, excludes the self-employed'),
        C.col('emp_prse', 'float', unit='percent', desc='relative standard error of employment'),
        C.col('h_mean', 'float', unit='USD/hour'), C.col('a_mean', 'float', unit='USD/year'),
        C.col('mean_prse', 'float', unit='percent', desc='relative standard error of the mean wage'),
        C.col('h_p10', 'float', unit='USD/hour'), C.col('h_p25', 'float', unit='USD/hour'), C.col('h_median', 'float', unit='USD/hour'),
        C.col('h_p75', 'float', unit='USD/hour'), C.col('h_p90', 'float', unit='USD/hour'),
        C.col('a_p10', 'float', unit='USD/year'), C.col('a_p25', 'float', unit='USD/year'), C.col('a_median', 'float', unit='USD/year'),
        C.col('a_p75', 'float', unit='USD/year'), C.col('a_p90', 'float', unit='USD/year'),
        C.col('wage_basis', 'string', desc='both: BLS published hourly and annual; annual: BLS published annual only and the hourly columns are annual/2080; hourly: BLS published hourly only and the annual columns are hourly*2080', nullable=False),
        C.col('topcode', 'int', desc='bitmask of top-coded cells, 1 mean, 2 p10, 4 p25, 8 median, 16 p75, 32 p90. BLS prints # there, footnoted as a wage at or above $115.00/hour or $239,200/year; the stored value is that floor, or the highest lower percentile BLS did publish in the row when that is larger, so it is a lower bound and percentiles stay ordered', nullable=False),
    ]
    return cols


def conv(d):
    out = {
        'occ_code': d['OCC_CODE'], 'o_group': d['O_GROUP'],
        'tot_emp': C.fnum(d['TOT_EMP']), 'emp_prse': C.fnum(d['EMP_PRSE']), 'mean_prse': C.fnum(d['MEAN_PRSE']),
        'jobs_1000': C.fnum(d['JOBS_1000']), 'loc_quotient': C.fnum(d['LOC_QUOTIENT']),
        'pct_total': C.fnum(d['PCT_TOTAL']), 'pct_rpt': C.fnum(d['PCT_RPT']),
    }
    top = 0
    for k in WAGE:
        raw = d[RAW[k]]
        if isinstance(raw, str) and raw.strip() == '#':
            out[k] = TOP_H if k.startswith('h_') else TOP_A
            top |= BIT[k[2:]]
        else:
            out[k] = C.fnum(raw)
    if top:
        for pre, floor in (('h_', TOP_H), ('a_', TOP_A)):
            best = floor
            for q in ('p10', 'p25', 'median', 'p75', 'p90'):
                k = pre + q
                if top & BIT[q]:
                    out[k] = best
                elif out[k] is not None and out[k] > best:
                    best = out[k]
    ann = str(d['ANNUAL'] or '').strip().upper() == 'TRUE'
    hr = str(d['HOURLY'] or '').strip().upper() == 'TRUE'
    basis = 'both'
    if ann or (out['a_median'] is not None and out['h_median'] is None and out['h_mean'] is None):
        basis = 'annual'
        for h, a in PAIRS:
            if out[h] is None and out[a] is not None:
                out[h] = round(out[a] / HOURS, 2)
    elif hr or (out['h_median'] is not None and out['a_median'] is None and out['a_mean'] is None):
        basis = 'hourly'
        for h, a in PAIRS:
            if out[a] is None and out[h] is not None:
                out[a] = round(out[h] * HOURS, 0)
    out['wage_basis'] = basis
    out['topcode'] = top
    return out


def main():
    C.fetch('bls_oews', URL, timeout=900)
    import openpyxl
    z = zipfile.ZipFile(C.src_path('bls_oews', ZIP))
    with z.open(MEMBER) as f:
        data = io.BytesIO(f.read())
    wb = openpyxl.load_workbook(data, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    hdr = None
    nat = {}
    st = {}
    ma = {}
    ind = {}
    areas = {}
    titles = {}
    naics = {}
    n = 0
    for row in ws.iter_rows(values_only=True):
        if hdr is None:
            hdr = [str(c).strip() for c in row]
            continue
        n += 1
        d = dict(zip(hdr, row))
        at = str(d['AREA_TYPE'])
        ig = d['I_GROUP']
        code = d['OCC_CODE']
        og = d['O_GROUP']
        titles.setdefault(code, {})[og] = C.norm_text(d['OCC_TITLE'])
        if at == '1':
            if ig == 'cross-industry':
                tgt, key = nat, (code,)
            elif ig in ('sector', '3-digit', '4-digit'):
                nk = str(d['NAICS']).strip()
                tgt, key = ind, (nk, ig, str(d['OWN_CODE']), code)
                naics[(nk, ig)] = C.norm_text(d['NAICS_TITLE'])
            else:
                continue
        elif at in ('2', '3'):
            tgt, key = st, (d['PRIM_STATE'], code)
            areas[str(d['AREA'])] = (C.norm_text(d['AREA_TITLE']), at, d['PRIM_STATE'])
        elif at in ('4', '6'):
            tgt, key = ma, (str(d['AREA']), code)
            areas[str(d['AREA'])] = (C.norm_text(d['AREA_TITLE']), at, d['PRIM_STATE'])
        else:
            continue
        if key in tgt and tgt[key]['o_group'] == 'detailed':
            continue
        r = conv(d)
        if at in ('2', '3'):
            r['state'] = d['PRIM_STATE']
        elif at in ('4', '6'):
            r['area'] = str(d['AREA'])
            r['state'] = d['PRIM_STATE']
        elif tgt is ind:
            r['naics'] = key[0]
            r['i_group'] = ig
            r['own_code'] = key[2]
        tgt[key] = r
    wb.close()
    C.log('read', n, 'rows; national', len(nat), 'state', len(st), 'metro', len(ma), 'industry', len(ind))

    uni = C.soc_universe()
    det = set(k[0] for k, r in nat.items() if r['o_group'] == 'detailed')
    for agg, members in AGG.items():
        if agg not in det:
            raise SystemExit('OEWS aggregate %s missing' % agg)
        for mcode in members:
            if mcode in det or mcode not in uni:
                raise SystemExit('aggregate member %s unexpected' % mcode)
    member_of = {mm: a for a, ms in AGG.items() for mm in ms}
    unknown = sorted(c for c in det if c not in uni and c not in AGG)
    if unknown:
        raise SystemExit('OEWS detailed codes with no SOC mapping: %s' % unknown)

    occ_rows = []
    for code, t in titles.items():
        lv = 'detailed' if 'detailed' in t else sorted(t)[0]
        members = AGG.get(code, [code] if code in uni else [])
        occ_rows.append({'occ_code': code, 'title': t.get('detailed') or list(t.values())[0], 'o_group': lv,
                         'is_soc_detailed': 1 if code in uni else 0, 'is_aggregate': 1 if code in AGG else 0, 'members': ' '.join(members)})
    C.stage_csv('oews_occ', [
        C.col('occ_code', 'string', desc='OEWS occupation code: a SOC 2018 code or an OEWS aggregate', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('o_group', 'string', desc='total, major, minor, broad or detailed (detailed is the finest level OEWS publishes)', nullable=False),
        C.col('is_soc_detailed', 'bool', nullable=False),
        C.col('is_aggregate', 'bool', desc='1 for the 12 OEWS codes that combine several SOC detailed occupations', nullable=False),
        C.col('members', 'string', desc='space-separated SOC 2018 detailed codes the row prices'),
    ], occ_rows, ['occ_code'], SRC, SRC_DATE, 'Every occupation code in the May 2025 OEWS files and the SOC 2018 detailed codes each one prices')

    xw = []
    for s in sorted(uni):
        if s in det:
            xw.append({'soc': s, 'oews_code': s, 'oews_level': 'detailed'})
        elif s in member_of:
            xw.append({'soc': s, 'oews_code': member_of[s], 'oews_level': 'aggregate'})
        else:
            xw.append({'soc': s, 'oews_code': '', 'oews_level': 'none'})
    C.stage_csv('soc_oews', [
        C.col('soc', 'string', nullable=False),
        C.col('oews_code', 'string', desc='the OEWS code whose wages apply; empty for the 20 occupations OEWS does not price (legislators, fishing and hunting workers, military)'),
        C.col('oews_level', 'string', desc='detailed (same code), aggregate (an OEWS combination of detailed occupations) or none', nullable=False),
    ], xw, ['soc'], SRC, SRC_DATE, 'SOC 2018 detailed occupation to the OEWS code that prices it', soc_col='soc')

    base = [C.col('occ_code', 'string', desc='OEWS occupation code; join occupations.oews_code', nullable=False),
            C.col('o_group', 'string', desc='total, major, minor, broad or detailed', nullable=False)]

    nrows = list(nat.values())
    C.stage_csv('oews_national', base + wage_cols(), nrows, ['occ_code'], SRC, SRC_DATE,
        'National cross-industry employment and wages by occupation, mean and five percentiles, hourly and annual', notes=NOTES)

    srows = list(st.values())
    C.stage_csv('oews_state', [C.col('state', 'string', desc='USPS code: 50 states, DC, PR, GU, VI', nullable=False)] + base + [
        C.col('jobs_1000', 'float', unit='jobs per 1,000', desc='jobs in the occupation per 1,000 jobs in the state'),
        C.col('loc_quotient', 'float', unit='ratio', desc='state share of employment in the occupation over the national share'),
    ] + wage_cols(), srows, ['state', 'occ_code'], SRC, SRC_DATE,
        'State employment and wages by occupation, with location quotients', notes=NOTES)

    mrows = list(ma.values())
    C.stage_csv('oews_metro', [C.col('area', 'string', desc='CBSA code for metropolitan areas (NECTA-free 2023 delineations), or the OEWS nonmetropolitan area code', nullable=False),
                               C.col('state', 'string', desc='primary state of the area', nullable=False)] + base + [
        C.col('jobs_1000', 'float', unit='jobs per 1,000'),
        C.col('loc_quotient', 'float', unit='ratio'),
    ] + wage_cols(), mrows, ['area', 'occ_code'], SRC, SRC_DATE,
        'Metropolitan and nonmetropolitan area employment and wages by occupation', notes=NOTES)

    arows = [{'area': a, 'title': v[0], 'area_type': {'2': 'state', '3': 'territory', '4': 'metro', '6': 'nonmetro'}[v[1]], 'state': v[2]} for a, v in areas.items()]
    C.stage_csv('oews_areas', [
        C.col('area', 'string', desc='state FIPS, CBSA code or OEWS nonmetropolitan area code', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('area_type', 'string', desc='state, territory, metro or nonmetro', nullable=False),
        C.col('state', 'string', desc='primary state, USPS code', nullable=False),
    ], arows, ['area'], SRC, SRC_DATE, 'Areas in the OEWS files')

    irows = list(ind.values())
    C.stage_csv('oews_industry', [
        C.col('naics', 'string', desc='NAICS code as OEWS prints it: two digits for a sector (or a range like 31-33), six digits zero-padded for 3- and 4-digit industries', nullable=False),
        C.col('i_group', 'string', desc='sector, 3-digit or 4-digit', nullable=False),
        C.col('own_code', 'string', desc='ownership: 5 private; 1235 all; 123 government; 235, 35, 57, 58, 59 OEWS combinations', nullable=False),
    ] + base + [
        C.col('pct_total', 'float', unit='percent 0-100', desc='share of the industry employment in this occupation'),
        C.col('pct_rpt', 'float', unit='percent 0-100', desc='share of establishments in the industry reporting the occupation'),
    ] + wage_cols(), irows, ['naics', 'i_group', 'own_code', 'occ_code'], SRC, SRC_DATE,
        'National employment and wages by occupation within each NAICS sector, 3-digit and 4-digit industry: what a sector pays for a position and how much of the sector the position is', notes=NOTES)

    C.stage_csv('oews_naics', [
        C.col('naics', 'string', nullable=False), C.col('i_group', 'string', nullable=False), C.col('title', 'string', nullable=False),
    ], [{'naics': k[0], 'i_group': k[1], 'title': v} for k, v in naics.items()], ['naics', 'i_group'], SRC, SRC_DATE, 'Industry titles for oews_industry')

    C.register_source('bls_oews', name='BLS Occupational Employment and Wage Statistics (OEWS)', url='https://www.bls.gov/oes/tables.htm',
        gives='Employment and wages (mean, 10/25/50/75/90th percentiles, hourly and annual) for 830 occupations: national, 50 states + DC + territories, 530 metropolitan and nonmetropolitan areas, and by NAICS industry',
        license='Public domain (US government work)', vintage='May 2025 estimates, released 2026-05-15',
        cadence='annual, each spring', status='live, fetched through web.archive.org', files=[ZIP],
        note='www.bls.gov blocks unidentified automated clients (403). Fetched from the Wayback Machine capture in _fetch.json. Spot-checked against the keyless BLS API v1 (api.bls.gov), which is live but limited to 25 queries a day per address. The 80 MB archive can be deleted after staging and fetched again.',
        tables=['oews_occ', 'soc_oews', 'oews_national', 'oews_state', 'oews_metro', 'oews_areas', 'oews_industry', 'oews_naics'])
    C.register_source('bls_api', name='BLS Public Data API v1', url='https://api.bls.gov/publicAPI/v1/timeseries/data/',
        gives='Any BLS series by id, without a key: used here only to check staged OEWS values against the live source',
        license='Public domain (US government work)', vintage='live', cadence='with each OEWS release', status='live, 25 queries a day per address',
        files=['oews_spotcheck_1.json'], tables=[],
        note='One query of 25 series on 2026-11-30: all 16 national, state and metro values compared equal the staged table (for example software developers 15-1252: employment 1,687,890, annual mean 148,100; San Francisco metro annual mean 193,430). The same call returned the footnote behind the # cells. The daily quota is shared by everything on this address, so the check is not part of refresh.sh.')


NOTES = 'Keyed by the OEWS occupation code; soc_oews maps each SOC 2018 detailed occupation to it. Rows for major, minor and broad groups and the all-occupations total (00-0000) are kept for fallbacks. An empty wage cell is one BLS did not publish. Where OEWS repeats a row as both broad and detailed, the detailed row is kept. 2,080 hours converts between annual and hourly where BLS publishes only one (wage_basis).'


if __name__ == '__main__':
    main()
