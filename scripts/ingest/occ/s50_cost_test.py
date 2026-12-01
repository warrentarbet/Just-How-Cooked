import collections
import datetime
import io
import json
import math
import os
import re
import statistics
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
import s02_onet
import s40_machine

ANNUAL_HOURS = 2080.0
WEEK_HOURS = 40.0
LN2 = math.log(2.0)
ALIAS = {'claude 4 opus': 'claude opus 4', 'claude 4 sonnet': 'claude sonnet 4', 'claude 4 1 opus': 'claude opus 4 1', 'gemini 2 5 pro preview': 'gemini 2 5 pro', 'gpt 4 0314': 'gpt 4 0314'}
SPANS = [('day', 8.0), ('week', 40.0), ('month', 2080.0 / 12.0)]


def f(v):
    return C.fnum(v)


def output_share():
    tar = tarfile.open(C.src_path('metr', 'repo.tar.gz'))
    member = [m for m in tar.getmembers() if m.name.endswith('reports/time-horizon-1-0/data/raw/runs.jsonl')][0]
    by = collections.defaultdict(list)
    for line in io.TextIOWrapper(tar.extractfile(member), encoding='utf-8'):
        r = json.loads(line)
        if r.get('generation_cost') and r['generation_cost'] > 0 and r.get('tokens_count') and r['tokens_count'] > 0:
            by[r['alias']].append(r['generation_cost'] / r['tokens_count'] * 1e6)
    tar.close()
    first = {}
    for r in sorted(C.read_stage('model_price_history'), key=lambda r: r['snapshot']):
        first.setdefault(r['key'], r)
    rows = []
    for alias, eff in by.items():
        if len(eff) < 100:
            continue
        k = s40_machine.mkey(re.sub(r'\(.*?\)', '', alias))
        k = ALIAS.get(k, k)
        p = first.get(k)
        if not p:
            continue
        ip = float(p['input_per_mtok'])
        op = float(p['output_per_mtok'])
        e = statistics.median(eff)
        if op <= ip:
            continue
        s = (e - ip) / (op - ip)
        rows.append({'model': alias, 'runs': len(eff), 'effective_per_mtok': round(e, 4), 'list_input_per_mtok': ip, 'list_output_per_mtok': op, 'effective_over_input': round(e / ip, 3), 'implied_output_share': round(s, 4)})
    ok = [r['implied_output_share'] for r in rows if 0.0 < r['implied_output_share'] < 0.25]
    return (statistics.median(ok) if ok else 0.07), rows, len(ok)


def p_success(minutes, h50, slope):
    if minutes is None or minutes <= 0 or not h50:
        return None
    return 1.0 / (1.0 + (minutes / h50) ** (-slope / LN2))


