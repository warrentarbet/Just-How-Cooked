import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

VERSION = '31.0'
ZIP_URL = 'https://www.onetcenter.org/dl_files/database/db_31_0_csv.zip'
ZIP = 'db_31_0_csv.zip'
PREFIX = 'db_31_0_csv/'
SRC = 'O*NET %s Database (August 2026), USDOL/ETA' % VERSION
SRC_DATE = '2026-08'

FREQ_PER_YEAR = {1: 1.0, 2: 4.0, 3: 24.0, 4: 110.0, 5: 250.0, 6: 750.0, 7: 2000.0}
RW_MONTHS = {1: 0.0, 2: 0.5, 3: 2.0, 4: 4.5, 5: 9.0, 6: 18.0, 7: 36.0, 8: 60.0, 9: 84.0, 10: 108.0, 11: 144.0}
OJ_MONTHS = {1: 0.0, 2: 0.5, 3: 2.0, 4: 4.5, 5: 9.0, 6: 18.0, 7: 36.0, 8: 84.0, 9: 144.0}


def rd(name):
    with C.zip_text(C.src_path('onet', ZIP), PREFIX + name) as f:
        for r in csv.DictReader(f):
            yield r


def slug(s):
    s = re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')
    return s


def pick(by_soc):
    out = {}
    for soc, codes in by_soc.items():
        base = soc + '.00'
        if base in codes:
            out[soc] = [base]
        else:
            out[soc] = sorted(codes)
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def main():
    C.fetch('onet', ZIP_URL)

    occ = list(rd('occupation_data.csv'))
    jz = {r['O*NET-SOC Code']: int(r['Job Zone']) for r in rd('job_zones.csv')}

    tasks = []
    for r in rd('task_statements.csv'):
        tasks.append(r)
    ratings = collections.defaultdict(dict)
    rmeta = {}
    for r in rd('task_ratings.csv'):
        tid = int(r['Task ID'])
        v = C.fnum(r['Data Value'])
        if r['Scale ID'] == 'FT':
            ratings[tid]['ft%s' % r['Category']] = v
        else:
            ratings[tid][r['Scale ID']] = v
        if r['Recommend Suppress'] == 'Y':
            ratings[tid]['supp'] = 1
        rmeta[tid] = (r['N'], r['Date'])

    n_tasks = collections.Counter(r['O*NET-SOC Code'] for r in tasks)
    rated = set()
    for r in tasks:
        if int(r['Task ID']) in ratings:
            rated.add(r['O*NET-SOC Code'])

    orow = []
    for r in occ:
        code = r['O*NET-SOC Code']
        orow.append({
            'onet_soc': code, 'soc': C.soc6(code), 'title': r['Title'], 'is_base': 1 if code.endswith('.00') else 0,
            'job_zone': jz.get(code), 'n_tasks': n_tasks.get(code, 0), 'has_ratings': 1 if code in rated else 0,
            'description': r['Description'],
        })
    C.stage_csv('onet_occupations', [
        C.col('onet_soc', 'string', desc='O*NET-SOC 2019 code, NN-NNNN.NN', nullable=False),
        C.col('soc', 'string', desc='SOC 2018 detailed occupation it rolls up to', nullable=False),
        C.col('title', 'string', nullable=False),
        C.col('is_base', 'bool', desc='1 when the code ends .00 and is the SOC occupation itself', nullable=False),
        C.col('job_zone', 'int', unit='1-5', desc='O*NET job zone: preparation needed, 1 little to 5 extensive'),
        C.col('n_tasks', 'int', unit='tasks', desc='task statements on file', nullable=False),
        C.col('has_ratings', 'bool', desc='1 when incumbents or experts rated its tasks', nullable=False),
        C.col('description', 'string'),
    ], orow, ['onet_soc'], SRC, SRC_DATE, 'Every O*NET-SOC occupation with its SOC 2018 parent, job zone and task count', soc_col='soc')

    trow = []
    for r in tasks:
        tid = int(r['Task ID'])
        ra = ratings.get(tid, {})
        fts = [ra.get('ft%d' % i) for i in range(1, 8)]
        fpy = None
        if all(x is not None for x in fts) and sum(fts) > 0:
            tot = sum(fts)
            fpy = sum(FREQ_PER_YEAR[i + 1] * fts[i] for i in range(7)) / tot
        row = {
            'task_id': tid, 'onet_soc': r['O*NET-SOC Code'], 'soc': C.soc6(r['O*NET-SOC Code']),
            'task_type': (r['Task Type'] or '').lower(),
            'importance': ra.get('IM'), 'relevance': ra.get('RT'),
            'freq_per_year': fpy,
            'n_respondents': C.fnum(r['Incumbents Responding']),
            'low_precision': 1 if ra.get('supp') else 0,
            'date': (r['Date'][3:] + '-' + r['Date'][:2]) if r['Date'] else '',
            'domain_source': r['Domain Source'],
            'task': r['Task'],
        }
        for i in range(7):
            row['freq_c%d' % (i + 1)] = fts[i]
        trow.append(row)
    cols = [
        C.col('task_id', 'int', desc='O*NET task id, stable across O*NET releases', nullable=False),
        C.col('onet_soc', 'string', nullable=False),
        C.col('soc', 'string', nullable=False),
        C.col('task_type', 'string', desc='core, supplemental, or empty when not yet rated'),
        C.col('importance', 'float', unit='1-5', desc='IM scale: importance of the task to the occupation'),
        C.col('relevance', 'float', unit='percent 0-100', desc='RT scale: share of incumbents who say the task is relevant to their job'),
        C.col('freq_per_year', 'float', unit='occurrences/year', desc='derived: expected yearly frequency from the seven FT categories using params task_freq_per_year (assumption)'),
        C.col('n_respondents', 'float', unit='respondents'),
        C.col('low_precision', 'bool', desc='1 when O*NET recommends suppressing a rating of this task', nullable=False),
        C.col('date', 'string', unit='YYYY-MM', desc='O*NET data date of the task'),
        C.col('domain_source', 'string'),
        C.col('task', 'string', nullable=False),
    ]
    names = ['yearly or less', 'more than yearly', 'more than monthly', 'more than weekly', 'daily', 'several times daily', 'hourly or more']
    for i in range(7):
        cols.insert(7 + i, C.col('freq_c%d' % (i + 1), 'float', unit='percent 0-100', desc='FT scale: share of respondents answering "%s"' % names[i]))
    C.stage_csv('onet_tasks', cols, trow, ['task_id'], SRC, SRC_DATE,
        'Task statements of every O*NET occupation with importance, relevance and frequency ratings', soc_col='soc',
        notes='freq_per_year maps the FT categories to 1, 4, 24, 110, 250, 750 and 2000 occurrences a year; the mapping is an assumption staged in params.json as task_freq_per_year.')

    dwa = {}
    for r in rd('gwas_to_iwas_to_dwas.csv'):
        dwa[r['DWA Element ID']] = {'dwa_id': r['DWA Element ID'], 'dwa': r['DWA Element Name'], 'iwa_id': r['IWA Element ID'], 'iwa': r['IWA Element Name'], 'gwa_id': r['GWA Element ID'], 'gwa': r['GWA Element Name']}
    C.stage_csv('onet_dwa', [
        C.col('dwa_id', 'string', nullable=False), C.col('dwa', 'string', desc='detailed work activity', nullable=False),
        C.col('iwa_id', 'string', nullable=False), C.col('iwa', 'string', desc='intermediate work activity', nullable=False),
        C.col('gwa_id', 'string', nullable=False), C.col('gwa', 'string', desc='generalized work activity', nullable=False),
    ], list(dwa.values()), ['dwa_id'], SRC, SRC_DATE, 'Work activity hierarchy: 41 generalized, 332 intermediate and 2,087 detailed work activities')

    td = []
    seen = set()
    for r in rd('tasks_to_dwas.csv'):
        k = (int(r['Task ID']), r['DWA Element ID'])
        if k in seen:
            continue
        seen.add(k)
        d = dwa.get(r['DWA Element ID'], {})
        td.append({'task_id': k[0], 'dwa_id': k[1], 'iwa_id': d.get('iwa_id', ''), 'gwa_id': d.get('gwa_id', ''), 'soc': C.soc6(r['O*NET-SOC Code'])})
    C.stage_csv('onet_task_dwa', [
        C.col('task_id', 'int', nullable=False), C.col('dwa_id', 'string', nullable=False),
        C.col('iwa_id', 'string'), C.col('gwa_id', 'string'), C.col('soc', 'string', nullable=False),
    ], td, ['task_id', 'dwa_id'], SRC, SRC_DATE, 'Which detailed work activities each task performs; the bridge from a task to activity-level measures', soc_col='soc')

    erows = []
    eref = {}
    for fname, domain in (('abilities.csv', 'ability'), ('essential_skills.csv', 'skill_essential'), ('transferable_skills.csv', 'skill_transferable'), ('knowledge.csv', 'knowledge'), ('work_activities.csv', 'activity')):
        vals = collections.defaultdict(dict)
        by_soc = collections.defaultdict(set)
        for r in rd(fname):
            code = r['O*NET-SOC Code']
            eid = r['Element ID']
            eref[eid] = (domain, r['Element Name'])
            v = C.fnum(r['Data Value'])
            cell = vals[(code, eid)]
            cell[r['Scale ID']] = v
            if r.get('Recommend Suppress') == 'Y':
                cell['supp'] = 1
            by_soc[C.soc6(code)].add(code)
        chosen = pick(by_soc)
        elems = sorted(e for e, (d, _) in eref.items() if d == domain)
        for soc, codes in chosen.items():
            for eid in elems:
                cells = [vals.get((c, eid)) for c in codes]
                cells = [c for c in cells if c]
                if not cells:
                    continue
                erows.append({
                    'soc': soc, 'element_id': eid, 'domain': domain,
                    'importance': mean([c.get('IM') for c in cells]),
                    'level': mean([c.get('LV') for c in cells]),
                    'low_precision': 1 if any(c.get('supp') for c in cells) else 0,
                    'n_onet': len(cells),
                })
    C.stage_csv('onet_elements', [
        C.col('soc', 'string', nullable=False), C.col('element_id', 'string', desc='O*NET content model element id', nullable=False),
        C.col('domain', 'string', desc='ability, skill_essential, skill_transferable, knowledge or activity (generalized work activity)', nullable=False),
        C.col('importance', 'float', unit='1-5', desc='IM scale'),
        C.col('level', 'float', unit='0-7', desc='LV scale'),
        C.col('low_precision', 'bool', nullable=False),
        C.col('n_onet', 'int', desc='O*NET-SOC codes averaged into this SOC value', nullable=False),
    ], erows, ['soc', 'element_id'], SRC, SRC_DATE,
        'Abilities (52), skills (10 essential, 25 transferable), knowledge (33) and generalized work activities (41) per SOC occupation', soc_col='soc',
        notes='Rolled to SOC 2018: the .00 O*NET-SOC code when it has data, else the unweighted mean of the detail codes.')

    cm = {}
    for r in rd('content_model_reference.csv'):
        cm[r['Element ID']] = r['Description']
    C.stage_csv('onet_element_ref', [
        C.col('element_id', 'string', nullable=False), C.col('domain', 'string', nullable=False),
        C.col('name', 'string', nullable=False), C.col('slug', 'string', nullable=False), C.col('description', 'string'),
    ], [{'element_id': e, 'domain': d, 'name': n, 'slug': slug(n), 'description': cm.get(e, '')} for e, (d, n) in eref.items()],
        ['element_id'], SRC, SRC_DATE, 'Names and descriptions of the elements in onet_elements')

    wcv = collections.defaultdict(dict)
    wcn = collections.OrderedDict()
    by_soc = collections.defaultdict(set)
    for r in rd('work_context.csv'):
        if r['Scale ID'] not in ('CX', 'CT'):
            continue
        code = r['O*NET-SOC Code']
        wcn[r['Element ID']] = (r['Element Name'], r['Scale ID'])
        wcv[(code, r['Element ID'])] = (C.fnum(r['Data Value']), 1 if r['Recommend Suppress'] == 'Y' else 0)
        by_soc[C.soc6(code)].add(code)
    chosen = pick(by_soc)
    wl = []
    wide = {}
    for soc, codes in chosen.items():
        wide[soc] = {'soc': soc}
        for eid, (name, scale) in wcn.items():
            cells = [wcv.get((c, eid)) for c in codes]
            cells = [c for c in cells if c and c[0] is not None]
            if not cells:
                continue
            v = mean([c[0] for c in cells])
            wl.append({'soc': soc, 'element_id': eid, 'value': v, 'low_precision': 1 if any(c[1] for c in cells) else 0})
            wide[soc]['wc_' + slug(name)[:48]] = v
    C.stage_csv('onet_work_context', [
        C.col('soc', 'string', nullable=False), C.col('element_id', 'string', nullable=False),
        C.col('value', 'float', unit='1-5 (1-3 for work schedules and work week)', desc='mean of the CX (or CT) context scale'),
        C.col('low_precision', 'bool', nullable=False),
    ], wl, ['soc', 'element_id'], SRC, SRC_DATE, 'All 57 work context items per SOC occupation, long form', soc_col='soc')
    wcols = [C.col('soc', 'string', nullable=False)]
    wref = []
    for eid, (name, scale) in wcn.items():
        cname = 'wc_' + slug(name)[:48]
        wcols.append(C.col(cname, 'float', unit='1-5' if scale == 'CX' else '1-3', desc=name + ' (' + eid + ')'))
        wref.append({'element_id': eid, 'domain': 'work_context', 'name': name, 'column': cname, 'scale': scale, 'description': cm.get(eid, '')})
    C.stage_csv('occ_work_context', wcols, list(wide.values()), ['soc'], SRC, SRC_DATE,
        'The same work context items pivoted wide, one column per item: physical presence, hands-on work, face-to-face contact, exposure, automation, consequence of error, decision freedom', soc_col='soc',
        notes='Anchors: frequency items run 1 never to 5 every day; physical proximity 1 beyond 100 ft to 5 near touching; degree of automation 1 not at all to 5 completely; time-spent items 1 never to 5 continually.')
    C.stage_csv('onet_work_context_ref', [
        C.col('element_id', 'string', nullable=False), C.col('domain', 'string', nullable=False), C.col('name', 'string', nullable=False),
        C.col('column', 'string', desc='column name in occ_work_context', nullable=False), C.col('scale', 'string', nullable=False), C.col('description', 'string'),
    ], wref, ['element_id'], SRC, SRC_DATE, 'Work context item names, descriptions and their column in occ_work_context')

    ts = []
    seen = set()
    for r in rd('software_skills.csv'):
        k = (r['O*NET-SOC Code'], r['Workplace Example'])
        if k in seen:
            continue
        seen.add(k)
        ts.append({'onet_soc': k[0], 'soc': C.soc6(k[0]), 'example': k[1], 'category_id': r['Element ID'], 'category': r['Element Name'],
                   'hot': 1 if r['Hot Technology'] == 'Y' else 0, 'in_demand': 1 if r['In Demand'] == 'Y' else 0})
    C.stage_csv('onet_software', [
        C.col('onet_soc', 'string', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('example', 'string', desc='named software product or tool', nullable=False),
        C.col('category_id', 'string'), C.col('category', 'string', desc='software category'),
        C.col('hot', 'bool', desc='1 when O*NET marks it a hot technology (frequent in employer postings)', nullable=False),
        C.col('in_demand', 'bool', desc='1 when frequent in postings for this occupation', nullable=False),
    ], ts, ['onet_soc', 'example'], SRC, SRC_DATE, 'Software and tools named for each occupation (O*NET 31.0 Software Skills, formerly Technology Skills)', soc_col='soc')

    tt = []
    seen = set()
    for r in rd('job_titles.csv'):
        t = C.norm_text(r['Job Title'])
        k = (r['O*NET-SOC Code'], C.norm_key(t))
        if not t or k in seen:
            continue
        seen.add(k)
        tt.append({'onet_soc': k[0], 'soc': C.soc6(k[0]), 'title': t, 'norm': k[1], 'short': C.norm_text(r['Short Title']), 'kind': 'alternate', 'sources': r['Source(s)'], 'featured': 0})
    idx = {(r['onet_soc'], r['norm']): r for r in tt}
    for r in rd('sample_of_reported_titles.csv'):
        t = C.norm_text(r['Reported Job Title'])
        k = (r['O*NET-SOC Code'], C.norm_key(t))
        if not t:
            continue
        feat = 1 if r['Shown in My Next Move'] == 'Y' else 0
        if k in idx:
            idx[k]['kind'] = 'reported'
            idx[k]['featured'] = max(idx[k]['featured'], feat)
            continue
        row = {'onet_soc': k[0], 'soc': C.soc6(k[0]), 'title': t, 'norm': k[1], 'short': '', 'kind': 'reported', 'sources': '', 'featured': feat}
        idx[k] = row
        tt.append(row)
    for r in occ:
        k = (r['O*NET-SOC Code'], C.norm_key(r['Title']))
        if k in idx:
            idx[k]['kind'] = 'canonical'
            continue
        row = {'onet_soc': k[0], 'soc': C.soc6(k[0]), 'title': r['Title'], 'norm': k[1], 'short': '', 'kind': 'canonical', 'sources': '', 'featured': 1}
        idx[k] = row
        tt.append(row)
    C.stage_csv('onet_titles', [
        C.col('onet_soc', 'string', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('title', 'string', nullable=False), C.col('norm', 'string', desc='title normalized by the CONTRACT section 4 rule', nullable=False),
        C.col('short', 'string', desc='O*NET short title or acronym'),
        C.col('kind', 'string', desc='canonical (the occupation title), reported (titles incumbents gave in the survey) or alternate (lay titles)', nullable=False),
        C.col('sources', 'string', desc='O*NET source codes of an alternate title'),
        C.col('featured', 'bool', desc='1 for a canonical title or a reported title shown on My Next Move', nullable=False),
    ], tt, ['onet_soc', 'norm'], SRC, SRC_DATE, 'Occupation titles, reported titles and alternate job titles mapped to O*NET-SOC and SOC 2018', soc_col='soc',
        notes='A normalized title can map to several occupations; rank canonical over reported over alternate. The entities stage owns the title index; this is the raw O*NET evidence.')

    ed = collections.defaultdict(dict)
    by_soc = collections.defaultdict(set)
    for r in rd('education.csv'):
        if r['Scale ID'] not in ('RL', 'RQ'):
            continue
        code = r['O*NET-SOC Code']
        ed[code].setdefault(r['Scale ID'], {})[int(r['Category'])] = C.fnum(r['Data Value'])
        by_soc[C.soc6(code)].add(code)
    te = collections.defaultdict(dict)
    for r in rd('training_and_experience.csv'):
        if r['Scale ID'] not in ('RW', 'OJ'):
            continue
        code = r['O*NET-SOC Code']
        te[code].setdefault(r['Scale ID'], {})[int(r['Category'])] = C.fnum(r['Data Value'])
        by_soc[C.soc6(code)].add(code)
    chosen = pick(by_soc)
    edrows = []
    for soc, codes in chosen.items():
        dist = []
        rw = []
        oj = []
        for c in codes:
            e = ed.get(c, {})
            d = e.get('RQ') or e.get('RL')
            if d and sum(v or 0 for v in d.values()) > 0:
                dist.append(d)
            t = te.get(c, {})
            if t.get('RW') and sum(v or 0 for v in t['RW'].values()) > 0:
                rw.append(t['RW'])
            if t.get('OJ') and sum(v or 0 for v in t['OJ'].values()) > 0:
                oj.append(t['OJ'])
        if not dist and not rw and not oj:
            continue
        row = {'soc': soc}
        if dist:
            avg = {k: mean([(d.get(k) or 0.0) for d in dist]) for k in range(1, 13)}
            tot = sum(avg.values()) or 1.0
            for k in range(1, 13):
                row['edu_c%d' % k] = 100.0 * avg[k] / tot
            row['edu_ba_plus'] = sum(row['edu_c%d' % k] for k in range(6, 13))
            row['edu_grad_plus'] = sum(row['edu_c%d' % k] for k in range(8, 13))
        if rw:
            avg = {k: mean([(d.get(k) or 0.0) for d in rw]) for k in range(1, 12)}
            tot = sum(avg.values()) or 1.0
            row['exp_none'] = 100.0 * avg[1] / tot
            row['exp_over_2y'] = 100.0 * sum(avg[k] for k in range(7, 12)) / tot
            row['exp_months_mean'] = sum(RW_MONTHS[k] * avg[k] for k in range(1, 12)) / tot
        if oj:
            avg = {k: mean([(d.get(k) or 0.0) for d in oj]) for k in range(1, 10)}
            tot = sum(avg.values()) or 1.0
            row['ojt_months_mean'] = sum(OJ_MONTHS[k] * avg[k] for k in range(1, 10)) / tot
        edrows.append(row)
    ecols = [C.col('soc', 'string', nullable=False)]
    enames = ['less than high school', 'high school diploma', 'post-secondary certificate', 'some college', "associate's degree", "bachelor's degree", 'post-baccalaureate certificate', "master's degree", "post-master's certificate", 'first professional degree', 'doctoral degree', 'post-doctoral training']
    for k in range(1, 13):
        ecols.append(C.col('edu_c%d' % k, 'float', unit='percent 0-100', desc='share of incumbents saying the job requires: ' + enames[k - 1]))
    ecols += [
        C.col('edu_ba_plus', 'float', unit='percent 0-100', desc="derived: share requiring a bachelor's degree or more (categories 6-12)"),
        C.col('edu_grad_plus', 'float', unit='percent 0-100', desc="derived: share requiring a master's degree or more (categories 8-12)"),
        C.col('exp_none', 'float', unit='percent 0-100', desc='share saying no related work experience is required'),
        C.col('exp_over_2y', 'float', unit='percent 0-100', desc='share saying over two years of related work experience is required'),
        C.col('exp_months_mean', 'float', unit='months', desc='derived: expected related work experience required, category midpoints (assumption, params onet_rw_months)'),
        C.col('ojt_months_mean', 'float', unit='months', desc='derived: expected on-the-job training, category midpoints (assumption, params onet_oj_months)'),
    ]
    C.stage_csv('onet_education', ecols, edrows, ['soc'], SRC, SRC_DATE,
        'Education, related work experience and on-the-job training that incumbents say the job requires', soc_col='soc')

    rel = {}
    for r in rd('related_occupations.csv'):
        a = C.soc6(r['O*NET-SOC Code'])
        b = C.soc6(r['Related O*NET-SOC Code'])
        if a == b:
            continue
        i = int(r['Index'])
        k = (a, b)
        if k not in rel or i < rel[k][0]:
            rel[k] = (i, r['Relatedness Tier'])
    C.stage_csv('onet_related', [
        C.col('soc', 'string', nullable=False), C.col('related_soc', 'string', nullable=False),
        C.col('rank', 'int', desc='1 is the most related; best rank across O*NET-SOC detail codes', nullable=False),
        C.col('tier', 'string', desc='Primary-Short (1-5), Primary-Long (6-10) or Supplemental (11-20)', nullable=False),
    ], [{'soc': a, 'related_soc': b, 'rank': v[0], 'tier': v[1]} for (a, b), v in rel.items()], ['soc', 'related_soc'], SRC, SRC_DATE,
        'Related occupations by similarity of work, for fallbacks and for naming where a position could move', soc_col='soc')

    em = []
    for i, r in enumerate(rd('emerging_tasks.csv')):
        em.append({'n': i + 1, 'onet_soc': r['O*NET-SOC Code'], 'soc': C.soc6(r['O*NET-SOC Code']), 'category': r['Category'],
                   'original_task_id': C.fnum(r['Original Task ID']), 'date': (r['Date'][3:] + '-' + r['Date'][:2]) if r['Date'] else '',
                   'domain_source': r['Domain Source'], 'task': r['Task']})
    C.stage_csv('onet_emerging_tasks', [
        C.col('n', 'int', nullable=False), C.col('onet_soc', 'string', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('category', 'string', desc='New or Revision'), C.col('original_task_id', 'float', desc='task revised, when a revision'),
        C.col('date', 'string', unit='YYYY-MM'), C.col('domain_source', 'string'), C.col('task', 'string', nullable=False),
    ], em, ['n'], SRC, SRC_DATE, 'Tasks O*NET has flagged as newly emerging or revised for an occupation', soc_col='soc')

    C.register_source('onet', name='O*NET Database', url='https://www.onetcenter.org/database.html',
        gives='Occupations, task statements with importance, relevance and frequency, detailed work activities, abilities, skills, knowledge, work activities, work context, software, job zones, education and experience, titles, related occupations, emerging tasks',
        license='CC BY 4.0 (USDOL/ETA); attribution required', vintage='O*NET %s, August 2026' % VERSION,
        cadence='quarterly; the primary update lands each August', status='live',
        files=[ZIP], note='O*NET 31.0 renamed several files: Skills became Essential Skills and Transferable Skills, Technology Skills became Software Skills, Alternate Titles became Job Titles.',
        tables=['onet_occupations', 'onet_tasks', 'onet_dwa', 'onet_task_dwa', 'onet_elements', 'onet_element_ref', 'onet_work_context', 'occ_work_context', 'onet_work_context_ref', 'onet_software', 'onet_titles', 'onet_education', 'onet_related', 'onet_emerging_tasks'])


if __name__ == '__main__':
    main()
