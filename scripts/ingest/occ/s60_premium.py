import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

EDITORIAL = os.path.join(C.HERE, 'human_premium.csv')
GROUNDS = ('money', 'health', 'liberty', 'children', 'relationship', 'commodity')
ACTIVITY = {'care': '4.A.4.a.5', 'relationships': '4.A.4.a.4', 'advice': '4.A.4.b.6'}
CONTEXT = {'freedom': 'wc_freedom_to_make_decisions', 'priorities': 'wc_determine_tasks_priorities_and_goals', 'repeat': 'wc_importance_of_repeating_same_tasks'}
GROUP_LICENCE_FLOOR = 50.0
ROBOT_TIER_MAX = 3.0
SUBSTITUTION = re.compile(r'capital/labor substitution', re.I)
FORBIDDEN = re.compile(r'[0-9!—–…]')


def editorial(universe):
    rows = []
    with open(EDITORIAL, encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            rows.append({k: C.norm_text(v) for k, v in r.items()})
    by_soc = {}
    staged = []
    for r in rows:
        pattern = r['soc']
        grade = int(r['grade'])
        if grade < 0 or grade > 3:
            raise RuntimeError('human_premium.csv: grade %s for %s' % (r['grade'], pattern))
        if r['ground'] not in GROUNDS:
            raise RuntimeError('human_premium.csv: ground %s for %s' % (r['ground'], pattern))
        if (grade == 0) != (r['ground'] == 'commodity'):
            raise RuntimeError('human_premium.csv: grade 0 and the commodity ground go together (%s)' % pattern)
        view = r['view']
        if not view.endswith('.') or FORBIDDEN.search(view) or len(view) > 170:
            raise RuntimeError('human_premium.csv: view for %s must be one sentence with no figures' % pattern)
        if pattern.endswith('*'):
            hits = sorted(s for s in universe if s.startswith(pattern[:-1]))
        else:
            hits = [pattern] if pattern in universe else []
        if not hits:
            raise RuntimeError('human_premium.csv: %s matches no occupation' % pattern)
        for s in hits:
            held = by_soc.get(s)
            if held and held['exact'] == (not pattern.endswith('*')):
                raise RuntimeError('human_premium.csv: %s is covered twice' % s)
            if held and held['exact']:
                continue
            by_soc[s] = {'grade': grade, 'ground': r['ground'], 'view': view, 'exact': not pattern.endswith('*')}
        staged.append({'pattern': pattern, 'grade': grade, 'ground': r['ground'], 'view': view, 'n_occupations': len(hits)})
    return by_soc, staged


def premium(universe):
    by_soc, staged = editorial(universe)
    C.stage_csv('human_premium', [
        C.col('pattern', 'string', desc='SOC 2018 detailed code, or a code prefix ending in * that covers every detailed occupation under it', nullable=False),
        C.col('grade', 'int', unit='0-3', desc='the house view of how much of what the client buys is a named person, beyond what the survey items read: 3 the person is the product, 2 a named person holds the relationship or the liability, 1 the relationship helps, 0 contact with the public is itself the commodity being automated and no premium applies', nullable=False),
        C.col('ground', 'string', desc='money, health, liberty, children, relationship, or commodity', nullable=False),
        C.col('view', 'string', desc='the reason for the row, one sentence, shown to visitors as the stated view of the site', nullable=False),
        C.col('n_occupations', 'int', unit='occupations', desc='detailed occupations the row covers', nullable=False),
    ], staged, ['pattern'], 'Editorial: scripts/ingest/occ/human_premium.csv, the house view of this project', C.today(),
        'The editorial layer of the human premium: occupations where a client buys a person, and occupations where contact with the public is the commodity, one reason per row',
        notes='Judgment, not measurement. A row is added only where no staged measure can see the ground; care work, licensed work and advisory work are read from O*NET and BLS in premium_occ and need no row.')

    activity = collections.defaultdict(dict)
    wanted = {v: k for k, v in ACTIVITY.items()}
    for r in C.read_stage('onet_elements'):
        k = wanted.get(r['element_id'])
        if k:
            activity[r['soc']][k] = C.fnum(r['importance'])
    context = {}
    for r in C.read_stage('occ_work_context'):
        context[r['soc']] = {k: C.fnum(r.get(col)) for k, col in CONTEXT.items()}
    own = {}
    for r in C.read_stage('ors_key'):
        v = C.fnum(r['license_required'])
        if v is not None:
            own[r['soc']] = v
    group = {}
    for r in C.read_stage('cps_licensing'):
        v = C.fnum(r['pct_license'])
        if r['soc_major'] and v is not None:
            group[r['soc_major']] = v
    rows = []
    for s in sorted(universe):
        a = activity.get(s, {})
        c = context.get(s, {})
        share = own.get(s)
        basis = 'own' if share is not None else ''
        if share is None:
            g = group.get(s[:2] + '-0000')
            if g is not None and g >= GROUP_LICENCE_FLOOR:
                share = g
                basis = 'group'
        e = by_soc.get(s)
        rows.append({
            'soc': s, 'care': a.get('care'), 'relationships': a.get('relationships'), 'advice': a.get('advice'),
            'freedom': c.get('freedom'), 'priorities': c.get('priorities'), 'repeat': c.get('repeat'),
            'licence_share': share, 'licence_basis': basis,
            'grade': e['grade'] if e else None, 'ground': e['ground'] if e else '', 'view': e['view'] if e else '',
        })
    C.stage_csv('premium_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('care', 'float', unit='1-5', desc='O*NET importance of Assisting and Caring for Others (4.A.4.a.5)'),
        C.col('relationships', 'float', unit='1-5', desc='O*NET importance of Establishing and Maintaining Interpersonal Relationships (4.A.4.a.4)'),
        C.col('advice', 'float', unit='1-5', desc='O*NET importance of Providing Consultation and Advice to Others (4.A.4.b.6)'),
        C.col('freedom', 'float', unit='1-5', desc='O*NET work context, Freedom to Make Decisions (4.C.3.a.4)'),
        C.col('priorities', 'float', unit='1-5', desc='O*NET work context, Determine Tasks, Priorities and Goals (4.C.3.b.8)'),
        C.col('repeat', 'float', unit='1-5', desc='O*NET work context, Importance of Repeating Same Tasks (4.C.3.b.7)'),
        C.col('licence_share', 'float', unit='percent 0-100', desc='workers required to hold a licence or certification: the occupation\'s own ORS estimate, else the CPS share of its major group holding a government licence when that share is at least half'),
        C.col('licence_basis', 'string', desc='own, group, or empty when neither applies'),
        C.col('grade', 'int', unit='0-3', desc='editorial grade from human_premium, empty when no row covers the occupation'),
        C.col('ground', 'string'), C.col('view', 'string'),
    ], rows, ['soc'], 'Derived by this project from onet_elements, occ_work_context, ors_key, cps_licensing and the editorial table human_premium', C.today(),
        'What the human premium reads for each occupation: care, relationships, advice, discretion, the licence share, and the editorial grade where one applies', soc_col='soc',
        notes='The survey items and the licence share are measured. The grade, ground and view are the house view. The weights that turn these into a premium are in src/engine/model.ts and docs/ALGORITHM.md.')
    C.register_source('house_view', name='House view: the human premium table', url='scripts/ingest/occ/human_premium.csv (in this repository)',
        gives='The occupations where a client is buying a named person, graded 1 to 3 with the ground and one reason each, and the occupations where contact with the public is the commodity being automated',
        license='This project', vintage='reviewed %s' % C.today(), cadence='when the evidence named in docs/ALGORITHM.md section 3.9 changes', status='editorial judgment, not a measurement',
        files=[], tables=['human_premium', 'premium_occ', 'machine_occ'],
        note='premium_occ joins the table to what O*NET and BLS can read (care, relationships, advice, discretion, licence share). machine_occ is derived from the Anthropic robot ratings and the BLS projection factors and matrix, both listed above; it carries no judgment.')
    C.log('premium: %d occupations, %d with an editorial row (%d commodity), %d with a licence share' % (len(rows), len(by_soc), sum(1 for e in by_soc.values() if e['grade'] == 0), sum(1 for r in rows if r['licence_share'] is not None)))


