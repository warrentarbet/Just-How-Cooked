import collections
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

csv.field_size_limit(1 << 30)

BASE = 'https://huggingface.co/datasets/Anthropic/EconomicIndex/resolve/main/'
SRC = 'Anthropic Economic Index (Hugging Face dataset Anthropic/EconomicIndex)'
BIG = 20 * 1024 * 1024

SMALL = [
    'README.md',
    'labor_market_impacts/job_exposure.csv', 'labor_market_impacts/task_penetration.csv',
    'release_2025_02_10/README.md', 'release_2025_02_10/onet_task_mappings.csv', 'release_2025_02_10/automation_vs_augmentation.csv',
    'release_2025_03_27/README.md', 'release_2025_03_27/automation_vs_augmentation_by_task.csv', 'release_2025_03_27/task_pct_v1.csv',
    'release_2025_03_27/task_pct_v2.csv', 'release_2025_03_27/task_thinking_fractions.csv',
    'release_2025_09_15/README.md', 'release_2025_09_15/data_documentation.md', 'release_2025_09_15/data/intermediate/onet_task_statements.csv',
    'release_2026_01_15/data_documentation.md', 'release_2026_03_24/data_documentation.md', 'release_2026_06_26/data_documentation.md',
    'robot_exposure/README.md', 'robot_exposure/robot_exposure_occupations.csv',
]
RAW = [
    ('2025-08', 'release_2025_09_15', 'claude_ai', 'release_2025_09_15/data/intermediate/aei_raw_claude_ai_2025-08-04_to_2025-08-11.csv', 'A'),
    ('2025-08', 'release_2025_09_15', '1p_api', 'release_2025_09_15/data/intermediate/aei_raw_1p_api_2025-08-04_to_2025-08-11.csv', 'A'),
    ('2025-11', 'release_2026_01_15', 'claude_ai', 'release_2026_01_15/data/intermediate/aei_raw_claude_ai_2025-11-13_to_2025-11-20.csv', 'A'),
    ('2025-11', 'release_2026_01_15', '1p_api', 'release_2026_01_15/data/intermediate/aei_raw_1p_api_2025-11-13_to_2025-11-20.csv', 'A'),
    ('2026-02', 'release_2026_03_24', 'claude_ai', 'release_2026_03_24/data/aei_raw_claude_ai_2026-02-05_to_2026-02-12.csv', 'A'),
    ('2026-02', 'release_2026_03_24', '1p_api', 'release_2026_03_24/data/aei_raw_1p_api_2026-02-05_to_2026-02-12.csv', 'A'),
    ('', 'release_2026_06_26', 'claude_ai', 'release_2026_06_26/data/aei_claude_ai_2026-06-26.csv', 'B'),
    ('', 'release_2026_06_26', '1p_api', 'release_2026_06_26/data/aei_1p_api_2026-06-26.csv', 'B'),
]
ROBOT_TASKS = 'robot_exposure/robot_exposure_tasks.csv'
PERIOD_NOTE = {
    '2025-01': 'release 2025-02-10: Claude.ai Free and Pro conversations, December 2024 to January 2025',
    '2025-03': 'release 2025-03-27: Claude.ai conversations after the Claude 3.7 Sonnet launch, February to March 2025',
    '2025-08': 'release 2025-09-15: sample of 2025-08-04 to 2025-08-11',
    '2025-11': 'release 2026-01-15: sample of 2025-11-13 to 2025-11-20',
    '2026-02': 'release 2026-03-24: sample of 2026-02-05 to 2026-02-12',
    '2026-04': 'release 2026-06-26: calendar month April 2026',
    '2026-05': 'release 2026-06-26: calendar month May 2026',
}
STATES = set('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split())
NUMERIC = ['human_only_time', 'human_with_ai_time', 'ai_autonomy', 'human_education_years', 'ai_education_years']
PATTERNS = ['directive', 'feedback_loop', 'task_iteration', 'learning', 'validation']


def lname(f):
    return f.replace('/', '__')


def tnorm(s):
    return re.sub(r'\s+', ' ', str(s).strip().lower())


def get(f, timeout=1800):
    return C.fetch('aei', BASE + f, name=lname(f), timeout=timeout)


def extract_path(f):
    return C.src_path('aei', 'extract__' + lname(f) + '.json')


def extract_A(path):
    tasks = collections.defaultdict(dict)
    states = collections.defaultdict(dict)
    with open(path, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            geo = r['geo_id']
            facet = r['facet']
            var = r['variable']
            cl = r['cluster_name']
            v = C.fnum(r['value'])
            if v is None:
                continue
            if geo == 'GLOBAL' and facet.startswith('onet_task'):
                if facet == 'onet_task':
                    t = tasks[tnorm(cl)]
                    if var == 'onet_task_pct':
                        t['pct'] = v
                    elif var == 'onet_task_count':
                        t['count'] = v
                    continue
                sub = facet.split('::', 1)[1]
                if sub in NUMERIC:
                    name = cl.rsplit('::', 1)[0] if '::' in cl else cl
                    t = tasks[tnorm(name)]
                    if var.endswith('_mean'):
                        t[sub + '_mean'] = v
                    elif var.endswith('_median'):
                        t[sub + '_median'] = v
                    continue
                if sub in ('cost', 'prompt_tokens', 'completion_tokens'):
                    name = cl.rsplit('::', 1)[0] if '::' in cl else cl
                    if var.endswith('_index'):
                        tasks[tnorm(name)][sub + '_index'] = v
                    continue
                if not var.endswith('_pct') or '::' not in cl:
                    continue
                name, cat = cl.rsplit('::', 1)
                t = tasks[tnorm(name)]
                cat = cat.strip().lower().replace(' ', '_')
                if sub == 'collaboration':
                    t['collab_' + cat] = v
                elif sub == 'human_only_ability' and cat == 'yes':
                    t['human_only_ability_pct'] = v
                elif sub == 'task_success' and cat == 'yes':
                    t['task_success_pct'] = v
                elif sub == 'use_case' and cat == 'work':
                    t['use_case_work_pct'] = v
                elif sub == 'multitasking' and cat == 'yes':
                    t['multitasking_pct'] = v
            elif geo == 'US' and facet == 'onet_task' and var == 'onet_task_pct':
                tasks[tnorm(cl)]['pct_us'] = v
            elif geo.startswith('US-') and geo[3:] in STATES:
                s = states[geo[3:]]
                if facet == 'country-state':
                    s[var] = v
                elif facet == 'collaboration' and var == 'collaboration_pct':
                    s['collab_' + cl.strip().lower().replace(' ', '_')] = v
                elif facet in NUMERIC and var == facet + '_mean':
                    s[var] = v
                elif facet == 'use_case' and var == 'use_case_pct' and cl == 'work':
                    s['use_case_work_pct'] = v
                elif facet == 'task_success' and var == 'task_success_pct' and cl == 'yes':
                    s['task_success_pct'] = v
    tasks.pop('none', None)
    tasks.pop('not_classified', None)
    return {'tasks': tasks, 'states': states}


B_TASK = {'pct': 'pct', 'collaboration_bucket_automation_pct': 'automation_pct', 'collaboration_bucket_augmentation_pct': 'augmentation_pct',
          'collaboration_directive_pct': 'collab_directive', 'collaboration_feedback_loop_pct': 'collab_feedback_loop', 'collaboration_task_iteration_pct': 'collab_task_iteration',
          'collaboration_learning_pct': 'collab_learning', 'collaboration_validation_pct': 'collab_validation',
          'human_only_time_mean': 'human_only_time_mean', 'human_with_ai_time_mean': 'human_with_ai_time_mean', 'ai_autonomy_mean': 'ai_autonomy_mean',
          'human_education_years_mean': 'human_education_years_mean', 'ai_education_years_mean': 'ai_education_years_mean',
          'human_only_ability_pct': 'human_only_ability_pct', 'use_case_work_pct': 'use_case_work_pct', 'multitasking_pct': 'multitasking_pct',
          'usage_pct': 'usage_pct', 'usage_per_capita_index': 'usage_per_capita_index'}


def extract_B(path):
    out = {}
    with open(path, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            period = r['date_start'][:7]
            d = out.setdefault(period, {'tasks': collections.defaultdict(dict), 'occ': collections.defaultdict(dict), 'major': collections.defaultdict(dict),
                                        'states': collections.defaultdict(dict), 'state_major': collections.defaultdict(dict), 'us_occ': collections.defaultdict(dict),
                                        'gwa': collections.defaultdict(dict), 'overall': {}})
            m = r['metric_id']
            cat = r['category_name']
            lv = r['hierarchy_level']
            gl = r['geo_level']
            v = C.fnum(r['value'])
            if v is None:
                continue
            key = B_TASK.get(m)
            if not key:
                continue
            if gl == 'global':
                if cat == 'onet' and lv == '0':
                    t = d['tasks'][r['node_external_id']]
                    t[key] = v
                    t['text'] = r['node_name']
                elif cat == 'onet' and lv == '3':
                    g = d['gwa'][r['node_external_id']]
                    g[key] = v
                    g['name'] = r['node_name']
                elif cat == 'soc_occupation' and lv == '0':
                    o = d['occ'][r['node_external_id']]
                    o[key] = v
                elif cat == 'soc_occupation' and lv == '1':
                    d['major'][r['node_external_id']][key] = v
                elif cat == 'overall':
                    d['overall'][key] = v
            elif gl == 'country' and r['geo_id'] == 'USA':
                if cat == 'soc_occupation' and lv == '0' and m == 'pct':
                    d['us_occ'][r['node_external_id']]['pct'] = v
                elif cat == 'overall':
                    d['overall']['us_' + key] = v
                elif cat == 'onet' and lv == '0' and m == 'pct':
                    d['tasks'][r['node_external_id']]['pct_us'] = v
                    d['tasks'][r['node_external_id']].setdefault('text', r['node_name'])
            elif gl == 'subregion' and r['geo_id'].startswith('US-') and r['geo_id'][3:] in STATES:
                st = r['geo_id'][3:]
                if cat == 'overall':
                    d['states'][st][key] = v
                elif cat == 'soc_occupation' and lv == '1' and m == 'pct':
                    d['state_major'][st + '|' + r['node_external_id']]['pct'] = v
    return out


def load_extract(f, schema):
    ep = extract_path(f)
    if os.path.exists(ep):
        with open(ep, encoding='utf-8') as fh:
            return json.load(fh)
    p = get(f)
    C.log('extracting', f)
    data = extract_A(p) if schema == 'A' else extract_B(p)
    C.save_json(ep, data, indent=None)
    if os.path.getsize(p) > BIG:
        os.remove(p)
        C.log('removed raw', lname(f))
    with open(ep, encoding='utf-8') as fh:
        return json.load(fh)


def robot_tasks():
    ep = extract_path(ROBOT_TASKS)
    if os.path.exists(ep):
        with open(ep, encoding='utf-8') as fh:
            return json.load(fh)
    p = get(ROBOT_TASKS)
    C.log('extracting', ROBOT_TASKS)
    out = []
    with open(p, encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            nd = nc = nm = 0
            if r.get('sources'):
                try:
                    for s in json.loads(r['sources']):
                        mat = (s.get('maturity') or '').lower()
                        nd += mat == 'deployed'
                        nc += mat == 'commercial'
                        nm += mat == 'demo'
                except ValueError:
                    pass
            out.append({'onet_soc': r['onetsoc_code'], 'task_id': int(float(r['task_id'])), 'time_share': C.fnum(r['time_share']),
                        'physical': 1 if r['physical'].strip().lower() == 'yes' else 0, 'tier': r['exposure_tier'].strip(),
                        'n_deployed': nd, 'n_commercial': nc, 'n_demo': nm})
    C.save_json(ep, out, indent=None)
    os.remove(p)
    with open(ep, encoding='utf-8') as fh:
        return json.load(fh)


def main():
    for f in SMALL:
        get(f, timeout=300)

    onet_tasks = C.read_stage('onet_tasks')
    by_text = collections.defaultdict(set)
    tid_soc = {}
    for r in onet_tasks:
        tid = int(r['task_id'])
        by_text[tnorm(r['task'])].add(tid)
        tid_soc[tid] = (r['onet_soc'], r['soc'])
    old_text = collections.defaultdict(set)
    old_soc = {}
    with open(C.src_path('aei', lname('release_2025_09_15/data/intermediate/onet_task_statements.csv')), encoding='utf-8-sig', newline='') as fh:
        rd = csv.DictReader(fh)
        cols = {c.lower().replace('*', '').replace('-', '_').replace(' ', '_'): c for c in rd.fieldnames}
        tcol = cols.get('task')
        idcol = cols.get('task_id')
        scol = cols.get('onet_soc_code') or cols.get('o_net_soc_code')
        for r in rd:
            if not r.get(idcol):
                continue
            tid = int(float(r[idcol]))
            old_text[tnorm(r[tcol])].add(tid)
            old_soc[tid] = (r[scol], C.soc6(r[scol]))
    uni = C.soc_universe()
    x1018 = collections.defaultdict(set)
    for r in C.read_stage('soc2010_soc2018'):
        x1018[r['soc2010']].add(r['soc2018'])
    for tid, v in old_soc.items():
        soc = v[1]
        if soc not in uni:
            cand = x1018.get(soc, set())
            soc = list(cand)[0] if len(cand) == 1 else ''
        tid_soc.setdefault(tid, (v[0], soc))
    C.log('task texts: O*NET 31.0', len(by_text), 'release statements', len(old_text))

    def ids_for(text):
        k = tnorm(text)
        ids = by_text.get(k) or old_text.get(k)
        if not ids and k.endswith('.'):
            ids = by_text.get(k[:-1]) or old_text.get(k[:-1])
        return sorted(ids) if ids else []

    records = []
    unmatched = collections.Counter()
    state_rows = []
    occ_direct = []
    major_rows = []
    state_major = []
    us_occ = []
    overall = []

    def add_text_tasks(period, release, source, tasks):
        for text, t in tasks.items():
            ids = ids_for(text)
            if not ids:
                unmatched[(period, source)] += 1
                continue
            for tid in ids:
                rec = dict(t)
                rec.update({'period': period, 'release': release, 'source': source, 'task_id': tid, 'n_ids': len(ids)})
                records.append(rec)

    v1 = {}
    with open(C.src_path('aei', lname('release_2025_03_27/task_pct_v1.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            v1[tnorm(r['task_name'])] = {'pct': C.fnum(r['pct'])}
    add_text_tasks('2025-01', 'release_2025_02_10', 'claude_ai', v1)
    v2 = {}
    with open(C.src_path('aei', lname('release_2025_03_27/task_pct_v2.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            v2[tnorm(r['task_name'])] = {'pct': C.fnum(r['pct'])}
    with open(C.src_path('aei', lname('release_2025_03_27/automation_vs_augmentation_by_task.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            t = v2.setdefault(tnorm(r['task_name']), {})
            filt = C.fnum(r['filtered']) or 0.0
            if filt >= 0.999:
                continue
            for p in PATTERNS:
                x = C.fnum(r[p])
                if x is not None:
                    t['collab_' + p] = 100.0 * x
    add_text_tasks('2025-03', 'release_2025_03_27', 'claude_ai', v2)

    for period, release, source, f, schema in RAW:
        data = load_extract(f, schema)
        if schema == 'A':
            add_text_tasks(period, release, source, data['tasks'])
            for st, s in data['states'].items():
                row = {'state': st, 'period': period, 'source': source, 'usage_pct': s.get('usage_pct'), 'usage_count': s.get('usage_count'),
                       'ai_autonomy_mean': s.get('ai_autonomy_mean'), 'use_case_work_pct': s.get('use_case_work_pct'), 'task_success_pct': s.get('task_success_pct'),
                       'human_only_time_mean': s.get('human_only_time_mean')}
                a = [s.get('collab_' + p) for p in ('directive', 'feedback_loop')]
                g = [s.get('collab_' + p) for p in ('task_iteration', 'learning', 'validation')]
                if any(x is not None for x in a):
                    row['automation_pct'] = sum(x or 0.0 for x in a)
                if any(x is not None for x in g):
                    row['augmentation_pct'] = sum(x or 0.0 for x in g)
                state_rows.append(row)
        else:
            for period2, d in data.items():
                for tid, t in d['tasks'].items():
                    if not str(tid).strip().isdigit():
                        continue
                    rec = {k: v for k, v in t.items() if k != 'text'}
                    rec.update({'period': period2, 'release': release, 'source': source, 'task_id': int(tid), 'n_ids': 1})
                    records.append(rec)
                    tid_i = int(tid)
                    if tid_i not in tid_soc:
                        unmatched[(period2, source, 'id')] += 1
                for code, o in d['occ'].items():
                    row = dict(o)
                    row.update({'period': period2, 'source': source, 'onet_soc': code, 'soc': C.soc6(code)})
                    occ_direct.append(row)
                for code, o in d['major'].items():
                    row = dict(o)
                    row.update({'period': period2, 'source': source, 'soc_major': str(code).zfill(2) + '-0000'})
                    major_rows.append(row)
                for st, s in d['states'].items():
                    row = dict(s)
                    row.update({'state': st, 'period': period2, 'source': source})
                    state_rows.append(row)
                for k, s in d['state_major'].items():
                    st, mj = k.split('|')
                    state_major.append({'state': st, 'soc_major': str(mj).zfill(2) + '-0000', 'period': period2, 'source': source, 'pct': s.get('pct')})
                for code, o in d['us_occ'].items():
                    us_occ.append({'period': period2, 'source': source, 'onet_soc': code, 'soc': C.soc6(code), 'pct_us': o.get('pct')})
                row = dict(d['overall'])
                row.update({'period': period2, 'source': source})
                overall.append(row)
    C.log('task records', len(records), 'unmatched task texts', dict(unmatched))

    for r in records:
        if r.get('automation_pct') is None:
            a = [r.get('collab_directive'), r.get('collab_feedback_loop')]
            if any(x is not None for x in a):
                r['automation_pct'] = sum(x or 0.0 for x in a)
        if r.get('augmentation_pct') is None:
            g = [r.get('collab_task_iteration'), r.get('collab_learning'), r.get('collab_validation')]
            if any(x is not None for x in g):
                r['augmentation_pct'] = sum(x or 0.0 for x in g)
        if r.get('pct') is not None:
            r['pct_split'] = r['pct'] / r['n_ids']
        if r.get('pct_us') is not None:
            r['pct_us_split'] = r['pct_us'] / r['n_ids']
        sc = tid_soc.get(r['task_id'])
        r['onet_soc'] = sc[0] if sc else ''
        r['soc'] = sc[1] if sc else ''
    seen = {}
    for r in records:
        seen[(r['period'], r['source'], r['task_id'])] = r
    records = list(seen.values())

    tcols = [
        C.col('period', 'string', unit='YYYY-MM', desc='month the usage sample is from (see notes for each period)', nullable=False),
        C.col('source', 'string', desc='claude_ai (consumer chat) or 1p_api (first-party API, excluding Claude Code)', nullable=False),
        C.col('task_id', 'int', desc='O*NET task id; join onet_tasks', nullable=False),
        C.col('onet_soc', 'string'), C.col('soc', 'string'),
        C.col('n_ids', 'int', desc='how many O*NET tasks share this task statement text (before the June 2026 release usage is keyed by text)', nullable=False),
        C.col('pct', 'float', unit='percent 0-100', desc='share of all sampled conversations (or API records) mapped to this task statement'),
        C.col('pct_split', 'float', unit='percent 0-100', desc='pct divided by n_ids, so shares add up across occupations'),
        C.col('pct_us', 'float', unit='percent 0-100', desc='the same share within United States usage, where published'),
        C.col('count', 'float', unit='conversations', desc='sampled conversations, where published'),
        C.col('automation_pct', 'float', unit='percent 0-100', desc='conversations on the task where the user delegates: directive plus feedback loop'),
        C.col('augmentation_pct', 'float', unit='percent 0-100', desc='conversations where the user collaborates: task iteration, learning, validation'),
        C.col('collab_directive', 'float', unit='percent 0-100'), C.col('collab_feedback_loop', 'float', unit='percent 0-100'),
        C.col('collab_task_iteration', 'float', unit='percent 0-100'), C.col('collab_learning', 'float', unit='percent 0-100'), C.col('collab_validation', 'float', unit='percent 0-100'),
        C.col('human_only_time_mean', 'float', unit='hours', desc='mean time Claude estimates a human would need for the task without AI'),
        C.col('human_only_time_median', 'float', unit='hours'),
        C.col('human_with_ai_time_mean', 'float', unit='minutes', desc='mean time Claude estimates the human needs with AI'),
        C.col('human_with_ai_time_median', 'float', unit='minutes'),
        C.col('ai_autonomy_mean', 'float', unit='1-5', desc='mean degree of AI autonomy in completing the task'),
        C.col('human_only_ability_pct', 'float', unit='percent 0-100', desc='conversations where a human could have done the task without AI'),
        C.col('task_success_pct', 'float', unit='percent 0-100', desc='conversations where Claude judged the task completed successfully'),
        C.col('human_education_years_mean', 'float', unit='years'), C.col('ai_education_years_mean', 'float', unit='years'),
        C.col('use_case_work_pct', 'float', unit='percent 0-100', desc='conversations classed as work rather than personal or coursework'),
        C.col('multitasking_pct', 'float', unit='percent 0-100'),
        C.col('cost_index', 'float', unit='index, 1 = average task', desc='API only: mean cost of a record on this task relative to the average'),
        C.col('prompt_tokens_index', 'float', unit='index, 1 = average task', desc='API only: mean prompt tokens relative to the average'),
        C.col('completion_tokens_index', 'float', unit='index, 1 = average task', desc='API only: mean completion tokens relative to the average'),
    ]
    C.stage_csv('aei_task', tcols, records, ['period', 'source', 'task_id'], SRC + ', releases 2025-02-10 to 2026-06-26', '2026-05',
        'Observed Claude usage by O*NET task, seven periods from January 2025 to May 2026: share of usage, automation versus augmentation, estimated human time with and without AI, autonomy, success', soc_col='soc',
        notes='Periods: ' + '; '.join(k + ' = ' + v for k, v in PERIOD_NOTE.items()) + '. The June 2026 release changed method (calendar months, task ids instead of text, values rounded to two decimals, new classifier): do not difference 2026-02 against 2026-04. A task with no row was below the privacy threshold or unused, not necessarily zero. Time, autonomy and success are Claude\'s own classifications of sampled conversations. Usage is global unless the column says US.',
        fmt_nd=6)

    emp = {}
    for r in C.read_stage('oews_national'):
        if r['tot_emp']:
            emp[r['occ_code']] = float(r['tot_emp'])
    oews = {r['soc']: r['oews_code'] for r in C.read_stage('soc_oews')}
    members = collections.Counter(v for v in oews.values() if v)
    total_emp = emp.get('00-0000') or 1.0

    agg = collections.defaultdict(lambda: collections.defaultdict(float))
    for r in records:
        if not r['soc'] or r.get('pct_split') is None:
            continue
        a = agg[(r['period'], r['source'], r['soc'])]
        w = r['pct_split']
        a['pct_tasks'] += w
        a['n_tasks'] += 1
        for k in ('automation_pct', 'augmentation_pct', 'human_only_time_mean', 'human_with_ai_time_mean', 'ai_autonomy_mean', 'task_success_pct', 'use_case_work_pct', 'human_only_ability_pct'):
            if r.get(k) is not None:
                a['s_' + k] += w * r[k]
                a['w_' + k] += w
    direct = collections.defaultdict(lambda: collections.defaultdict(float))
    for o in occ_direct:
        d = direct[(o['period'], o['source'], o['soc'])]
        w = o.get('pct') or 0.0
        d['pct'] += w
        for k in ('automation_pct', 'augmentation_pct', 'human_only_time_mean', 'human_with_ai_time_mean', 'ai_autonomy_mean', 'use_case_work_pct', 'human_only_ability_pct', 'human_education_years_mean', 'ai_education_years_mean'):
            if o.get(k) is not None and w > 0:
                d['s_' + k] += w * o[k]
                d['w_' + k] += w
    usd = collections.defaultdict(float)
    for o in us_occ:
        if o.get('pct_us') is not None:
            usd[(o['period'], o['source'], o['soc'])] += o['pct_us']
    orows = []
    for key in sorted(set(agg) | set(direct)):
        period, source, soc = key
        a = agg.get(key, {})
        d = direct.get(key, {})
        row = {'period': period, 'source': source, 'soc': soc, 'pct_tasks': a.get('pct_tasks'), 'n_tasks': int(a['n_tasks']) if a.get('n_tasks') else None,
               'pct_direct': d.get('pct') if d else None, 'pct_us_direct': usd.get(key)}
        for k in ('automation_pct', 'augmentation_pct', 'human_only_time_mean', 'human_with_ai_time_mean', 'ai_autonomy_mean', 'use_case_work_pct', 'human_only_ability_pct'):
            if d and d.get('w_' + k):
                row[k] = d['s_' + k] / d['w_' + k]
            elif a.get('w_' + k):
                row[k] = a['s_' + k] / a['w_' + k]
        if a.get('w_task_success_pct'):
            row['task_success_pct'] = a['s_task_success_pct'] / a['w_task_success_pct']
        oc = oews.get(soc)
        if oc and emp.get(oc):
            es = 100.0 * (emp[oc] / members[oc]) / total_emp
            row['emp_share'] = es
            best = row['pct_direct'] if row['pct_direct'] is not None else row['pct_tasks']
            if best is not None and es > 0:
                row['usage_per_emp_share'] = best / es
        orows.append(row)
    C.stage_csv('aei_occ', [
        C.col('period', 'string', unit='YYYY-MM', nullable=False), C.col('source', 'string', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('pct_tasks', 'float', unit='percent 0-100', desc='usage share built bottom-up: sum of pct_split over the occupation\'s tasks; comparable across all seven periods'),
        C.col('n_tasks', 'int', unit='tasks', desc='tasks of the occupation with published usage in the period'),
        C.col('pct_direct', 'float', unit='percent 0-100', desc='usage share Anthropic publishes for the occupation itself (April and May 2026 only), summed over O*NET-SOC detail codes'),
        C.col('pct_us_direct', 'float', unit='percent 0-100', desc='the same within United States usage'),
        C.col('automation_pct', 'float', unit='percent 0-100', desc='usage-weighted share of conversations that delegate'),
        C.col('augmentation_pct', 'float', unit='percent 0-100'),
        C.col('human_only_time_mean', 'float', unit='hours'), C.col('human_with_ai_time_mean', 'float', unit='minutes'),
        C.col('ai_autonomy_mean', 'float', unit='1-5'), C.col('use_case_work_pct', 'float', unit='percent 0-100'),
        C.col('human_only_ability_pct', 'float', unit='percent 0-100'), C.col('task_success_pct', 'float', unit='percent 0-100'),
        C.col('emp_share', 'float', unit='percent 0-100', desc='the occupation share of US employment (OEWS May 2025; aggregate rows split evenly)'),
        C.col('usage_per_emp_share', 'float', unit='ratio', desc='derived: usage share (direct when published, else bottom-up) over employment share; 1 means Claude is used for this occupation\'s work in proportion to its size'),
    ], orows, ['period', 'source', 'soc'], SRC, '2026-05',
        'Claude usage by occupation and period: share of usage, how it compares with the occupation\'s share of employment, and how much is delegated', soc_col='soc',
        notes='pct_tasks understates occupations whose tasks fall below the privacy threshold; prefer pct_direct for level and pct_tasks for trend. Usage is global; employment is US.', fmt_nd=6)

    C.stage_csv('aei_state', [
        C.col('state', 'string', nullable=False), C.col('period', 'string', unit='YYYY-MM', nullable=False), C.col('source', 'string', nullable=False),
        C.col('usage_pct', 'float', unit='percent 0-100', desc='the state share of United States Claude.ai usage'),
        C.col('usage_per_capita_index', 'float', unit='index', desc='usage share over working-age population share; 1 is proportional (April and May 2026)'),
        C.col('usage_count', 'float', unit='conversations', desc='sampled conversations (2025-08 to 2026-02)'),
        C.col('automation_pct', 'float', unit='percent 0-100'), C.col('augmentation_pct', 'float', unit='percent 0-100'),
        C.col('ai_autonomy_mean', 'float', unit='1-5'), C.col('use_case_work_pct', 'float', unit='percent 0-100'),
        C.col('human_only_time_mean', 'float', unit='hours'), C.col('task_success_pct', 'float', unit='percent 0-100'),
    ], state_rows, ['state', 'period', 'source'], SRC, '2026-05', 'Claude.ai usage by US state and period: an adoption signal for location')
    C.stage_csv('aei_state_major', [
        C.col('state', 'string', nullable=False), C.col('soc_major', 'string', desc='SOC major group NN-0000', nullable=False),
        C.col('period', 'string', nullable=False), C.col('source', 'string', nullable=False),
        C.col('pct', 'float', unit='percent 0-100', desc='share of the state\'s usage in the occupation group'),
    ], state_major, ['state', 'soc_major', 'period', 'source'], SRC + ', release 2026-06-26', '2026-05', 'What each state uses Claude for, by SOC major group')
    C.stage_csv('aei_major', [
        C.col('soc_major', 'string', nullable=False), C.col('period', 'string', nullable=False), C.col('source', 'string', nullable=False),
        C.col('pct', 'float', unit='percent 0-100'), C.col('automation_pct', 'float', unit='percent 0-100'), C.col('augmentation_pct', 'float', unit='percent 0-100'),
        C.col('human_only_time_mean', 'float', unit='hours'), C.col('human_with_ai_time_mean', 'float', unit='minutes'), C.col('ai_autonomy_mean', 'float', unit='1-5'),
        C.col('use_case_work_pct', 'float', unit='percent 0-100'), C.col('human_only_ability_pct', 'float', unit='percent 0-100'),
    ], major_rows, ['soc_major', 'period', 'source'], SRC + ', release 2026-06-26', '2026-05', 'Usage metrics by SOC major group, for occupations with no detailed row')
    C.stage_csv('aei_overall', [
        C.col('period', 'string', nullable=False), C.col('source', 'string', nullable=False),
        C.col('automation_pct', 'float', unit='percent 0-100'), C.col('augmentation_pct', 'float', unit='percent 0-100'),
        C.col('human_only_time_mean', 'float', unit='hours'), C.col('human_with_ai_time_mean', 'float', unit='minutes'), C.col('ai_autonomy_mean', 'float', unit='1-5'),
        C.col('use_case_work_pct', 'float', unit='percent 0-100'), C.col('human_only_ability_pct', 'float', unit='percent 0-100'), C.col('multitasking_pct', 'float', unit='percent 0-100'),
        C.col('human_education_years_mean', 'float', unit='years'), C.col('ai_education_years_mean', 'float', unit='years'),
    ], overall, ['period', 'source'], SRC + ', release 2026-06-26', '2026-05', 'All-usage averages for April and May 2026: the baseline each task or occupation is compared with')

    je = []
    with open(C.src_path('aei', lname('labor_market_impacts/job_exposure.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            je.append({'soc': C.soc6(r['occ_code']), 'observed_exposure': C.fnum(r['observed_exposure'])})
    C.stage_csv('aei_job_exposure', [
        C.col('soc', 'string', nullable=False),
        C.col('observed_exposure', 'float', unit='share 0-1', desc='Anthropic observed exposure: the time-weighted share of the occupation\'s tasks that Claude is actually seen doing in work settings, weighting automated use fully and augmenting use by half'),
    ], je, ['soc'], 'Anthropic, Labor market impacts of AI: a new measure and early evidence (dataset folder labor_market_impacts, 2026-03-05)', '2026-03-05',
        'Observed AI exposure by occupation: what AI is measurably doing, as opposed to what it could in theory do', soc_col='soc')

    tp = []
    miss = 0
    with open(C.src_path('aei', lname('labor_market_impacts/task_penetration.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            ids = ids_for(r['task'])
            if not ids:
                miss += 1
                continue
            for tid in ids:
                sc = tid_soc.get(tid, ('', ''))
                tp.append({'task_id': tid, 'soc': sc[1], 'penetration': C.fnum(r['penetration'])})
    C.log('task penetration unmatched', miss)
    seen = {}
    for r in tp:
        seen[r['task_id']] = r
    C.stage_csv('aei_task_penetration', [
        C.col('task_id', 'int', nullable=False), C.col('soc', 'string'),
        C.col('penetration', 'float', unit='share 0-1', desc='Anthropic task penetration: how much of the task Claude is observed performing (0 none, 1 fully, automated use counted fully and augmenting use by half)'),
    ], list(seen.values()), ['task_id'], 'Anthropic, Labor market impacts of AI (dataset folder labor_market_impacts, 2026-03-05)', '2026-03-05',
        'Observed AI penetration by O*NET task', soc_col='soc', fmt_nd=6)

    rt = robot_tasks()
    tier = {'E0': 0, 'E1': 1, 'E2': 2, 'E3': 3}
    for r in rt:
        r['soc'] = C.soc6(r['onet_soc'])
        r['tier_score'] = tier.get(r['tier']) if r['physical'] else None
    C.stage_csv('aei_robot_task', [
        C.col('task_id', 'int', nullable=False), C.col('onet_soc', 'string', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('time_share', 'float', unit='share 0-1', desc='Claude\'s estimate of the share of the occupation\'s working time spent on the task; sums to 1 within an O*NET-SOC occupation'),
        C.col('physical', 'bool', desc='1 when the task is physical', nullable=False),
        C.col('tier', 'string', desc='robot exposure tier of a physical task: E0 no cited system can do it; E1 only in a purpose-built robotic cell; E2 in a structured human facility; E3 in unstructured environments'),
        C.col('tier_score', 'int', unit='0-3', desc='0 to 3 for E0 to E3; empty for non-physical tasks'),
        C.col('n_deployed', 'int', desc='cited robot systems that are deployed', nullable=False),
        C.col('n_commercial', 'int', desc='cited systems that are commercially available', nullable=False),
        C.col('n_demo', 'int', desc='cited systems that are demonstrations', nullable=False),
    ], rt, ['task_id'], 'Anthropic, What work can robots do? (dataset folder robot_exposure, 2026-09-30; O*NET 29.3 tasks rated by Claude Opus 5 with web search)', '2026-09-30',
        'For every O*NET task: its share of the occupation\'s time, whether it is physical, and how far robots can do it', soc_col='soc', fmt_nd=6,
        notes='time_share is the only published per-task time allocation covering all 18,796 tasks; the cost test uses it. It is a model estimate, not a time-use survey.')

    ro = collections.defaultdict(list)
    with open(C.src_path('aei', lname('robot_exposure/robot_exposure_occupations.csv')), encoding='utf-8', newline='') as fh:
        for r in csv.DictReader(fh):
            ro[C.soc6(r['onetsoc_code'])].append((r['onetsoc_code'], C.fnum(r['robot_exposure_index'])))
    phys = collections.defaultdict(float)
    tot = collections.defaultdict(float)
    for r in rt:
        if r['time_share'] is None:
            continue
        tot[r['onet_soc']] += r['time_share']
        if r['physical']:
            phys[r['onet_soc']] += r['time_share']
    rrows = []
    for soc, lst in ro.items():
        base = [x for x in lst if x[0].endswith('.00')] or lst
        codes = [x[0] for x in base]
        pv = [phys[c] / tot[c] for c in codes if tot.get(c)]
        rrows.append({'soc': soc, 'robot_exposure_index': sum(x[1] for x in base) / len(base), 'physical_time_share': (sum(pv) / len(pv)) if pv else None, 'n_onet': len(base)})
    C.stage_csv('aei_robot_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('robot_exposure_index', 'float', unit='0-3', desc='time-weighted mean robot exposure tier of the occupation\'s tasks (non-physical tasks count 0)'),
        C.col('physical_time_share', 'float', unit='share 0-1', desc='derived: share of working time on physical tasks'),
        C.col('n_onet', 'int', nullable=False),
    ], rrows, ['soc'], 'Anthropic, What work can robots do? (2026-09-30)', '2026-09-30',
        'Robot exposure and the physical share of work by occupation: the half of the question language models do not answer', soc_col='soc')

    files = [lname(f) for f in SMALL] + [lname(x[3]) for x in RAW] + [lname(ROBOT_TASKS)]
    C.register_source('aei', name='Anthropic Economic Index', url='https://huggingface.co/datasets/Anthropic/EconomicIndex',
        gives='Claude usage by O*NET task and occupation for seven periods (January 2025 to May 2026): share of usage, automation versus augmentation, human time with and without AI, autonomy, success, API token and cost indexes; usage by US state; observed exposure by occupation and task penetration (labor_market_impacts); robot exposure, physical flags and time shares for every task (robot_exposure)',
        license='Data CC BY 4.0, code MIT', vintage='six report releases, 2025-02-10 to 2026-06-26; labor_market_impacts 2026-03-05; robot_exposure 2026-09-30',
        cadence='check monthly; reports have landed every two to four months', status='live', files=files,
        note='Raw files over 20 MB (about 680 MB in all) are parsed once into data/sources/aei/extract__*.json and then deleted; delete an extract to force a refetch.',
        tables=['aei_task', 'aei_occ', 'aei_state', 'aei_state_major', 'aei_major', 'aei_overall', 'aei_job_exposure', 'aei_task_penetration', 'aei_robot_task', 'aei_robot_occ'])


if __name__ == '__main__':
    main()