def main():
    with open(os.path.join(C.SOURCES, 'metr', 'derived.json'), encoding='utf-8') as fh:
        d = json.load(fh)
    m = d['metr']
    today = datetime.date.today()
    fr = m['frontier']
    meas_date = datetime.date.fromisoformat(fr['release_date'])
    dbl = m['published_doubling_days']['1.1']['from_2023_on']
    doubling = dbl['point_estimate']
    slope = m['slope_per_doubling_median']
    ta = m['tokens_fit']['log10_a']
    tb = m['tokens_fit']['b']
    s_out, share_rows, n_share = output_share()
    tiers = {r['tier']: r for r in C.read_stage('model_tiers')}
    hor = [r for r in C.read_stage('metr_horizons') if r['version'] == '1.1']

    def measured_h(as_of, col):
        xs = [float(r[col]) for r in hor if r['release_date'] <= as_of.isoformat() and r[col]]
        return max(xs) if xs else None

    def trend_h(as_of, base):
        return base * 2.0 ** ((as_of - meas_date).days / doubling)

    T = {}
    for name, t in tiers.items():
        lag = int(t['rule_lag_days'])
        as_of = today - datetime.timedelta(days=lag)
        pin = float(t['input_per_mtok'])
        pout = float(t['output_per_mtok'])
        T[name] = {
            'model_id': t['model_id'], 'lag_days': lag, 'as_of': as_of.isoformat(), 'input_per_mtok': pin, 'output_per_mtok': pout,
            'blended_per_mtok': (1.0 - s_out) * pin + s_out * pout,
            'h50_measured': measured_h(as_of, 'p50_minutes'), 'h80_measured': measured_h(as_of, 'p80_minutes'),
            'h50_trend': trend_h(as_of, fr['p50_minutes']), 'h80_trend': trend_h(as_of, fr['p80_minutes']),
        }
    F = T['frontier']
    tok_per_hour = 10 ** ta * 60.0 ** tb

    params = [
        {'name': 'annual_hours', 'value': ANNUAL_HOURS, 'unit': 'hours/year', 'kind': 'assumption', 'source': 'BLS year-round full-time convention (52 weeks x 40 hours)', 'note': 'converts time shares to hours and annual wages to hourly'},
        {'name': 'task_freq_per_year', 'value': {str(k): v for k, v in s02_onet.FREQ_PER_YEAR.items()}, 'unit': 'occurrences/year by O*NET FT category 1-7', 'kind': 'assumption', 'source': 'this project', 'note': 'yearly or less 1, more than yearly 4, more than monthly 24, more than weekly 110, daily 250, several times daily 750, hourly or more 2000'},
        {'name': 'onet_rw_months', 'value': {str(k): v for k, v in s02_onet.RW_MONTHS.items()}, 'unit': 'months by O*NET RW category', 'kind': 'assumption', 'source': 'category midpoints', 'note': 'over 10 years is taken as 12 years'},
        {'name': 'onet_oj_months', 'value': {str(k): v for k, v in s02_onet.OJ_MONTHS.items()}, 'unit': 'months by O*NET OJ category', 'kind': 'assumption', 'source': 'category midpoints', 'note': ''},
        {'name': 'tokens_log10_a', 'value': round(ta, 4), 'unit': 'log10 tokens at one human minute', 'kind': 'measured', 'source': 'fit on %d METR agent runs (six longest-horizon agents in the public file)' % m['tokens_fit']['n_runs'], 'source_date': '2026-03-06', 'note': 'tokens = 10^a * minutes^b, total tokens of a run; software, ML and cyber tasks'},
        {'name': 'tokens_b', 'value': round(tb, 4), 'unit': 'exponent', 'kind': 'measured', 'source': 'same fit', 'source_date': '2026-03-06', 'note': 'close to 1: token use is roughly proportional to the human time the task takes'},
        {'name': 'tokens_resid_sd_log10', 'value': round(m['tokens_fit']['resid_sd_log10'], 4), 'unit': 'log10 tokens', 'kind': 'measured', 'source': 'same fit', 'note': 'one standard deviation is a factor of %.1f either way' % (10 ** m['tokens_fit']['resid_sd_log10'])},
        {'name': 'tokens_per_human_hour', 'value': round(tok_per_hour), 'unit': 'tokens', 'kind': 'derived', 'source': 'tokens_log10_a and tokens_b at 60 minutes', 'note': ''},
        {'name': 'agent_output_token_share', 'value': round(s_out, 4), 'unit': 'share 0-1', 'kind': 'measured', 'source': 'median over %d models of the output share implied by METR measured run cost, tokens used and list prices (Time Horizon 1.0 raw runs)' % n_share, 'source_date': '2025-11', 'note': 'agent runs are about 93% input tokens; LMArena agent sessions imply the same mix (median 12.6 input-equivalent tokens per output token)', 'detail': share_rows},
        {'name': 'cache_read_share_of_input', 'value': 0.0, 'unit': 'share 0-1', 'kind': 'assumption', 'source': 'this project', 'note': 'METR priced runs without prompt caching; raising this lowers AI cost further'},
        {'name': 'horizon_frontier_measured', 'value': {'model': fr['model'], 'released': fr['release_date'], 'p50_minutes': round(fr['p50_minutes'], 1), 'p50_ci': [round(fr['p50_ci_low'], 1), round(fr['p50_ci_high'], 1)], 'p80_minutes': round(fr['p80_minutes'], 1), 'p80_ci': [round(fr['p80_ci_low'], 1), round(fr['p80_ci_high'], 1)]},
         'unit': 'minutes of human expert time', 'kind': 'measured', 'source': 'METR Time Horizon 1.1', 'source_date': '2026-09-08', 'note': 'the last robust measurement METR published; the page is frozen and newer models are unmeasured'},
        {'name': 'horizon_doubling_days', 'value': doubling, 'unit': 'days', 'kind': 'measured', 'source': 'METR Time Horizon 1.1, 2023 onward', 'source_date': '2026-09-08', 'note': '95%% interval %.0f to %.0f days; this project\'s refit on the published points gives %.1f days (frontier models from 2023) and %.1f (from 2024)' % (dbl['ci_low'], dbl['ci_high'], m['fits']['sota_from_2023']['doubling_days'], m['fits']['sota_from_2024']['doubling_days']), 'detail': {'published': m['published_doubling_days'], 'refit': m['fits']}},
        {'name': 'horizon_success_slope', 'value': round(slope, 4), 'unit': 'logit per doubling of task length', 'kind': 'measured', 'source': 'median of this project\'s logistic refits of METR raw runs for ' + ', '.join(m['slope_models']), 'source_date': '2026-03-06', 'note': 'P(success) = 1 / (1 + (L/H50)^(-slope/ln 2))'},
        {'name': 'horizon_frontier_trend_today', 'value': {'as_of': today.isoformat(), 'p50_minutes': round(F['h50_trend'], 1), 'p80_minutes': round(F['h80_trend'], 1)}, 'unit': 'minutes', 'kind': 'assumption', 'source': 'the measured frontier extrapolated %d days at the published doubling time' % (today - meas_date).days, 'note': 'an extrapolation, not a measurement; use horizon_frontier_measured to stay on measured ground'},
        {'name': 'tier_lag_days', 'value': {k: v['lag_days'] for k, v in T.items()}, 'unit': 'days', 'kind': 'assumption', 'source': 'this project', 'note': 'mid and cheap are the cheapest models at least as capable as the frontier was this long ago'},
        {'name': 'tiers', 'value': T, 'unit': 'USD per million tokens; minutes', 'kind': 'derived', 'source': 'model_tiers, metr_horizons', 'source_date': today.isoformat(), 'note': 'blended_per_mtok = (1 - agent_output_token_share) * input + agent_output_token_share * output; h50_measured is the best measured horizon among models released by the tier date'},
        {'name': 'rework_rule', 'value': '(1 - p) / p', 'unit': 'extra attempts per completed task', 'kind': 'assumption', 'source': 'this project', 'note': 'assumes a failed attempt is detected and rerun from scratch; p is the success probability at the task length'},
        {'name': 'review_share_of_human_time', 'value': 0.0, 'unit': 'share 0-1', 'kind': 'assumption', 'source': 'this project', 'note': 'human time spent checking AI output as a share of the human time for the task; 0 here, so the staged AI cost excludes review'},
        {'name': 'horizon_domain_factor', 'value': 1.0, 'unit': 'multiplier', 'kind': 'assumption', 'source': 'this project', 'note': 'METR measures software, ML and cyber tasks; 1.0 applies the same horizon to all non-physical work. GDPval, Remote Labor Index and APEX-Agents in epoch_benchmarks are the checks on other knowledge work'},
        {'name': 'physical_rule', 'value': 'a task Anthropic flags physical (Microsoft flag where Anthropic has none) is not agent-feasible', 'unit': '', 'kind': 'assumption', 'source': 'aei_robot_task, x_msft_physical_task', 'note': 'robot exposure for those tasks is in aei_robot_task'},
        {'name': 'human_cost_per_hour_metr', 'value': round(m['human_cost_per_hour_metr'], 2), 'unit': 'USD/hour', 'kind': 'measured', 'source': 'METR raw runs: human_cost over human_minutes', 'note': 'the expert rate METR assumes; the cost test uses OEWS wages instead'},
        {'name': 'wage_basis', 'value': 'OEWS May 2025 national median hourly wage of the occupation', 'unit': 'USD/hour', 'kind': 'assumption', 'source': 'oews_national', 'note': 'a default for the staged ratios; the engine should substitute the local wage at the seniority percentile. Wage only, no benefits or overhead'},
    ]
    C.stage_json('params', {'generated': C.now_iso(), 'params': params}, 'This project: every assumption and measured constant behind the cost test and the derived columns', today.isoformat(),
        'Parameters of the cost test and of every derived column: each one named, valued, sourced and marked measured, derived or assumption, so the engine can change it',
        notes='kind = measured: read from or fitted to a public dataset; derived: computed from other parameters; assumption: a choice of this project.')

    tasks = C.read_stage('onet_tasks')
    rob = {int(r['task_id']): r for r in C.read_stage('aei_robot_task')}
    xt = {int(r['task_id']): r for r in C.read_stage('exposure_task')}
    oews = {r['soc']: r['oews_code'] for r in C.read_stage('soc_oews')}
    wage = {r['occ_code']: r for r in C.read_stage('oews_national')}

    by_occ = collections.defaultdict(list)
    for r in tasks:
        tid = int(r['task_id'])
        rb = rob.get(tid)
        ts = f(rb['time_share']) if rb else None
        fq = f(r['freq_per_year'])
        if ts is not None and fq:
            by_occ[r['onet_soc']].append(ts * ANNUAL_HOURS / fq)
    occ_med = {k: statistics.median(v) for k, v in by_occ.items() if v}

    rows = []
    for r in tasks:
        tid = int(r['task_id'])
        rb = rob.get(tid)
        x = xt.get(tid, {})
        ts = f(rb['time_share']) if rb else None
        fq = f(r['freq_per_year'])
        phys = x.get('physical')
        phys = int(phys) if phys not in (None, '') else None
        row = {'task_id': tid, 'soc': r['soc'], 'onet_soc': r['onet_soc'], 'physical': phys, 'agent_feasible': (0 if phys else 1) if phys is not None else None,
               'time_share': ts, 'freq_per_year': fq}
        if ts is not None:
            row['hours_per_year'] = ts * ANNUAL_HOURS
            row['hours_per_week'] = ts * WEEK_HOURS
        L = None
        if ts is not None and fq:
            L = ts * ANNUAL_HOURS / fq
            row['hours_basis'] = 'time_share/frequency'
        elif ts is not None and r['onet_soc'] in occ_med:
            L = min(occ_med[r['onet_soc']], ts * ANNUAL_HOURS)
            row['hours_basis'] = 'occupation median'
        else:
            row['hours_basis'] = 'none'
        if L is not None:
            L = max(L, 1.0 / 60.0)
            if ts is not None:
                L = min(L, ts * ANNUAL_HOURS) if ts > 0 else L
        row['hours_per_occurrence'] = L
        row['hours_aei'] = f(x.get('aei_human_only_hours'))
        oc = oews.get(r['soc'])
        w = f(wage[oc]['h_median']) if oc and oc in wage else None
        row['wage_hourly'] = w
        if L is not None:
            mins = L * 60.0
            tok = 10 ** ta * mins ** tb
            row['tokens'] = tok
            if w is not None:
                row['human_cost'] = w * L
            for name in ('frontier', 'mid', 'cheap'):
                t = T[name]
                c = tok * t['blended_per_mtok'] / 1e6
                p = p_success(mins, t['h50_measured'], slope)
                row['cost_' + name] = c
                row['p_' + name] = p
                if p:
                    row['rework_' + name] = (1.0 - p) / p
                    row['eff_cost_' + name] = c / p
                    if w is not None:
                        row['cost_ratio_' + name] = (w * L) / (c / p)
            pt = p_success(mins, F['h50_trend'], slope)
            row['p_frontier_trend'] = pt
            row['fits_h50'] = 1 if mins <= F['h50_measured'] else 0
            row['fits_h80'] = 1 if mins <= F['h80_measured'] else 0
            for q, base in (('50', fr['p50_minutes']), ('80', fr['p80_minutes'])):
                if mins > base:
                    row['fit_date_h' + q] = (meas_date + datetime.timedelta(days=doubling * math.log2(mins / base))).isoformat()
        if ts is not None:
            wk = ts * WEEK_HOURS * 60.0
            if wk > 0:
                row['p_week_frontier'] = p_success(wk, F['h50_measured'], slope)
                row['fits_h50_week'] = 1 if wk <= F['h50_measured'] else 0
                if wk > fr['p50_minutes']:
                    row['fit_date_h50_week'] = (meas_date + datetime.timedelta(days=doubling * math.log2(wk / fr['p50_minutes']))).isoformat()
                if wk > fr['p80_minutes']:
                    row['fit_date_h80_week'] = (meas_date + datetime.timedelta(days=doubling * math.log2(wk / fr['p80_minutes']))).isoformat()
        rows.append(row)

    cols = [
        C.col('task_id', 'int', nullable=False), C.col('soc', 'string', nullable=False), C.col('onet_soc', 'string', nullable=False),
        C.col('physical', 'bool', desc='1 when the task is physical (exposure_task.physical)'),
        C.col('agent_feasible', 'bool', desc='1 when the task is not physical, so a software agent could in principle do it'),
        C.col('time_share', 'float', unit='share 0-1', desc='share of the occupation\'s working time (Anthropic estimate)'),
        C.col('freq_per_year', 'float', unit='occurrences/year', desc='from O*NET frequency ratings (assumption task_freq_per_year)'),
        C.col('hours_per_year', 'float', unit='hours', desc='time_share x annual_hours'), C.col('hours_per_week', 'float', unit='hours', desc='time_share x 40'),
        C.col('hours_per_occurrence', 'float', unit='hours', desc='human time for one occurrence of the task: hours_per_year / freq_per_year, floored at one minute'),
        C.col('hours_basis', 'string', desc='time_share/frequency, occupation median (task has no frequency rating) or none', nullable=False),
        C.col('hours_aei', 'float', unit='hours', desc='Claude\'s estimate of human time for the pieces of this task people bring to it (aei_task, November 2025 and February 2026)'),
        C.col('wage_hourly', 'float', unit='USD/hour', desc='national median hourly wage of the occupation, OEWS May 2025 (default; substitute local)'),
        C.col('human_cost', 'float', unit='USD', desc='wage_hourly x hours_per_occurrence'),
        C.col('tokens', 'float', unit='tokens', desc='estimated total tokens for an agent to do one occurrence: 10^a x minutes^b'),
        C.col('cost_frontier', 'float', unit='USD', desc='one attempt at the frontier tier price'), C.col('cost_mid', 'float', unit='USD'), C.col('cost_cheap', 'float', unit='USD'),
        C.col('p_frontier', 'float', unit='probability 0-1', desc='probability the frontier agent completes one occurrence, at the measured horizon'),
        C.col('p_mid', 'float', unit='probability 0-1'), C.col('p_cheap', 'float', unit='probability 0-1'),
        C.col('p_frontier_trend', 'float', unit='probability 0-1', desc='the same at the horizon extrapolated to today (assumption)'),
        C.col('rework_frontier', 'float', unit='ratio', desc='(1-p)/p'), C.col('rework_mid', 'float', unit='ratio'), C.col('rework_cheap', 'float', unit='ratio'),
        C.col('eff_cost_frontier', 'float', unit='USD', desc='cost x (1 + rework): expected cost per completed occurrence'), C.col('eff_cost_mid', 'float', unit='USD'), C.col('eff_cost_cheap', 'float', unit='USD'),
        C.col('cost_ratio_frontier', 'float', unit='ratio', desc='human_cost / eff_cost_frontier: how many times cheaper the agent is; above 1 the agent is cheaper'),
        C.col('cost_ratio_mid', 'float', unit='ratio'), C.col('cost_ratio_cheap', 'float', unit='ratio'),
        C.col('fits_h50', 'bool', desc='1 when one occurrence is within the measured 50% horizon of the frontier'),
        C.col('fits_h80', 'bool', desc='1 when within the measured 80% horizon'),
        C.col('fit_date_h50', 'date', desc='when the 50% horizon reaches one occurrence, counting from the last measured horizon at the published doubling time; empty when it already fits; a date before today is trend, not measurement'),
        C.col('fit_date_h80', 'date'),
        C.col('p_week_frontier', 'float', unit='probability 0-1', desc='probability of completing a whole week of this task (hours_per_week) as one unbroken unit'),
        C.col('fits_h50_week', 'bool', desc='1 when a week of the task is within the measured 50% horizon'),
        C.col('fit_date_h50_week', 'date', desc='when the 50% horizon reaches a week of the task on the same trend; empty when the measured horizon already covers it'),
        C.col('fit_date_h80_week', 'date'),
    ]
    src = 'Derived by this project: O*NET 31.0 task frequency, Anthropic task time shares, OEWS May 2025 wages, METR horizons and run tokens, OpenRouter prices (params.json lists every input)'
    C.stage_csv('cost_test_task', cols, rows, ['task_id'], src, today.isoformat(),
        'The cost test for every task: human time and cost, agent tokens and cost at three price tiers, success probability, rework, and whether and when the task fits the horizon', soc_col='soc', fmt_nd=6,
        notes='AI cost per task = tokens x blended price x (1 + rework); human cost = hourly wage x task hours. Physical tasks carry the same arithmetic but agent_feasible = 0. Token use and success curves are measured on software tasks and applied to all non-physical work (horizon_domain_factor). Every constant is in params.json.')

    occ = collections.defaultdict(list)
    for r in rows:
        if r['time_share'] is not None and r['onet_soc'].endswith('.00'):
            occ[r['soc']].append(r)
    detail = collections.defaultdict(list)
    for r in rows:
        if r['time_share'] is not None:
            detail[r['soc']].append(r)
    orows = []
    for soc in sorted(detail):
        rs = occ.get(soc) or detail[soc]
        n_onet = len(set(r['onet_soc'] for r in rs))
        tot = sum(r['time_share'] for r in rs)
        if tot <= 0:
            continue
        dig = [r for r in rs if r['agent_feasible'] == 1]
        dshare = sum(r['time_share'] for r in dig) / tot
        row = {'soc': soc, 'n_tasks': len(rs), 'n_onet': n_onet, 'digital_time_share': dshare, 'wage_hourly': rs[0]['wage_hourly']}

        def wmean(key, pool):
            num = sum(r['time_share'] * r[key] for r in pool if r.get(key) is not None)
            den = sum(r['time_share'] for r in pool if r.get(key) is not None)
            return num / den if den > 0 else None

        w = row['wage_hourly']
        for name in ('frontier', 'mid', 'cheap'):
            num = sum(r['time_share'] * r['eff_cost_' + name] / r['hours_per_occurrence'] for r in dig if r.get('eff_cost_' + name) and r.get('hours_per_occurrence'))
            den = sum(r['time_share'] for r in dig if r.get('eff_cost_' + name) and r.get('hours_per_occurrence'))
            ch = num / den if den > 0 else None
            row['ai_cost_per_hour_' + name] = ch
            row['cost_ratio_' + name] = (w / ch) if (w and ch) else None
            row['p_occurrence_' + name] = wmean('p_' + name, dig)
        row['p_occurrence_frontier_trend'] = wmean('p_frontier_trend', dig)
        row['time_share_fits_h50'] = sum(r['time_share'] for r in dig if r.get('fits_h50') == 1) / tot
        row['time_share_fits_h80'] = sum(r['time_share'] for r in dig if r.get('fits_h80') == 1) / tot
        for span, hours in SPANS:
            mins = hours * 60.0 * dshare
            if mins > 0:
                row['p_%s_frontier' % span] = p_success(mins, F['h50_measured'], slope)
                row['p_%s_frontier_trend' % span] = p_success(mins, F['h50_trend'], slope)
                for q, base in (('50', fr['p50_minutes']), ('80', fr['p80_minutes'])):
                    if mins > base:
                        row['fit_date_h%s_%s' % (q, span)] = (meas_date + datetime.timedelta(days=doubling * math.log2(mins / base))).isoformat()
        orows.append(row)
    ocols = [
        C.col('soc', 'string', nullable=False), C.col('n_tasks', 'int', nullable=False), C.col('n_onet', 'int', desc='O*NET-SOC codes pooled (the .00 code when it has tasks)', nullable=False),
        C.col('digital_time_share', 'float', unit='share 0-1', desc='share of working time on tasks that are not physical'),
        C.col('wage_hourly', 'float', unit='USD/hour', desc='national median hourly wage (default; substitute local)'),
    ]
    for name in ('frontier', 'mid', 'cheap'):
        ocols += [
            C.col('ai_cost_per_hour_' + name, 'float', unit='USD per human-hour of work', desc='expected agent cost, including rework, to do one human-hour of the occupation\'s non-physical work at the %s tier' % name),
            C.col('cost_ratio_' + name, 'float', unit='ratio', desc='wage_hourly / ai_cost_per_hour_%s' % name),
            C.col('p_occurrence_' + name, 'float', unit='probability 0-1', desc='time-weighted mean probability of completing one task occurrence'),
        ]
    ocols += [
        C.col('p_occurrence_frontier_trend', 'float', unit='probability 0-1'),
        C.col('time_share_fits_h50', 'float', unit='share 0-1', desc='share of all working time on non-physical tasks whose single occurrence fits the measured 50% horizon'),
        C.col('time_share_fits_h80', 'float', unit='share 0-1'),
    ]
    for span, hours in SPANS:
        ocols += [
            C.col('p_%s_frontier' % span, 'float', unit='probability 0-1', desc='probability the frontier agent completes the non-physical work of one %s (%.0f hours x digital_time_share) as a single unbroken unit, at the measured horizon' % (span, hours)),
            C.col('p_%s_frontier_trend' % span, 'float', unit='probability 0-1', desc='the same at the horizon extrapolated to today'),
            C.col('fit_date_h50_%s' % span, 'date', desc='when the 50%% horizon reaches that span, counting from the last measured horizon at the published doubling time; empty when the measured horizon already covers it; a date before today means the trend has passed it but no measurement since confirms it'),
            C.col('fit_date_h80_%s' % span, 'date'),
        ]
    C.stage_csv('cost_test_occ', ocols, orows, ['soc'], src, today.isoformat(),
        'The cost test rolled up to the occupation: how much of the job is non-physical, what an agent costs per hour of it against the wage, and the odds and dates of an agent carrying a day, a week or a month of it end to end', soc_col='soc', fmt_nd=6,
        notes='Rolled up over the .00 O*NET-SOC code when it has tasks, else over the detail codes. The day, week and month spans treat the non-physical work of that period as one task, which is the end-to-end reading of the horizon.')

    C.log('output share', round(s_out, 4), 'from', n_share, 'models; tokens/hour', round(tok_per_hour), 'tiers', {k: (v['model_id'], round(v['blended_per_mtok'], 4), round(v['h50_measured'] or 0), round(v['h50_trend'])) for k, v in T.items()})


if __name__ == '__main__':
    main()
