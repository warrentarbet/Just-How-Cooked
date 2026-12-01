import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

BASE = 'https://www.bls.gov/emp/'
FILES = {
    'occupation.xlsx': 'ind-occ-matrix/occupation.xlsx',
    'ai-exposure-categories.xlsx': 'ind-occ-matrix/ai-exposure-categories.xlsx',
    'education.xlsx': 'ind-occ-matrix/education.xlsx',
    'matrix.xlsx': 'ind-occ-matrix/matrix.xlsx',
    'skills.xlsx': 'skills/skills.xlsx',
    'nem-onet-to-soc-crosswalk.xlsx': 'classifications-crosswalks/nem-onet-to-soc-crosswalk.xlsx',
    'nem-occupational-coverage.xlsx': 'classifications-crosswalks/nem-occupational-coverage.xlsx',
    'nem-occcode-acs-crosswalk.xlsx': 'classifications-crosswalks/nem-occcode-acs-crosswalk.xlsx',
    'nem-occcode-cps-crosswalk.xlsx': 'classifications-crosswalks/nem-occcode-cps-crosswalk.xlsx',
}
SRC = 'BLS Employment Projections 2025-35 (released 2026-08-27)'
SRC_DATE = '2026-08-27'
EDU_RANK = {
    'No formal educational credential': 1, 'High school diploma or equivalent': 2, 'Some college, no degree': 3,
    'Postsecondary nondegree award': 4, "Associate's degree": 5, "Bachelor's degree": 6, "Master's degree": 7, 'Doctoral or professional degree': 8,
}
AI_RANK = {'Low': 1, 'Moderate': 2, 'High': 3, 'Very high': 4}
CODE = re.compile(r'^\d{2}-\d{4}$')
AI_RE = re.compile(r'artificial intelligence|\bAI\b|generative|machine learning|chatbot|large language', re.I)
AUTO_RE = re.compile(r'automat|robot|software|self-service|self-checkout|online|digital|technolog|computer', re.I)


def clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if s in ('—', '-', '', '–'):
            return None
        return re.sub(r'\[\d+\]$', '', s).strip()
    return v


def table(fname, sheet, min_cols=3):
    hdr = None
    for row in C.xlsx_rows(C.src_path('bls_ep', fname), sheet):
        if hdr is None:
            if row and len(row) >= min_cols and row[1] and 'code' in str(row[1]).lower():
                hdr = [C.norm_text(c) for c in row]
            continue
        if not row or len(row) < 2 or not row[1]:
            continue
        code = str(row[1]).strip()
        if not CODE.match(code):
            continue
        yield hdr, [clean(c) for c in row]