def machines(universe):
    nem = {}
    for r in C.read_stage('soc_nem'):
        nem[r['soc']] = r['nem_code']
    robot = {}
    for r in C.read_stage('aei_robot_occ'):
        v = C.fnum(r['robot_exposure_index'])
        if v is not None:
            robot[r['soc']] = v
    by_code = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in C.read_stage('aei_robot_task'):
        by_code[r['soc']][r['onet_soc']].append(r)
    ready = {}
    for s, codes in by_code.items():
        base = [k for k in codes if k.endswith('.00')]
        vals = []
        for k in (base or sorted(codes)):
            total = sum(C.fnum(r['time_share']) or 0.0 for r in codes[k])
            if not total > 0:
                continue
            v = 0.0
            for r in codes[k]:
                tier = C.fnum(r['tier_score'])
                if r['physical'] != '1' or not tier:
                    continue
                deployed = C.fnum(r['n_deployed']) or 0.0
                cited = deployed + (C.fnum(r['n_commercial']) or 0.0) + (C.fnum(r['n_demo']) or 0.0)
                if cited > 0:
                    v += (C.fnum(r['time_share']) or 0.0) / total * tier / ROBOT_TIER_MAX * deployed / cited
            vals.append(v)
        if vals:
            ready[s] = sum(vals) / len(vals)
    emp = collections.defaultdict(dict)
    for r in C.read_stage('ep_matrix'):
        v = C.fnum(r['emp_2025'])
        if v is not None:
            emp[r['nem_code']][r['industry_code']] = v
    titles = {r['industry_code']: r['title'] for r in C.read_stage('ep_industries')}
    cited = collections.defaultdict(dict)
    for r in C.read_stage('ep_factors'):
        if r['direction'] != 'decrease' or not SUBSTITUTION.search(r['kind']) or r['mentions_ai'] == '1':
            continue
        text = C.norm_text(r['factor'])
        cut = text.find(' - ')
        cited[r['nem_code']][r['industry_code']] = text[cut + 3:] if 0 < cut < 80 else text
    rows = []
    for s in sorted(universe):
        code = nem.get(s, '')
        index = robot.get(s)
        hits = cited.get(code, {})
        total = emp.get(code, {}).get('TE1000')
        share = None
        factor = ''
        where = ''
        everywhere = 'TE1000' in hits
        counted = 0
        if hits:
            if everywhere:
                share = 1.0
                factor = hits['TE1000']
                where = titles.get('TE1000', '')
                counted = len(hits)
            elif total:
                kept = []
                for c in sorted(hits):
                    parent = any(o != c and len(o.rstrip('0')) < len(c.rstrip('0')) and c.startswith(o.rstrip('0')) for o in hits)
                    if not parent and emp[code].get(c):
                        kept.append(c)
                jobs = sum(emp[code][c] for c in kept)
                share = min(1.0, jobs / total)
                counted = len(kept)
                if kept:
                    top = max(kept, key=lambda c: emp[code][c])
                    factor = hits[top]
                    where = titles.get(top, '')
        rows.append({
            'soc': s, 'robot_index': index, 'machine_share': index / ROBOT_TIER_MAX if index is not None else None, 'machine_ready': ready.get(s),
            'deploy_share': share if share is not None else (0.0 if code in emp else None), 'deploy_industries': counted, 'deploy_everywhere': 1 if everywhere else 0,
            'factor': factor, 'factor_industry': where,
        })
    C.stage_csv('machine_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('robot_index', 'float', unit='0-3', desc='Anthropic robot exposure index: time-weighted mean robot tier of the occupation\'s tasks, non-physical tasks counting 0'),
        C.col('machine_share', 'float', unit='share 0-1', desc='derived: robot_index over its maximum of 3, read as the share of the working week a machine is rated to do'),
        C.col('machine_ready', 'float', unit='share 0-1', desc='derived: the same sum over tasks with each task weighted by the share of its cited robot systems that are deployed rather than only sold or demonstrated; the .00 O*NET-SOC code when the occupation has one, else the mean of its detail codes'),
        C.col('deploy_share', 'float', unit='share 0-1', desc='share of the occupation\'s 2025 employment in industries where the BLS projection gives capital/labor substitution, with no mention of artificial intelligence, as a reason for the occupation\'s share to fall; 1 when BLS gives it for all industries'),
        C.col('deploy_industries', 'int', unit='industries', desc='industries counted in deploy_share', nullable=False),
        C.col('deploy_everywhere', 'bool', desc='1 when BLS states the factor for all industries', nullable=False),
        C.col('factor', 'string', desc='the BLS analysts\' sentence for the cited industry with the most jobs, without its category prefix'),
        C.col('factor_industry', 'string', desc='the industry that sentence was written for'),
    ], rows, ['soc'], 'Derived by this project from aei_robot_occ and aei_robot_task (Anthropic, What work can robots do?, 2026-09-30), ep_factors and ep_matrix (BLS Employment Projections 2025-35)', '2026-09-30',
        'Work a machine that is not a language model is rated to do, and where the federal projection says such machines are replacing the occupation', soc_col='soc',
        notes='machine_share is a model\'s rating of each task against cited robot systems. deploy_share is the deployment evidence: BLS analysts name capital/labor substitution industry by industry, and the National Employment Matrix gives the jobs in each. Factors that mention artificial intelligence are left out, since the language-model terms already score that work. An industry cited together with its parent is counted once.')
    live = [r for r in rows if r['machine_ready'] and r['deploy_share']]
    C.log('machines: %d occupations with a robot index, %d with a cited substitution, %d with both' % (sum(1 for r in rows if r['robot_index'] is not None), sum(1 for r in rows if r['deploy_share']), len(live)))


def main():
    universe = C.soc_universe()
    if not universe:
        raise RuntimeError('soc.csv is not staged: run s01_soc first')
    premium(universe)
    machines(universe)


if __name__ == '__main__':
    main()
