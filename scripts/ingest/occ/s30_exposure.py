import collections
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

import numpy as np

THEORY = ['eloundou_gpt4_beta', 'eloundou_human_beta', 'eisfeldt_total', 'ilo_2025', 'felten_lm_aioe']
USAGE = ['aei_observed', 'msft_applicability']
LLM = THEORY + USAGE
PRE = ['felten_aioe', 'webb_ai', 'sml', 'frey_osborne']
EXTRA = ['bls_rank', 'aei_usage_ratio']
ALL = LLM + PRE + EXTRA
DESC = {
    'eloundou_gpt4_beta': ('share 0-1', 'Eloundou et al. beta, GPT-4 rated (x_eloundou_occ.gpt4_beta), 2023'),
    'eloundou_human_beta': ('share 0-1', 'Eloundou et al. beta, human rated (x_eloundou_occ.human_beta), 2023'),
    'eisfeldt_total': ('share 0-1', 'Eisfeldt et al. generative AI exposure, total (x_eisfeldt_occ.total), 2023'),
    'ilo_2025': ('score 0-1', 'ILO 2025 generative AI exposure (x_ilo_occ.score_2025)'),
    'felten_lm_aioe': ('z-score', 'Felten et al. language-modeling AIOE (x_felten_occ.lm_aioe), 2023'),
    'aei_observed': ('share 0-1', 'Anthropic observed exposure (aei_job_exposure.observed_exposure), 2026-03'),
    'msft_applicability': ('score 0-1', 'Microsoft AI applicability score (x_msft_occ.applicability), 2024 usage'),
    'felten_aioe': ('z-score', 'Felten et al. AIOE, all AI applications (x_felten_occ.aioe), 2021'),
    'webb_ai': ('percentile 1-100', 'Webb AI patent exposure (x_prellm_occ.webb_ai), 2020'),
    'sml': ('1-5', 'Suitability for machine learning (x_prellm_occ.sml), 2018'),
    'frey_osborne': ('probability 0-1', 'Frey and Osborne probability of computerisation (x_prellm_occ.frey_osborne), 2013'),
    'bls_rank': ('1-4', 'BLS relative AI exposure category (ep_occupations.ai_exposure_rank), 2026-08'),
    'aei_usage_ratio': ('ratio', 'Claude.ai usage share over US employment share, May 2026 (aei_occ.usage_per_emp_share)'),
}
THETA_ITEMS = [
    ('communication', [('4.C.1.a.2.l', 1), ('4.C.1.a.2.c', 1)]),
    ('responsibility', [('4.C.1.c.2', 1), ('4.C.1.c.1', 1)]),
    ('physical', [('4.C.2.a.1.c', 1), ('4.C.2.a.3', 1)]),
    ('criticality', [('4.C.3.a.1', 1), ('4.C.3.a.4', 1), ('4.C.3.a.2.b', 1)]),
    ('routine', [('4.C.3.b.2', -1), ('4.C.3.b.8', 1)]),
]


def f(v):
    return C.fnum(v)


def pct_rank(vals):
    keys = [k for k, v in vals.items() if v is not None]
    keys.sort(key=lambda k: vals[k])
    n = len(keys)
    out = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[keys[j + 1]] == vals[keys[i]]:
            j += 1
        r = ((i + j) / 2.0 + 0.5) / n
        for k in keys[i:j + 1]:
            out[k] = r
        i = j + 1
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def sd(xs):
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def spearman(a, b):
    keys = [k for k in a if k in b and a[k] is not None and b[k] is not None]
    if len(keys) < 10:
        return None, len(keys)
    ra = pct_rank({k: a[k] for k in keys})
    rb = pct_rank({k: b[k] for k in keys})
    x = np.array([ra[k] for k in keys])
    y = np.array([rb[k] for k in keys])
    return float(np.corrcoef(x, y)[0, 1]), len(keys)


