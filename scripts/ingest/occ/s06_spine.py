import collections
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C


def have(name, col='soc'):
    p1 = os.path.join(C.STAGE, name + '.csv')
    if not os.path.exists(p1):
        return None
    return set(r[col] for r in C.read_stage(name) if r.get(col))


def main():
    soc = C.read_stage('soc')
    title = {r['soc']: r['title'] for r in soc}
    det = [r for r in soc if r['level'] == 'detailed']
    oews = {r['soc']: r for r in C.read_stage('soc_oews')}
    nem = {r['soc']: r for r in C.read_stage('soc_nem')}
    cen = {r['soc']: r for r in C.read_stage('soc_census')}
    nat = {r['occ_code']: r for r in C.read_stage('oews_national')}
    ep = {r['nem_code']: r for r in C.read_stage('ep_occupations')}
    onet = collections.defaultdict(list)
    for r in C.read_stage('onet_occupations'):
        onet[r['soc']].append(r)
    om = collections.Counter(r['oews_code'] for r in oews.values() if r['oews_code'])
    nm = collections.Counter(r['nem_code'] for r in nem.values() if r['nem_code'])

    sets = {
        'has_tasks': have('onet_tasks'), 'has_work_context': have('occ_work_context'), 'has_exposure': None, 'has_cost_test': have('cost_test_occ'),
        'has_aei_usage': have('aei_occ'), 'has_cip': have('cip_soc'), 'has_grad_supply': have('soc_grad_supply'),
    }
    ex = None
    if os.path.exists(os.path.join(C.STAGE, 'exposure_occ.csv')):
        ex = {r['soc']: r for r in C.read_stage('exposure_occ')}
    rows = []
    for r in det:
        s = r['soc']
        o = oews[s]
        n = nem[s]
        oc = o['oews_code']
        w = nat.get(oc) if oc else None
        e = ep.get(n['nem_code']) if n['nem_code'] else None
        lst = onet.get(s, [])
        base = [x for x in lst if x['is_base'] == '1']
        jz = [float(x['job_zone']) for x in (base or lst) if x['job_zone']]
        row = {
            'soc': s, 'title': r['title'], 'major': r['major'], 'major_title': title.get(r['major'], ''), 'minor': r['minor'], 'broad': r['broad'],
            'oews_code': oc, 'oews_level': o['oews_level'], 'oews_members': om.get(oc) if oc else None,
            'nem_code': n['nem_code'], 'nem_level': n['nem_level'], 'nem_members': nm.get(n['nem_code']) if n['nem_code'] else None,
            'census_code': cen[s]['census_code'] if s in cen else '',
            'n_onet': len(lst), 'n_tasks': sum(int(x['n_tasks']) for x in lst), 'job_zone': (sum(jz) / len(jz)) if jz else None,
            'is_all_other': 1 if 'All Other' in r['title'] else 0, 'is_military': 1 if s.startswith('55-') else 0,
            'emp_oews': (float(w['tot_emp']) / om[oc]) if (w and w['tot_emp']) else None,
            'wage_hourly_median': C.fnum(w['h_median']) if w else None, 'wage_annual_median': C.fnum(w['a_median']) if w else None,
            'wage_basis': w['wage_basis'] if w else '',
            'has_wage': 1 if w and w['a_median'] else 0, 'has_projection': 1 if e else 0,
        }
        for k, st in sets.items():
            if st is not None:
                row[k] = 1 if s in st else 0
        if ex is not None:
            x = ex.get(s)
            row['has_exposure'] = 1 if (x and x['consensus']) else 0
            row['n_exposure_measures'] = int(x['n_measures']) if x else 0
            row['exposure_fill_level'] = x['fill_level'] if x else ''
        rows.append(row)
    cols = [
        C.col('soc', 'string', desc='SOC 2018 detailed occupation code: the canonical occupation key', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('major', 'string', nullable=False), C.col('major_title', 'string'), C.col('minor', 'string', nullable=False), C.col('broad', 'string', nullable=False),
        C.col('oews_code', 'string', desc='OEWS occupation code that prices it; join oews_national, oews_state, oews_metro, oews_industry on occ_code; empty when OEWS has no wage'),
        C.col('oews_level', 'string', desc='detailed, aggregate or none', nullable=False),
        C.col('oews_members', 'int', desc='SOC occupations sharing that OEWS code'),
        C.col('nem_code', 'string', desc='BLS projections code; join ep_occupations, ep_matrix, ep_factors, ep_skills on nem_code'),
        C.col('nem_level', 'string', nullable=False), C.col('nem_members', 'int'),
        C.col('census_code', 'string', desc='2018 Census occupation code; join cps_occ_age and acs tables'),
        C.col('n_onet', 'int', desc='O*NET-SOC codes under this occupation', nullable=False), C.col('n_tasks', 'int', nullable=False),
        C.col('job_zone', 'float', unit='1-5', desc='O*NET job zone (mean over detail codes when there is no .00 code)'),
        C.col('is_all_other', 'bool', desc='1 for residual "All Other" occupations, which O*NET does not describe', nullable=False),
        C.col('is_military', 'bool', nullable=False),
        C.col('emp_oews', 'float', unit='jobs', desc='OEWS May 2025 employment; an aggregate OEWS row is split evenly over its members'),
        C.col('wage_hourly_median', 'float', unit='USD/hour', desc='national median, OEWS May 2025'),
        C.col('wage_annual_median', 'float', unit='USD/year'),
        C.col('wage_basis', 'string', desc='both, annual (hourly derived) or hourly (annual derived)'),
        C.col('has_wage', 'bool', nullable=False), C.col('has_projection', 'bool', nullable=False),
        C.col('has_tasks', 'bool'), C.col('has_work_context', 'bool'), C.col('has_exposure', 'bool', desc='1 when the occupation has its own consensus (both theory and usage measures)'),
        C.col('has_cost_test', 'bool'), C.col('has_aei_usage', 'bool'), C.col('has_cip', 'bool'), C.col('has_grad_supply', 'bool'),
        C.col('n_exposure_measures', 'int', desc='language-model exposure measures covering the occupation, 0-7'),
        C.col('exposure_fill_level', 'string', desc='own, own_partial, broad, minor, major or empty: where exposure_occ.consensus_filled came from'),
    ]
    C.stage_csv('occupations', cols, rows, ['soc'], 'Built by this project from soc, soc_oews, soc_nem, soc_census, onet_occupations, oews_national, ep_occupations, exposure_occ', C.today(),
        'The spine: all 867 SOC 2018 detailed occupations with the key each source family joins on and a flag for what exists', soc_col='soc')
    m = C.load_manifest()
    priced = sum(1 for r in rows if r['oews_code'])
    m['universe'] = {
        'soc2018_detailed': len(rows), 'oews_priced': priced, 'oews_detailed_codes': len(set(r['oews_code'] for r in rows if r['oews_code'])),
        'note': 'Every coverage block counts distinct SOC 2018 detailed occupations (of %d) and how many of the %d that OEWS prices. "Roughly 830" is the %d occupation codes OEWS publishes at its most detailed level, which price %d SOC occupations; the other %d are legislators, fishing and hunting workers and the military occupations.' % (
            len(rows), priced, len(set(r['oews_code'] for r in rows if r['oews_code'])), priced, len(rows) - priced),
    }
    C.save_manifest(m)


if __name__ == '__main__':
    main()