def main():
    for name, path in FILES.items():
        C.fetch('bls_ep', BASE + path, name=name)

    occ = collections.OrderedDict()
    title_line = None
    for row in C.xlsx_rows(C.src_path('bls_ep', 'occupation.xlsx'), 'Table 1.2'):
        title_line = str(row[0])
        break
    if '2025' not in title_line or '35' not in title_line:
        raise SystemExit('unexpected projections vintage: ' + title_line)
    for hdr, r in table('occupation.xlsx', 'Table 1.2'):
        code = r[1]
        occ[code] = {
            'nem_code': code, 'title': C.norm_text(r[0]), 'occ_type': 'summary' if r[2] == 'Summary' else 'line',
            'emp_2025': C.fnum(r[3]), 'emp_2035': C.fnum(r[4]), 'change_num': C.fnum(r[7]), 'change_pct': C.fnum(r[8]),
            'pct_self_employed': C.fnum(r[9]), 'openings': C.fnum(r[10]), 'median_wage': C.fnum(r[11]),
            'entry_education': r[12], 'entry_education_rank': EDU_RANK.get(r[12]), 'work_experience': r[13], 'ojt': r[14],
        }
    for hdr, r in table('occupation.xlsx', 'Table 1.10'):
        o = occ.get(r[1])
        if o:
            o['exit_rate'] = C.fnum(r[7])
            o['transfer_rate'] = C.fnum(r[8])
            o['separations_rate'] = C.fnum(r[9])
    n_ai = 0
    for hdr, r in table('ai-exposure-categories.xlsx', 'AI Exposure Categories'):
        o = occ.get(r[1])
        if o and r[12]:
            o['ai_exposure'] = r[12]
            o['ai_exposure_rank'] = AI_RANK.get(r[12])
            n_ai += 1
    att = ['attain_lt_hs', 'attain_hs', 'attain_some_college', 'attain_associate', 'attain_bachelor', 'attain_master', 'attain_doctoral']
    for hdr, r in table('education.xlsx', 'Table 5.3'):
        o = occ.get(r[1])
        if o:
            for i, k in enumerate(att):
                o[k] = C.fnum(r[2 + i])
            vals = [o[k] for k in att if o[k] is not None]
            if len(vals) == 7:
                o['attain_ba_plus'] = o['attain_bachelor'] + o['attain_master'] + o['attain_doctoral']
    C.log('occupations', len(occ), 'with BLS AI exposure', n_ai)

    cols = [
        C.col('nem_code', 'string', desc='National Employment Matrix occupation code: a SOC 2018 code or a BLS aggregate; join occupations.nem_code', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('occ_type', 'string', desc='line (a detailed occupation) or summary (a group)', nullable=False),
        C.col('emp_2025', 'float', unit='thousand jobs', desc='employment 2025, includes the self-employed'),
        C.col('emp_2035', 'float', unit='thousand jobs', desc='projected employment 2035'),
        C.col('change_num', 'float', unit='thousand jobs', desc='projected change 2025-35'),
        C.col('change_pct', 'float', unit='percent', desc='projected change 2025-35; the all-occupations figure is 3.5'),
        C.col('pct_self_employed', 'float', unit='percent 0-100'),
        C.col('openings', 'float', unit='thousand openings/year', desc='annual average openings 2025-35 from growth plus separations'),
        C.col('median_wage', 'float', unit='USD/year', desc='OEWS May 2025 median annual wage as printed by EP'),
        C.col('entry_education', 'string', desc='typical education needed for entry'),
        C.col('entry_education_rank', 'int', unit='1-8', desc='1 no formal credential, 2 high school, 3 some college, 4 postsecondary nondegree, 5 associate, 6 bachelor, 7 master, 8 doctoral or professional'),
        C.col('work_experience', 'string', desc='work experience in a related occupation: None, Less than 5 years, 5 years or more'),
        C.col('ojt', 'string', desc='typical on-the-job training'),
        C.col('exit_rate', 'float', unit='percent/year', desc='labor force exit rate, 2025-35 annual average'),
        C.col('transfer_rate', 'float', unit='percent/year', desc='occupational transfer rate, 2025-35 annual average'),
        C.col('separations_rate', 'float', unit='percent/year', desc='total occupational separations rate'),
        C.col('ai_exposure', 'string', desc='BLS relative AI exposure category: Low, Moderate, High, Very high'),
        C.col('ai_exposure_rank', 'int', unit='1-4', desc='1 Low, 2 Moderate, 3 High, 4 Very high'),
    ]
    anames = ['less than high school', 'high school diploma', 'some college, no degree', "associate's degree", "bachelor's degree", "master's degree", 'doctoral or professional degree']
    for k, nm in zip(att, anames):
        cols.append(C.col(k, 'float', unit='percent 0-100', desc='share of workers 25 and older in the occupation whose highest attainment is: ' + nm + ' (ACS 2023-24)'))
    cols.append(C.col('attain_ba_plus', 'float', unit='percent 0-100', desc="derived: bachelor's degree or more"))
    C.stage_csv('ep_occupations', cols, list(occ.values()), ['nem_code'], SRC, SRC_DATE,
        'Employment 2025 and projected 2035, openings, separations, entry requirements, educational attainment of incumbents, and the BLS relative AI exposure category, by occupation',
        notes='BLS built the AI exposure category from five public sources and says exposure "does not imply job loss, productivity gains, automation probability, or wage effects". Summary rows carry no entry requirements or AI category.')

    uni = C.soc_universe()
    lines = set(c for c, o in occ.items() if o['occ_type'] == 'line')
    xw = collections.defaultdict(set)
    for row in C.xlsx_rows(C.src_path('bls_ep', 'nem-onet-to-soc-crosswalk.xlsx'), 'ONET to SOC crosswalk'):
        if not row or len(row) < 4 or not row[1] or not re.match(r'^\d{2}-\d{4}\.\d{2}$', str(row[1]).strip()):
            continue
        nem = str(row[3]).strip()
        if CODE.match(nem):
            xw[C.soc6(row[1])].add(nem)
    rows = []
    miss = []
    for s in sorted(uni):
        if s in lines:
            rows.append({'soc': s, 'nem_code': s, 'nem_level': 'detailed'})
            continue
        cands = [c for c in xw.get(s, ()) if c in lines]
        if len(cands) == 1:
            rows.append({'soc': s, 'nem_code': cands[0], 'nem_level': 'aggregate'})
            continue
        broad = s[:6] + '0'
        if broad in lines:
            rows.append({'soc': s, 'nem_code': broad, 'nem_level': 'aggregate'})
            continue
        rows.append({'soc': s, 'nem_code': '', 'nem_level': 'none'})
        miss.append(s)
    C.log('SOC without a projections row:', len(miss), miss[:25])
    C.stage_csv('soc_nem', [
        C.col('soc', 'string', nullable=False),
        C.col('nem_code', 'string', desc='the National Employment Matrix line item that covers the occupation; empty for military occupations, which BLS does not project'),
        C.col('nem_level', 'string', desc='detailed (same code), aggregate (a BLS combination) or none', nullable=False),
    ], rows, ['soc'], SRC + '; BLS O*NET-SOC to NEM crosswalk', SRC_DATE, 'SOC 2018 detailed occupation to the projections row that covers it', soc_col='soc')

    fr = []
    for hdr, r in table('occupation.xlsx', 'Table 1.12'):
        text = C.norm_text(r[4])
        kind = text.split(' - ')[0].strip() if ' - ' in text else ''
        low = text.lower()
        direction = 'decrease' if 'share decreases' in low or 'decreas' in low.split(' as ')[0] else ('increase' if 'share increases' in low or 'increas' in low.split(' as ')[0] else '')
        fr.append({
            'nem_code': r[1], 'industry_code': str(r[3]).strip(), 'industry': C.norm_text(r[2]), 'kind': kind, 'direction': direction,
            'mentions_ai': 1 if AI_RE.search(text) else 0, 'mentions_automation': 1 if AUTO_RE.search(text) else 0, 'factor': text,
        })
    C.stage_csv('ep_factors', [
        C.col('nem_code', 'string', nullable=False),
        C.col('industry_code', 'string', desc='National Employment Matrix industry code; TE1000 is all industries', nullable=False),
        C.col('industry', 'string'),
        C.col('kind', 'string', desc='BLS label before the dash: Productivity change, Demand change, Capital/labor substitution and so on'),
        C.col('direction', 'string', desc='derived from the text: increase or decrease of the occupation share of industry employment'),
        C.col('mentions_ai', 'bool', desc='derived: the text names artificial intelligence, AI, generative, machine learning or chatbots', nullable=False),
        C.col('mentions_automation', 'bool', desc='derived: the text names automation, robots, software, online or digital technology', nullable=False),
        C.col('factor', 'string', desc='the BLS sentence, verbatim', nullable=False),
    ], fr, ['nem_code', 'industry_code'], SRC + ', Table 1.12', SRC_DATE,
        'The reasons BLS analysts give for changing an occupation\'s share of an industry in the 2025-35 projections; the sentences that name AI are quotable, sourced statements about a position')

    mr = []
    for i, row in enumerate(C.xlsx_rows(C.src_path('bls_ep', 'matrix.xlsx'), 'Matrix')):
        if i == 0 or not row or not row[2]:
            continue
        code = str(row[2]).strip()
        if not CODE.match(code):
            continue
        mr.append({
            'nem_code': code, 'industry_code': str(row[4]).strip(), 'occ_type': 'summary' if row[0] == 'Summary' else 'line',
            'industry_type': 'summary' if row[1] == 'Summary' else 'line',
            'emp_2025': C.fnum(row[6]), 'pct_of_industry_2025': C.fnum(row[7]), 'pct_of_occupation_2025': C.fnum(row[8]),
            'emp_2035': C.fnum(row[9]), 'pct_of_industry_2035': C.fnum(row[10]), 'pct_of_occupation_2035': C.fnum(row[11]),
            'change_num': C.fnum(row[12]), 'change_pct': C.fnum(row[13]),
        })
    inds = collections.OrderedDict()
    for i, row in enumerate(C.xlsx_rows(C.src_path('bls_ep', 'matrix.xlsx'), 'Matrix')):
        if i == 0 or not row or not row[4]:
            continue
        inds[str(row[4]).strip()] = (C.norm_text(row[5]), 'summary' if row[1] == 'Summary' else 'line')
    C.stage_csv('ep_matrix', [
        C.col('nem_code', 'string', nullable=False),
        C.col('industry_code', 'string', desc='National Employment Matrix industry code (NAICS based, six characters; TE1000 all industries, TE1100 self-employed)', nullable=False),
        C.col('occ_type', 'string', nullable=False), C.col('industry_type', 'string', nullable=False),
        C.col('emp_2025', 'float', unit='thousand jobs'),
        C.col('pct_of_industry_2025', 'float', unit='percent 0-100', desc='share of the industry employment in this occupation'),
        C.col('pct_of_occupation_2025', 'float', unit='percent 0-100', desc='share of the occupation employed in this industry'),
        C.col('emp_2035', 'float', unit='thousand jobs'),
        C.col('pct_of_industry_2035', 'float', unit='percent 0-100'),
        C.col('pct_of_occupation_2035', 'float', unit='percent 0-100'),
        C.col('change_num', 'float', unit='thousand jobs'),
        C.col('change_pct', 'float', unit='percent'),
    ], mr, ['nem_code', 'industry_code'], SRC + ', National Employment Matrix', SRC_DATE,
        'Occupation by industry employment 2025 and projected 2035: where each position is employed and how BLS expects that to change sector by sector')
    C.stage_csv('ep_industries', [
        C.col('industry_code', 'string', nullable=False), C.col('title', 'string', nullable=False), C.col('industry_type', 'string', nullable=False),
    ], [{'industry_code': k, 'title': v[0], 'industry_type': v[1]} for k, v in inds.items()], ['industry_code'], SRC, SRC_DATE, 'Industry titles for ep_matrix and ep_factors')

    sk = []
    skills = None
    for hdr, r in table('skills.xlsx', 'Table 6.5'):
        if skills is None:
            skills = hdr[2:]
        row = {'nem_code': r[1]}
        for i, nm in enumerate(skills):
            row['sk_' + re.sub(r'[^a-z0-9]+', '_', nm.lower()).strip('_')] = C.fnum(r[2 + i])
        sk.append(row)
    scols = [C.col('nem_code', 'string', nullable=False)]
    for nm in skills:
        scols.append(C.col('sk_' + re.sub(r'[^a-z0-9]+', '_', nm.lower()).strip('_'), 'float', unit='percentile 0-100', desc='percentile rank of the occupation on the BLS skill category: ' + nm))
    C.stage_csv('ep_skills', scols, sk, ['nem_code'], SRC + ', Table 6.5', SRC_DATE,
        'BLS Employment Projections skills data: percentile rank of each occupation on 17 skill categories (built by BLS from O*NET)')

    er = []
    for row in C.xlsx_rows(C.src_path('bls_ep', 'education.xlsx'), 'Table 5.1'):
        if row and row[0] and isinstance(row[1], (int, float)):
            er.append({'attainment': C.norm_text(row[0]), 'weekly_earnings': C.fnum(row[1]), 'unemployment_rate': C.fnum(row[2])})
    C.stage_csv('ep_education_pay', [
        C.col('attainment', 'string', nullable=False),
        C.col('weekly_earnings', 'float', unit='USD/week', desc='median usual weekly earnings, full-time workers 25 and older, 2025'),
        C.col('unemployment_rate', 'float', unit='percent', desc='2025 annual average, 25 and older'),
    ], er, ['attainment'], SRC + ', Table 5.1 (Current Population Survey)', '2025', 'Unemployment and earnings by educational attainment, 2025')

    C.register_source('bls_ep', name='BLS Employment Projections', url='https://www.bls.gov/emp/',
        gives='Employment 2025 and projected 2035, annual openings, separations, typical entry education, experience and training, incumbents\' attainment, the industry-occupation matrix, analysts\' stated factors (Table 1.12), 17 skill percentiles, and the BLS relative AI exposure category',
        license='Public domain (US government work)', vintage='2025-35 projections, released 2026-08-27; occupation.xlsx revised 2026-10-23',
        cadence='annual, late August', status='live, fetched through web.archive.org', files=list(FILES),
        note='www.bls.gov blocks unidentified automated clients; fetched from Wayback Machine captures named in _fetch.json.',
        tables=['ep_occupations', 'soc_nem', 'ep_factors', 'ep_matrix', 'ep_industries', 'ep_skills', 'ep_education_pay'])


if __name__ == '__main__':
    main()