def main():
    soc_rows = C.read_stage('soc')
    det = [r for r in soc_rows if r['level'] == 'detailed']
    uni = [r['soc'] for r in det]
    parent = {r['soc']: (r['broad'], r['minor'], r['major']) for r in det}

    raw = {m: {} for m in ALL}
    for r in C.read_stage('x_eloundou_occ'):
        raw['eloundou_gpt4_beta'][r['soc']] = f(r['gpt4_beta'])
        raw['eloundou_human_beta'][r['soc']] = f(r['human_beta'])
    for r in C.read_stage('x_eisfeldt_occ'):
        raw['eisfeldt_total'][r['soc']] = f(r['total'])
    for r in C.read_stage('x_ilo_occ'):
        raw['ilo_2025'][r['soc']] = f(r['score_2025'])
    for r in C.read_stage('x_felten_occ'):
        raw['felten_lm_aioe'][r['soc']] = f(r['lm_aioe'])
        raw['felten_aioe'][r['soc']] = f(r['aioe'])
    for r in C.read_stage('aei_job_exposure'):
        raw['aei_observed'][r['soc']] = f(r['observed_exposure'])
    for r in C.read_stage('x_msft_occ'):
        raw['msft_applicability'][r['soc']] = f(r['applicability'])
    for r in C.read_stage('x_prellm_occ'):
        raw['webb_ai'][r['soc']] = f(r['webb_ai'])
        raw['sml'][r['soc']] = f(r['sml'])
        raw['frey_osborne'][r['soc']] = f(r['frey_osborne'])
    nem = {r['soc']: r['nem_code'] for r in C.read_stage('soc_nem')}
    ep = {r['nem_code']: r for r in C.read_stage('ep_occupations')}
    for s in uni:
        e = ep.get(nem.get(s) or '')
        if e and e['ai_exposure_rank']:
            raw['bls_rank'][s] = f(e['ai_exposure_rank'])
    for r in C.read_stage('aei_occ'):
        if r['period'] == '2026-05' and r['source'] == 'claude_ai' and r['usage_per_emp_share']:
            raw['aei_usage_ratio'][r['soc']] = f(r['usage_per_emp_share'])
    for m in ALL:
        raw[m] = {k: v for k, v in raw[m].items() if k in parent and v is not None}

    emp = {}
    oews = {r['soc']: r['oews_code'] for r in C.read_stage('soc_oews')}
    members = collections.Counter(v for v in oews.values() if v)
    nat = {r['occ_code']: f(r['tot_emp']) for r in C.read_stage('oews_national')}
    for s in uni:
        oc = oews.get(s)
        if oc and nat.get(oc):
            emp[s] = nat[oc] / members[oc]

    pr = {m: pct_rank(raw[m]) for m in ALL}

    wc = collections.defaultdict(dict)
    for r in C.read_stage('onet_work_context'):
        wc[r['soc']][r['element_id']] = f(r['value'])
    jz = collections.defaultdict(list)
    for r in C.read_stage('onet_occupations'):
        if r['job_zone']:
            jz[r['soc']].append((r['is_base'] == '1', float(r['job_zone'])))
    theta = {}
    comps = {}
    for s in uni:
        w = wc.get(s)
        z = jz.get(s)
        if not w or not z:
            continue
        base = [x[1] for x in z if x[0]] or [x[1] for x in z]
        c = {}
        ok = True
        for name, items in THETA_ITEMS:
            vals = []
            for eid, sign in items:
                v = w.get(eid)
                if v is None:
                    ok = False
                    break
                x = (v - 1.0) / 4.0 * 100.0
                vals.append(x if sign > 0 else 100.0 - x)
            if not ok:
                break
            c[name] = sum(vals) / len(vals)
        if not ok:
            continue
        c['skills'] = 20.0 * sum(base) / len(base)
        comps[s] = c
        theta[s] = sum(c.values()) / 6.0 / 100.0
    tmin = min(theta.values())
    tmin_soc = min(theta, key=lambda k: theta[k])
    C.log('complementarity theta: n', len(theta), 'min', round(tmin, 3), tmin_soc, 'max', round(max(theta.values()), 3))

    rob = {r['soc']: r for r in C.read_stage('aei_robot_occ')}
    tele = {r['soc']: f(r['teleworkable']) for r in C.read_stage('x_dingel_neiman_occ')}
    yale = {r['soc']: r for r in C.read_stage('x_yale_occ')}

    rows = []
    for s in uni:
        row = {'soc': s}
        for m in ALL:
            row[m] = raw[m].get(s)
            row[m + '_pct'] = pr[m].get(s)
        th = [pr[m].get(s) for m in THEORY]
        us = [pr[m].get(s) for m in USAGE]
        allp = [x for x in th + us if x is not None]
        nth = len([x for x in th if x is not None])
        nus = len([x for x in us if x is not None])
        row['n_theory'] = nth
        row['n_usage'] = nus
        row['n_measures'] = len(allp)
        ct = mean(th) if nth >= 2 else None
        cu = mean(us) if nus >= 1 else None
        row['consensus_theory'] = ct
        row['consensus_usage'] = cu
        row['consensus_equal'] = mean(allp) if len(allp) >= 3 else None
        row['consensus'] = (0.5 * ct + 0.5 * cu) if (ct is not None and cu is not None) else None
        row['disagreement'] = sd(allp) if len(allp) >= 3 else None
        row['spread'] = (max(allp) - min(allp)) if len(allp) >= 3 else None
        row['theory_minus_usage'] = (ct - cu) if (ct is not None and cu is not None) else None
        row['theta'] = theta.get(s)
        if s in theta:
            row['c_adjust'] = 1.0 - (theta[s] - tmin)
            if row['consensus'] is not None:
                row['consensus_c'] = row['consensus'] * row['c_adjust']
        r = rob.get(s)
        if r:
            row['robot_exposure_index'] = f(r['robot_exposure_index'])
            row['physical_time_share'] = f(r['physical_time_share'])
        row['teleworkable'] = tele.get(s)
        y = yale.get(s)
        if y:
            row['yale_pca'] = f(y['pca_score'])
        row['emp'] = emp.get(s)
        rows.append(row)

    have = [r for r in rows if all(r[m + '_pct'] is not None for m in LLM)]
    X = np.array([[r[m + '_pct'] for m in LLM] for r in have])
    Xc = X - X.mean(axis=0)
    Xs = Xc / X.std(axis=0, ddof=1)
    cov = np.cov(Xs, rowvar=False)
    w, v = np.linalg.eigh(cov)
    pc = v[:, -1]
    if pc.sum() < 0:
        pc = -pc
    share = float(w[-1] / w.sum())
    mu = X.mean(axis=0)
    sg = X.std(axis=0, ddof=1)
    load = {m: float(pc[i]) for i, m in enumerate(LLM)}
    for r in rows:
        vals = [r[m + '_pct'] for m in LLM]
        if all(x is not None for x in vals):
            r['consensus_pc1'] = float(sum(pc[i] * (vals[i] - mu[i]) / sg[i] for i in range(len(LLM))))
    pcr = pct_rank({r['soc']: r.get('consensus_pc1') for r in rows})
    for r in rows:
        r['consensus_pc1_pct'] = pcr.get(r['soc'])
    C.log('PC1 explains', round(share, 3), 'loadings', {k: round(x, 3) for k, x in load.items()}, 'n', len(have))

    by_group = collections.defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])
    for r in rows:
        if r['consensus'] is None:
            continue
        wgt = r['emp'] or 0.0
        for lvl in parent[r['soc']]:
            g = by_group[lvl]
            g[0] += wgt * r['consensus']
            g[1] += wgt
            g[2] += r['consensus']
            g[3] += (r['disagreement'] or 0.0)
            g[4] += 1
    level = {r['soc']: r['level'] for r in soc_rows}
    grows = []
    gval = {}
    for g, a in by_group.items():
        val = a[0] / a[1] if a[1] > 0 else a[2] / a[4]
        gval[g] = val
        grows.append({'soc_group': g, 'level': level.get(g, ''), 'consensus': val, 'consensus_unweighted': a[2] / a[4], 'disagreement_mean': a[3] / a[4], 'n_occupations': a[4], 'emp': a[1]})
    for r in rows:
        if r['consensus'] is not None:
            r['consensus_filled'] = r['consensus']
            r['fill_level'] = 'own'
            continue
        if r['consensus_equal'] is not None:
            r['consensus_filled'] = r['consensus_equal']
            r['fill_level'] = 'own_partial'
            continue
        one = mean([r[m + '_pct'] for m in LLM])
        if one is not None and r['n_measures'] >= 2:
            r['consensus_filled'] = one
            r['fill_level'] = 'own_partial'
            continue
        for name, g in zip(('broad', 'minor', 'major'), parent[r['soc']]):
            if g in gval:
                r['consensus_filled'] = gval[g]
                r['fill_level'] = name
                break

    t_onet = C.read_stage('onet_tasks')
    tids = [int(r['task_id']) for r in t_onet]
    tsoc = {int(r['task_id']): r['soc'] for r in t_onet}
    T = {t: {'task_id': t, 'soc': tsoc[t]} for t in tids}
    for r in C.read_stage('x_eloundou_task'):
        t = int(r['task_id'])
        if t in T:
            T[t]['eloundou_human_beta'] = f(r['human_beta'])
            T[t]['eloundou_gpt4_beta'] = f(r['gpt4_beta'])
            T[t]['eloundou_gpt4_automation'] = f(r['gpt4_automation'])
    for r in C.read_stage('aei_task_penetration'):
        t = int(r['task_id'])
        if t in T:
            T[t]['aei_penetration'] = f(r['penetration'])
    iwa = {r['iwa_id']: r for r in C.read_stage('x_msft_iwa') if r['iwa_id']}
    ti = collections.defaultdict(set)
    for r in C.read_stage('onet_task_dwa'):
        if r['iwa_id']:
            ti[int(r['task_id'])].add(r['iwa_id'])
    for t, ids in ti.items():
        if t not in T:
            continue
        got = [iwa[i] for i in ids if i in iwa]
        if got:
            T[t]['msft_score_ai'] = mean([f(g['score_ai']) for g in got])
            T[t]['msft_score_user'] = mean([f(g['score_user']) for g in got])
            T[t]['msft_completion_ai'] = mean([f(g['completion_ai']) for g in got])
    for r in C.read_stage('x_msft_physical_task'):
        t = int(r['task_id'])
        if t in T:
            T[t]['physical_msft'] = int(r['physical'])
    for r in C.read_stage('aei_robot_task'):
        t = int(r['task_id'])
        if t in T:
            T[t]['physical_anthropic'] = int(r['physical'])
            T[t]['robot_tier_score'] = f(r['tier_score'])
            T[t]['time_share'] = f(r['time_share'])
    for r in C.read_stage('x_workbank_task'):
        t = int(r['task_id'])
        if t in T:
            T[t]['workbank_capacity'] = f(r['expert_automation_capacity'])
            T[t]['workbank_desire'] = f(r['worker_automation_desire'])
    latest = collections.defaultdict(dict)
    for r in C.read_stage('aei_task'):
        t = int(r['task_id'])
        if t not in T:
            continue
        key = (r['source'], r['period'])
        latest[t][key] = r
    for t, d in latest.items():
        for src, pref in (('claude_ai', 'chat'), ('1p_api', 'api')):
            ks = sorted(k for k in d if k[0] == src)
            if not ks:
                continue
            last = d[ks[-1]]
            T[t]['aei_%s_pct' % pref] = f(last['pct_split'])
            T[t]['aei_%s_period' % pref] = ks[-1][1]
            T[t]['aei_%s_automation_pct' % pref] = f(last['automation_pct'])
        ks = sorted(d)
        T[t]['aei_periods_seen'] = len(set(k[1] for k in ks))
        ho = [f(d[k]['human_only_time_mean']) for k in ks if d[k]['human_only_time_mean'] and k[1] in ('2025-11', '2026-02')]
        hw = [f(d[k]['human_with_ai_time_mean']) for k in ks if d[k]['human_with_ai_time_mean'] and k[1] in ('2025-11', '2026-02')]
        su = [f(d[k]['task_success_pct']) for k in ks if d[k]['task_success_pct']]
        au = [f(d[k]['ai_autonomy_mean']) for k in ks if d[k]['ai_autonomy_mean']]
        T[t]['aei_human_only_hours'] = mean(ho)
        T[t]['aei_human_with_ai_minutes'] = mean(hw)
        T[t]['aei_task_success_pct'] = mean(su)
        T[t]['aei_ai_autonomy'] = mean(au)
    TM = ['eloundou_gpt4_beta', 'eloundou_human_beta', 'aei_penetration', 'msft_score_ai']
    tp = {m: pct_rank({t: T[t].get(m) for t in T}) for m in TM}
    ms = sorted(r['msft_score_ai'] for r in T.values() if r.get('msft_score_ai') is not None)
    ms_cap = ms[int(0.99 * (len(ms) - 1))] if ms else 1.0
    for t, r in T.items():
        ps = [tp[m].get(t) for m in TM]
        got = [x for x in ps if x is not None]
        nat = [r.get('eloundou_gpt4_beta'), r.get('eloundou_human_beta'), r.get('aei_penetration'),
               min(1.0, r['msft_score_ai'] / ms_cap) if r.get('msft_score_ai') is not None else None]
        nat = [x for x in nat if x is not None]
        r['n_measures'] = len(got)
        r['task_exposure'] = mean(nat) if len(nat) >= 2 else None
        r['task_disagreement'] = sd(nat) if len(nat) >= 2 else None
        r['task_exposure_pct'] = mean(got) if len(got) >= 2 else None
        pa = r.get('physical_anthropic')
        pm = r.get('physical_msft')
        r['physical'] = pa if pa is not None else pm
        r['physical_agree'] = (1 if pa == pm else 0) if (pa is not None and pm is not None) else None
    tw = collections.defaultdict(lambda: [0.0, 0.0, 0, 0.0, 0.0])
    onet_of = {int(r['task_id']): r['onet_soc'] for r in t_onet}
    has_base = set(r['soc'] for r in t_onet if r['onet_soc'].endswith('.00'))
    for t, r in T.items():
        if r.get('time_share') is None:
            continue
        if r['soc'] in has_base and not onet_of[t].endswith('.00'):
            continue
        a = tw[r['soc']]
        a[3] += r['time_share']
        if r.get('physical') == 0:
            a[4] += r['time_share']
        if r.get('task_exposure') is not None:
            a[0] += r['time_share'] * r['task_exposure']
            a[1] += r['time_share']
            a[2] += 1
    for row in rows:
        a = tw.get(row['soc'])
        if a and a[1] > 0:
            row['exposed_time_share'] = a[0] / a[1]
            row['n_tasks_measured'] = a[2]
    cols = [C.col('soc', 'string', nullable=False)]
    for m in ALL:
        unit, d = DESC[m]
        cols.append(C.col(m, 'float', unit=unit, desc=d))
        cols.append(C.col(m + '_pct', 'float', unit='percentile 0-1', desc='rank of ' + m + ' among the detailed occupations that have it (ties share the mean rank)'))
    cols += [
        C.col('n_theory', 'int', desc='how many of the five theory-based language-model measures cover the occupation', nullable=False),
        C.col('n_usage', 'int', desc='how many of the two usage-based measures cover it', nullable=False),
        C.col('n_measures', 'int', desc='n_theory + n_usage', nullable=False),
        C.col('consensus_theory', 'float', unit='percentile 0-1', desc='mean percentile of the theory-based measures (needs two): ' + ', '.join(THEORY)),
        C.col('consensus_usage', 'float', unit='percentile 0-1', desc='mean percentile of the usage-based measures: ' + ', '.join(USAGE)),
        C.col('consensus_equal', 'float', unit='percentile 0-1', desc='mean percentile of all seven language-model measures present (needs three)'),
        C.col('consensus', 'float', unit='percentile 0-1', desc='the recommended consensus: half theory, half usage; empty unless both sides exist'),
        C.col('disagreement', 'float', unit='percentile points 0-1', desc='standard deviation of the seven percentiles: how far the measures disagree about this occupation'),
        C.col('spread', 'float', unit='percentile points 0-1', desc='highest minus lowest percentile among the seven'),
        C.col('theory_minus_usage', 'float', unit='percentile points', desc='consensus_theory minus consensus_usage: positive means the work is exposed on paper more than AI is seen doing it'),
        C.col('consensus_pc1', 'float', unit='score', desc='first principal component of the seven standardized percentiles (only where all seven exist); loadings in the table notes'),
        C.col('consensus_pc1_pct', 'float', unit='percentile 0-1'),
        C.col('theta', 'float', unit='0-1', desc='complementarity index built by the IMF method (Pizzinelli et al. 2023) from O*NET 31.0: communication, responsibility, physical conditions, criticality, routine, skills; higher means AI is more likely to complement the worker than replace them'),
        C.col('c_adjust', 'float', unit='factor', desc='1 - (theta - lowest theta): the IMF complementarity discount'),
        C.col('consensus_c', 'float', unit='0-1', desc='consensus times c_adjust: exposure discounted for complementarity'),
        C.col('exposed_time_share', 'float', unit='share 0-1', desc='bottom-up and absolute: the occupation\'s task time weighted by exposure_task.task_exposure (Anthropic time shares); roughly the share of working time language models can do or speed up'),
        C.col('n_tasks_measured', 'int', unit='tasks', desc='tasks behind exposed_time_share'),
        C.col('robot_exposure_index', 'float', unit='0-3', desc='Anthropic robot exposure (aei_robot_occ)'),
        C.col('physical_time_share', 'float', unit='share 0-1', desc='share of working time on physical tasks (aei_robot_occ)'),
        C.col('teleworkable', 'float', unit='share 0-1', desc='Dingel-Neiman work-from-home flag'),
        C.col('yale_pca', 'float', unit='index', desc='Budget Lab at Yale PCA score, for comparison only'),
        C.col('emp', 'float', unit='jobs', desc='OEWS May 2025 employment (an aggregate row split evenly over its SOC members)'),
        C.col('consensus_filled', 'float', unit='percentile 0-1', desc='consensus, or when the occupation lacks it: the partial mean of what it has, else the employment-weighted consensus of its broad, minor or major group'),
        C.col('fill_level', 'string', desc='own, own_partial, broad, minor or major: where consensus_filled came from'),
    ]
    corr = {}
    for a in LLM + PRE + ['bls_rank']:
        for b in LLM + PRE + ['bls_rank']:
            if a < b:
                rho, n = spearman(raw[a], raw[b])
                if rho is not None:
                    corr[a + '|' + b] = [round(rho, 3), n]
    cons = {r['soc']: r['consensus'] for r in rows}
    check = {}
    for name, other in (('bls_rank', raw['bls_rank']), ('yale_pca', {r['soc']: r.get('yale_pca') for r in rows}), ('consensus_pc1', {r['soc']: r.get('consensus_pc1') for r in rows})):
        rho, n = spearman(cons, other)
        check[name] = [round(rho, 3) if rho is not None else None, n]
    C.log('consensus vs', check)
    notes = ('Percentiles are unweighted ranks across detailed SOC occupations. consensus = 0.5 * mean percentile of the theory measures + 0.5 * mean percentile of the usage measures. '
             'This is the construction BLS used for its relative AI exposure categories (percentile rank within source, theory and observed-usage groups combined), with two more theory measures (ILO 2025, Felten language modeling) and a continuous result. '
             'It ranks occupations against each other; it is not a probability of job loss. '
             'PC1 explains %.1f%% of the variance of the seven percentiles; loadings %s. Spearman of consensus with the BLS category %s, with the Yale PCA score %s. '
             'bls_rank, aei_usage_ratio and the pre-language-model measures are carried for contrast and are not in the consensus. theta minimum is %.3f at %s.'
             % (100 * share, ', '.join('%s %.3f' % (k, x) for k, x in load.items()), check['bls_rank'][0], check['yale_pca'][0], tmin, tmin_soc))
    C.stage_csv('exposure_occ', cols, rows, ['soc'],
        'Reconciled by this project from x_eloundou_occ, x_eisfeldt_occ, x_ilo_occ, x_felten_occ, aei_job_exposure, x_msft_occ, x_prellm_occ, ep_occupations, aei_occ, onet_work_context', C.today(),
        'Every exposure measure on SOC 2018, each with its percentile, and the consensus with its disagreement', soc_col='soc', notes=notes,
        extra={'measures': {'theory': THEORY, 'usage': USAGE, 'pre_llm': PRE, 'not_in_consensus': EXTRA}, 'pc1': {'explained': round(share, 4), 'loadings': {k: round(x, 4) for k, x in load.items()}, 'n': len(have)},
               'spearman': corr, 'consensus_checks': check, 'theta_min': round(tmin, 4)})

    C.stage_csv('exposure_group', [
        C.col('soc_group', 'string', desc='SOC broad, minor or major group code', nullable=False), C.col('level', 'string', nullable=False),
        C.col('consensus', 'float', unit='percentile 0-1', desc='employment-weighted mean consensus of the detailed occupations in the group'),
        C.col('consensus_unweighted', 'float', unit='percentile 0-1'),
        C.col('disagreement_mean', 'float', unit='percentile points 0-1'),
        C.col('n_occupations', 'int', nullable=False), C.col('emp', 'float', unit='jobs'),
    ], grows, ['soc_group'], 'Derived from exposure_occ and OEWS May 2025 employment', C.today(),
        'Consensus exposure by SOC group, for positions that resolve only to a group')

    thr = [dict(soc=s, theta=theta[s], **comps[s]) for s in theta]
    C.stage_csv('complementarity', [
        C.col('soc', 'string', nullable=False), C.col('theta', 'float', unit='0-1'),
        C.col('communication', 'float', unit='0-100', desc='face-to-face discussions, public speaking'),
        C.col('responsibility', 'float', unit='0-100', desc='responsibility for others\' work outcomes, for others\' health and safety'),
        C.col('physical', 'float', unit='0-100', desc='outdoors exposed to weather, physical proximity'),
        C.col('criticality', 'float', unit='0-100', desc='consequence of error, freedom to make decisions, frequency of decision making'),
        C.col('routine', 'float', unit='0-100', desc='degree of automation (inverted), freedom to determine tasks, priorities and goals'),
        C.col('skills', 'float', unit='20-100', desc='job zone times 20'),
    ], thr, ['soc'], 'Replicated by this project from the method of Pizzinelli, Panton, Tavares, Cazzaniga, Li (IMF WP/23/216, section 2) on O*NET 31.0 work context and job zones', '2026-08 (O*NET 31.0)',
        'The IMF complementarity index and its six components: what shields a worker even when the tasks are exposed', soc_col='soc',
        notes='Not an IMF data release; the IMF publishes the method but no occupation file. Work context means are rescaled from 1-5 to 0-100; theta is the mean of the six components over 100. The IMF reports a minimum of 0.31 on older O*NET data.')

    tcols = [
        C.col('task_id', 'int', nullable=False), C.col('soc', 'string', nullable=False),
        C.col('task_exposure', 'float', unit='share 0-1', desc='task consensus on a natural scale: mean of the measures present (needs two) with eloundou_gpt4_beta and eloundou_human_beta as they are (0, 0.5, 1), aei_penetration as it is, and msft_score_ai divided by its 99th percentile and capped at 1; 0 means every measure says AI does none of it'),
        C.col('task_disagreement', 'float', unit='share 0-1', desc='standard deviation of those values: how far the measures disagree about the task'),
        C.col('task_exposure_pct', 'float', unit='percentile 0-1', desc='the same measures as ranks over all tasks, averaged; ties at zero are common, so a task no measure touches sits near 0.3'),
        C.col('n_measures', 'int', nullable=False),
        C.col('eloundou_gpt4_beta', 'float', unit='0, 0.5 or 1'), C.col('eloundou_human_beta', 'float', unit='0, 0.5 or 1'),
        C.col('eloundou_gpt4_automation', 'float', unit='0-1'),
        C.col('aei_penetration', 'float', unit='share 0-1', desc='Anthropic observed task penetration'),
        C.col('msft_score_ai', 'float', unit='score 0-1', desc='mean Microsoft AI-action score (completion times scope) of the task\'s intermediate work activities'),
        C.col('msft_score_user', 'float', unit='score 0-1'), C.col('msft_completion_ai', 'float', unit='share 0-1'),
        C.col('physical', 'bool', desc='1 when the task is physical: the Anthropic flag, or the Microsoft flag where Anthropic has none (the two agree on 93% of tasks)'),
        C.col('physical_anthropic', 'bool'), C.col('physical_msft', 'bool'),
        C.col('physical_agree', 'bool', desc='1 when both flags agree'),
        C.col('robot_tier_score', 'float', unit='0-3', desc='Anthropic robot exposure tier of a physical task'),
        C.col('time_share', 'float', unit='share 0-1', desc='share of the occupation\'s working time on the task (Anthropic estimate)'),
        C.col('aei_chat_pct', 'float', unit='percent 0-100', desc='latest Claude.ai usage share on the task (pct_split)'),
        C.col('aei_chat_period', 'string'), C.col('aei_chat_automation_pct', 'float', unit='percent 0-100'),
        C.col('aei_api_pct', 'float', unit='percent 0-100'), C.col('aei_api_period', 'string'), C.col('aei_api_automation_pct', 'float', unit='percent 0-100'),
        C.col('aei_periods_seen', 'int', desc='how many of the seven periods show usage on the task'),
        C.col('aei_human_only_hours', 'float', unit='hours', desc='mean over November 2025 and February 2026, both platforms, of Claude\'s estimate of human time without AI'),
        C.col('aei_human_with_ai_minutes', 'float', unit='minutes'),
        C.col('aei_task_success_pct', 'float', unit='percent 0-100'), C.col('aei_ai_autonomy', 'float', unit='1-5'),
        C.col('workbank_capacity', 'float', unit='1-5'), C.col('workbank_desire', 'float', unit='1-5'),
    ]
    C.stage_csv('exposure_task', tcols, list(T.values()), ['task_id'],
        'Reconciled by this project from x_eloundou_task, aei_task_penetration, aei_task, x_msft_iwa, x_msft_physical_task, aei_robot_task, x_workbank_task', C.today(),
        'Every task-level exposure measure on O*NET 31.0 task ids with a task consensus and disagreement', soc_col='soc', fmt_nd=6,
        notes='Task ids added after the source measures were built (O*NET 30 and 31) have no source rows and an empty consensus. Microsoft scores are inherited from the activity level, so tasks sharing activities share a score; its rescaling by the 99th percentile (%.4f) is an assumption.' % ms_cap)


if __name__ == '__main__':
    main()
