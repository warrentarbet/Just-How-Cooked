import collections
import csv
import datetime
import io
import json
import math
import os
import re
import sys
import tarfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

import numpy as np

csv.field_size_limit(1 << 30)
M = 1e6
DIRECT = ('openai', 'anthropic', 'gemini', 'xai', 'deepseek', 'mistral')
ORG_PREFIX = re.compile(r'^[^:]{2,40}:\s+')
DATE_SUFFIX = re.compile(r'[-_@]?(20\d{2}[-_]?\d{2}[-_]?\d{2}|20\d{6}|\d{4}$)')
EFFORT = re.compile(r'[_\s\-]+(none|minimal|low|medium|high|xhigh|max|unknown|\d+k)$', re.I)


def mkey(name):
    s = str(name or '')
    s = ORG_PREFIX.sub('', s)
    if '/' in s:
        s = s.split('/', 1)[1]
    s = re.sub(r'\[[^\]]*\]', ' ', s)
    s = re.sub(r'\([^)]*\)', ' ', s)
    s = s.split(':')[0]
    s = EFFORT.sub('', s.strip())
    s = re.sub(r'[-_](20\d{2}[-_]\d{2}[-_]\d{2}|20\d{6})', '', s)
    s = re.sub(r'(preview|latest|instruct|turbo)$', '', s.strip(), flags=re.I)
    s = re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()
    return s


def day(ts):
    return datetime.datetime.utcfromtimestamp(ts).strftime('%Y-%m-%d')


def zrows(z, name):
    with z.open(name) as fh:
        return list(csv.DictReader(io.TextIOWrapper(fh, encoding='utf-8-sig', errors='replace')))


def prices():
    p = C.fetch('openrouter', 'https://openrouter.ai/api/v1/models', name='models.json', refresh=True)
    with open(p, encoding='utf-8') as f:
        data = json.load(f)['data']
    rows = []
    for m in data:
        pr = m.get('pricing') or {}
        i = C.fnum(pr.get('prompt'))
        o = C.fnum(pr.get('completion'))
        if i is None or o is None or i < 0 or o < 0:
            continue
        arch = m.get('architecture') or {}
        mid = m['id']
        variant = mid.split(':', 1)[1] if ':' in mid else ''
        rows.append({
            'model_id': mid, 'name': C.norm_text(m.get('name')), 'key': mkey(m.get('name') or mid), 'org': mid.split('/')[0], 'variant': variant,
            'created': day(m['created']) if m.get('created') else '', 'input_per_mtok': i * M, 'output_per_mtok': o * M,
            'cache_read_per_mtok': (C.fnum(pr.get('input_cache_read')) or 0) * M if pr.get('input_cache_read') is not None else None,
            'blended_3to1_per_mtok': (3 * i + o) / 4 * M, 'context_length': m.get('context_length'),
            'max_completion_tokens': (m.get('top_provider') or {}).get('max_completion_tokens'),
            'text_out': 1 if 'text' in (arch.get('output_modalities') or []) else 0,
            'image_in': 1 if 'image' in (arch.get('input_modalities') or []) else 0,
            'tools': 1 if 'tools' in (m.get('supported_parameters') or []) else 0,
            'is_free': 1 if (i == 0 and o == 0) else 0,
        })
    C.stage_csv('model_prices', [
        C.col('model_id', 'string', desc='OpenRouter model id, org/model with an optional :variant', nullable=False),
        C.col('name', 'string'), C.col('key', 'string', desc='normalized model name used to join capability and reliability tables', nullable=False),
        C.col('org', 'string', nullable=False), C.col('variant', 'string', desc='empty, or batch, free, thinking and so on'),
        C.col('created', 'date', desc='date OpenRouter listed the model'),
        C.col('input_per_mtok', 'float', unit='USD per million tokens', nullable=False), C.col('output_per_mtok', 'float', unit='USD per million tokens', nullable=False),
        C.col('cache_read_per_mtok', 'float', unit='USD per million tokens', desc='price of cached input tokens'),
        C.col('blended_3to1_per_mtok', 'float', unit='USD per million tokens', desc='derived: three parts input to one part output'),
        C.col('context_length', 'int', unit='tokens'), C.col('max_completion_tokens', 'int', unit='tokens'),
        C.col('text_out', 'bool', nullable=False), C.col('image_in', 'bool', nullable=False), C.col('tools', 'bool', desc='1 when tool calling is supported', nullable=False),
        C.col('is_free', 'bool', nullable=False),
    ], rows, ['model_id'], 'OpenRouter Models API (https://openrouter.ai/api/v1/models)', C.today(),
        'List price per token today for every model OpenRouter routes', fmt_nd=6,
        notes='Prices are the list price of the default route at fetch time; providers can differ. Refresh daily.')
    C.register_source('openrouter', name='OpenRouter Models API', url='https://openrouter.ai/api/v1/models',
        gives='Input, output and cached-input price per token, context window, modalities and listing date for every routed model',
        license='Public API, no key; factual price list', vintage='live at fetch', cadence='daily', status='live', files=['models.json'], tables=['model_prices', 'model_tiers'])

    p = C.fetch('litellm', 'https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json', refresh=True)

    def reduce(path, snap):
        with open(path, encoding='utf-8') as f:
            j = json.load(f)
        out = []
        for k, v in j.items():
            if not isinstance(v, dict) or v.get('litellm_provider') not in DIRECT:
                continue
            if v.get('mode') not in ('chat', 'responses', 'completion'):
                continue
            i = C.fnum(v.get('input_cost_per_token'))
            o = C.fnum(v.get('output_cost_per_token'))
            if i is None or o is None or (i == 0 and o == 0):
                continue
            out.append({'snapshot': snap, 'model': k, 'key': mkey(k), 'provider': v['litellm_provider'], 'input_per_mtok': i * M, 'output_per_mtok': o * M,
                        'cache_read_per_mtok': C.fnum(v.get('cache_read_input_token_cost')) * M if v.get('cache_read_input_token_cost') is not None else None,
                        'blended_3to1_per_mtok': (3 * i + o) / 4 * M, 'max_input_tokens': v.get('max_input_tokens'), 'max_output_tokens': v.get('max_output_tokens')})
        return out

    with open(p, encoding='utf-8') as f:
        full = json.load(f)
    lrows = []
    for k, v in full.items():
        if not isinstance(v, dict) or v.get('mode') not in ('chat', 'responses', 'completion'):
            continue
        i = C.fnum(v.get('input_cost_per_token'))
        o = C.fnum(v.get('output_cost_per_token'))
        if i is None or o is None:
            continue
        lrows.append({'model': k, 'key': mkey(k), 'provider': v.get('litellm_provider') or '', 'mode': v['mode'], 'input_per_mtok': i * M, 'output_per_mtok': o * M,
                      'cache_read_per_mtok': C.fnum(v.get('cache_read_input_token_cost')) * M if v.get('cache_read_input_token_cost') is not None else None,
                      'max_input_tokens': v.get('max_input_tokens') if isinstance(v.get('max_input_tokens'), int) else None,
                      'max_output_tokens': v.get('max_output_tokens') if isinstance(v.get('max_output_tokens'), int) else None,
                      'tools': 1 if v.get('supports_function_calling') else 0, 'vision': 1 if v.get('supports_vision') else 0, 'reasoning': 1 if v.get('supports_reasoning') else 0})
    C.stage_csv('litellm_prices', [
        C.col('model', 'string', desc='LiteLLM model key, usually provider/model as each provider names it', nullable=False),
        C.col('key', 'string', desc='normalized model name', nullable=False), C.col('provider', 'string', desc='the API the price applies to: openai, anthropic, bedrock, azure, vertex_ai and so on'),
        C.col('mode', 'string', desc='chat, responses or completion', nullable=False),
        C.col('input_per_mtok', 'float', unit='USD per million tokens', nullable=False), C.col('output_per_mtok', 'float', unit='USD per million tokens', nullable=False),
        C.col('cache_read_per_mtok', 'float', unit='USD per million tokens'),
        C.col('max_input_tokens', 'int', unit='tokens'), C.col('max_output_tokens', 'int', unit='tokens'),
        C.col('tools', 'bool', nullable=False), C.col('vision', 'bool', nullable=False), C.col('reasoning', 'bool', nullable=False),
    ], lrows, ['model'], 'LiteLLM model_prices_and_context_window.json (github.com/BerriAI/litellm), main branch at fetch', C.today(),
        'Per-token price today for every text model in the LiteLLM map, by provider: the same model through OpenAI, Azure, Bedrock or Vertex can be priced differently', fmt_nd=6,
        notes='A second price source beside OpenRouter. Text modes only; image, audio, embedding and rerank entries are left out.')

    hist = []
    commits = litellm_commits()
    for c in commits:
        name = 'prices_%s.json' % c['until']
        ex = C.src_path('litellm', 'extract_%s.json' % c['until'])
        if not os.path.exists(ex):
            fp = C.fetch('litellm', 'https://raw.githubusercontent.com/BerriAI/litellm/%s/model_prices_and_context_window.json' % c['sha'], name=name)
            C.save_json(ex, reduce(fp, c['date'][:10]), indent=None)
            os.remove(fp)
        with open(ex, encoding='utf-8') as f:
            hist += json.load(f)
    cur = reduce(p, C.today())
    hist += cur
    seen = {}
    for r in hist:
        seen[(r['snapshot'], r['model'])] = r
    hist = list(seen.values())
    hcols = [
        C.col('snapshot', 'date', desc='date of the price-map commit read', nullable=False),
        C.col('model', 'string', desc='LiteLLM model key as the provider names it', nullable=False),
        C.col('key', 'string', desc='normalized model name', nullable=False), C.col('provider', 'string', nullable=False),
        C.col('input_per_mtok', 'float', unit='USD per million tokens', nullable=False), C.col('output_per_mtok', 'float', unit='USD per million tokens', nullable=False),
        C.col('cache_read_per_mtok', 'float', unit='USD per million tokens'), C.col('blended_3to1_per_mtok', 'float', unit='USD per million tokens'),
        C.col('max_input_tokens', 'int', unit='tokens'), C.col('max_output_tokens', 'int', unit='tokens'),
    ]
    C.stage_csv('model_price_history', hcols, hist, ['snapshot', 'model'], 'LiteLLM model_prices_and_context_window.json at quarterly commits 2023-09 to 2026-09 and today (github.com/BerriAI/litellm)', C.today(),
        'Per-token list prices of first-party models (OpenAI, Anthropic, Google, xAI, DeepSeek, Mistral) at quarter ends since 2023: the price series behind "it keeps getting cheaper"', fmt_nd=6,
        notes='A model appears from the first snapshot that lists it; a price change shows as a different value in a later snapshot. Journal the live table from model_prices going forward.')
    C.register_source('litellm', name='LiteLLM price map', url='https://github.com/BerriAI/litellm/blob/main/model_prices_and_context_window.json',
        gives='Per-token input, output and cache prices and context limits for about 7,200 model entries across providers; quarterly history read from git',
        license='MIT (repository)', vintage='live at fetch; history from commits at quarter ends since 2023-09', cadence='daily for current; history is append-only', status='live',
        files=['model_prices_and_context_window.json', 'history_commits.json'], tables=['litellm_prices', 'model_price_history'],
        note='History uses 13 GitHub API calls to find one commit per quarter (unauthenticated limit 60 an hour per address); the commit list is cached in history_commits.json and old snapshots are reduced to extract_*.json.')
    return rows


GH = {'Accept': 'application/vnd.github+json'}


def quarter_ends():
    out = []
    y, q = 2023, 3
    today = datetime.date.today()
    while True:
        m = q * 3
        d = datetime.date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1) - datetime.timedelta(days=1)
        if d >= today:
            break
        out.append(d.isoformat())
        q += 1
        if q == 5:
            y, q = y + 1, 1
    return out


def litellm_commits():
    hp = C.src_path('litellm', 'history_commits.json')
    have = []
    if os.path.exists(hp):
        with open(hp, encoding='utf-8') as f:
            have = json.load(f)
    done = set(c['until'] for c in have)
    today = datetime.date.today().isoformat()
    for d in quarter_ends():
        if d in done or d > today or os.environ.get('OCC_OFFLINE') == '1':
            continue
        r = C.http_get('https://api.github.com/repos/BerriAI/litellm/commits?path=model_prices_and_context_window.json&until=%sT23:59:59Z&per_page=1' % d, headers=GH)
        if r.status_code != 200:
            C.log('GitHub API', r.status_code, 'listing litellm commits; keeping the cached list')
            break
        j = r.json()
        if j:
            have.append({'until': d, 'sha': j[0]['sha'], 'date': j[0]['commit']['committer']['date']})
    have.sort(key=lambda c: c['until'])
    C.save_json(hp, have)
    return have


def vectara_commits():
    cp = C.src_path('vectara', 'commits.json')
    have = []
    if os.path.exists(cp):
        with open(cp, encoding='utf-8') as f:
            have = json.load(f)
    if os.environ.get('OCC_OFFLINE') == '1':
        return have
    known = set(c['sha'] for c in have)
    page = 1
    while page <= 6:
        r = C.http_get('https://api.github.com/repos/vectara/hallucination-leaderboard/commits?path=README.md&per_page=100&page=%d' % page, headers=GH)
        if r.status_code != 200:
            C.log('GitHub API', r.status_code, 'listing vectara commits; keeping the cached list')
            break
        j = r.json()
        new = [c for c in j if c['sha'] not in known]
        have += [{'sha': c['sha'], 'date': c['commit']['committer']['date']} for c in new]
        if len(new) < len(j) or len(j) < 100:
            break
        page += 1
    have.sort(key=lambda c: c['date'], reverse=True)
    C.save_json(cp, have)
    return have


TABLE_ROW = re.compile(r'^\|([^|]+)\|\s*([\d.]+)\s*%\s*\|\s*([\d.]+)\s*%\s*\|\s*([\d.]+)\s*%\s*\|\s*([\d.]+)\s*\|')


def parse_vectara(text):
    m = re.search(r'Last updated on ([A-Za-z]+ \d{1,2}(?:st|nd|rd|th)?,? \d{4})', text)
    updated = ''
    if m:
        s = re.sub(r'(st|nd|rd|th),', ',', m.group(1)).replace(',', '')
        try:
            updated = datetime.datetime.strptime(s, '%B %d %Y').strftime('%Y-%m-%d')
        except ValueError:
            updated = ''
    hhem = ''
    mm = re.search(r'HHEM[- ]?(\d\.\d)', text)
    if mm:
        hhem = mm.group(1)
    rows = []
    for line in text.splitlines():
        t = TABLE_ROW.match(line.strip())
        if t:
            rows.append({'model': C.norm_text(t.group(1)), 'hallucination_rate': float(t.group(2)), 'factual_consistency_rate': float(t.group(3)),
                         'answer_rate': float(t.group(4)), 'avg_summary_words': float(t.group(5))})
    return updated, hhem, rows


def vectara():
    p = C.fetch('vectara', 'https://raw.githubusercontent.com/vectara/hallucination-leaderboard/main/README.md', refresh=True)
    with open(p, encoding='utf-8') as f:
        updated, hhem, rows = parse_vectara(f.read())
    if len(rows) < 30:
        raise SystemExit('Vectara table parse found only %d rows' % len(rows))
    for i, r in enumerate(rows):
        r['key'] = mkey(r['model'])
        r['rank'] = i + 1
        r['org'] = r['model'].split('/')[0] if '/' in r['model'] else ''
    C.stage_csv('halluc_vectara', [
        C.col('model', 'string', nullable=False), C.col('key', 'string', desc='normalized model name', nullable=False), C.col('org', 'string'),
        C.col('rank', 'int', desc='1 is the lowest hallucination rate', nullable=False),
        C.col('hallucination_rate', 'float', unit='percent 0-100', desc='summaries with at least one unsupported claim, judged by Vectara HHEM', nullable=False),
        C.col('factual_consistency_rate', 'float', unit='percent 0-100'), C.col('answer_rate', 'float', unit='percent 0-100', desc='share of documents the model agreed to summarize'),
        C.col('avg_summary_words', 'float', unit='words'),
    ], rows, ['model'], 'Vectara Hallucination Leaderboard (github.com/vectara/hallucination-leaderboard), updated ' + updated, updated,
        'Hallucination rate by model on a fixed document-summarization test', notes='A grounded summarization task: it is a floor for error in agentic work, not an estimate of it. Lower is better; reasoning-heavy frontier models often score worse here than small models.')

    hist = []
    commits = vectara_commits()
    if commits:
        pick = {}
        for c in commits:
            d = c['date'][:10]
            q = d[:4] + '-Q' + str((int(d[5:7]) - 1) // 3 + 1)
            if q not in pick or d > pick[q]['date'][:10]:
                pick[q] = c
        for q in sorted(pick):
            c = pick[q]
            name = 'README_%s.md' % c['date'][:10]
            fp = C.fetch('vectara', 'https://raw.githubusercontent.com/vectara/hallucination-leaderboard/%s/README.md' % c['sha'], name=name, quiet=True)
            with open(fp, encoding='utf-8', errors='replace') as f:
                u, h, rs = parse_vectara(f.read())
            snap = u or c['date'][:10]
            for i, r in enumerate(rs):
                hist.append({'snapshot': snap, 'model': r['model'], 'key': mkey(r['model']), 'hallucination_rate': r['hallucination_rate'], 'answer_rate': r['answer_rate'], 'rank': i + 1, 'n_models': len(rs), 'hhem': h})
    seen = {}
    for r in hist:
        seen[(r['snapshot'], r['model'])] = r
    hist = list(seen.values())
    C.stage_csv('halluc_vectara_history', [
        C.col('snapshot', 'date', desc='leaderboard date', nullable=False), C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False),
        C.col('hallucination_rate', 'float', unit='percent 0-100', nullable=False), C.col('answer_rate', 'float', unit='percent 0-100'),
        C.col('rank', 'int', nullable=False), C.col('n_models', 'int', nullable=False), C.col('hhem', 'string', desc='version of the HHEM judge named in that README, where stated'),
    ], hist, ['snapshot', 'model'], 'Vectara Hallucination Leaderboard, last README of each quarter since 2023-Q4 read from git history', updated,
        'The leaderboard at the end of each quarter since November 2023',
        notes='Vectara changed the judge model and, in 2025, the document set; rates are comparable within an era, not across the whole series. Compare ranks, or the best rate per snapshot, with that in mind.')
    C.register_source('vectara', name='Vectara Hallucination Leaderboard', url='https://github.com/vectara/hallucination-leaderboard',
        gives='Hallucination rate, factual consistency, answer rate and summary length for about 120 models; quarterly history from git',
        license='Apache-2.0', vintage='updated ' + updated, cadence='monthly; the README changes a few times a month', status='live', files=['README.md', 'commits.json'],
        tables=['halluc_vectara', 'halluc_vectara_history'],
        note='The repository is 540 MB of images, so only README.md is fetched, at one commit per quarter (3 GitHub API calls to list commits, cached).')
    return rows


def logistic(x, y, w, l2=0.1):
    X = np.column_stack([np.ones(len(x)), x])
    b = np.zeros(2)
    for _ in range(100):
        z = X @ b
        p = 1.0 / (1.0 + np.exp(-z))
        g = X.T @ (w * (y - p)) - l2 * np.array([0.0, b[1]])
        H = -(X.T * (w * p * (1 - p))) @ X - l2 * np.diag([0.0, 1.0])
        try:
            step = np.linalg.solve(H, g)
        except np.linalg.LinAlgError:
            break
        b = b - step
        if np.abs(step).max() < 1e-8:
            break
    return b


def metr():
    import yaml
    for f in ('benchmark_results_1_1.yaml', 'benchmark_results_1_0.yaml', 'task_results_1_1.yaml'):
        C.fetch('metr', 'https://metr.org/assets/' + f, refresh=(f != 'task_results_1_1.yaml'))
    tp = C.fetch('metr', 'https://codeload.github.com/METR/eval-analysis-public/tar.gz/refs/heads/main', name='repo.tar.gz')
    rows = []
    trend = {}
    for ver, f in (('1.1', 'benchmark_results_1_1.yaml'), ('1.0', 'benchmark_results_1_0.yaml')):
        with open(C.src_path('metr', f), encoding='utf-8') as fh:
            b = yaml.safe_load(fh)
        trend[ver] = b.get('doubling_time_in_days')
        for k, v in b['results'].items():
            mt = v['metrics']
            p50 = mt['p50_horizon_length']
            p80 = mt.get('p80_horizon_length') or {}
            rows.append({'version': ver, 'model': k, 'key': mkey(re.sub(r'_inspect$', '', k).replace('_', ' ')), 'release_date': str(v.get('release_date')),
                         'p50_minutes': p50['estimate'], 'p50_ci_low': p50.get('ci_low'), 'p50_ci_high': p50.get('ci_high'),
                         'p80_minutes': p80.get('estimate'), 'p80_ci_low': p80.get('ci_low'), 'p80_ci_high': p80.get('ci_high'),
                         'average_score': (mt.get('average_score') or {}).get('estimate'), 'is_sota': 1 if mt.get('is_sota') else 0})
    C.stage_csv('metr_horizons', [
        C.col('version', 'string', desc='METR time-horizon suite version: 1.1 (current) or 1.0 (March 2025 paper)', nullable=False),
        C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False), C.col('release_date', 'date', nullable=False),
        C.col('p50_minutes', 'float', unit='minutes of human expert time', desc='task length the model completes with 50% probability', nullable=False),
        C.col('p50_ci_low', 'float', unit='minutes'), C.col('p50_ci_high', 'float', unit='minutes'),
        C.col('p80_minutes', 'float', unit='minutes', desc='task length completed with 80% probability'),
        C.col('p80_ci_low', 'float', unit='minutes'), C.col('p80_ci_high', 'float', unit='minutes'),
        C.col('average_score', 'float', unit='share 0-1'), C.col('is_sota', 'bool', desc='1 when the model set a new record at release', nullable=False),
    ], rows, ['version', 'model'], 'METR, Task-Completion Time Horizons of Frontier AI Models (metr.org/assets/benchmark_results_1_1.yaml and 1_0.yaml)', '2026-09-08',
        'Measured autonomous task-length horizons by model: how long a task, in human expert time, an agent finishes on its own', fmt_nd=4,
        notes='METR froze the page on 2026-09-08 ("no longer actively updated"); the last model measured is Claude Mythos Preview, released 2026-04-07. Tasks are software, machine-learning and cybersecurity work. METR reports that its suite stops giving reliable measurements for the newest models (GPT-5.6 Sol, June 2026: about 11 hours under the standard method, not considered robust).')

    v11 = [r for r in rows if r['version'] == '1.1']

    def fit(points):
        x = np.array([(datetime.date.fromisoformat(r['release_date']) - datetime.date(2020, 1, 1)).days for r in points], dtype=float)
        y = np.log2([r['p50_minutes'] for r in points])
        slope, icpt = np.polyfit(x, y, 1)
        res = y - (slope * x + icpt)
        n = len(x)
        se = math.sqrt((res ** 2).sum() / (n - 2) / ((x - x.mean()) ** 2).sum()) if n > 2 else float('nan')
        return {'doubling_days': 1.0 / slope, 'doubling_days_low': 1.0 / (slope + 1.96 * se), 'doubling_days_high': 1.0 / (slope - 1.96 * se) if slope - 1.96 * se > 0 else None,
                'n_models': n, 'r2': float(1 - (res ** 2).sum() / ((y - y.mean()) ** 2).sum())}

    sota = [r for r in v11 if r['is_sota']]
    fits = {
        'sota_all_time': fit(sota),
        'sota_from_2023': fit([r for r in sota if r['release_date'] >= '2023-01-01']),
        'sota_from_2024': fit([r for r in sota if r['release_date'] >= '2024-01-01']),
        'all_models_from_2023': fit([r for r in v11 if r['release_date'] >= '2023-01-01']),
    }
    best = max(v11, key=lambda r: r['p50_minutes'])

    tar = tarfile.open(tp)
    member = [m for m in tar.getmembers() if m.name.endswith('reports/time-horizon-1-1/data/raw/runs.jsonl')][0]
    runs = [json.loads(l) for l in io.TextIOWrapper(tar.extractfile(member), encoding='utf-8')]
    tar.close()
    by = collections.defaultdict(list)
    for r in runs:
        if r.get('alias') and r['alias'] != 'human' and r.get('human_minutes') and r['human_minutes'] > 0:
            by[r['alias']].append(r)
    pub = {r['key']: r for r in v11}
    frows = []
    for alias, rs in by.items():
        x = np.log2([r['human_minutes'] for r in rs])
        y = np.array([float(r['score_binarized']) for r in rs])
        w = np.array([r.get('invsqrt_task_weight') or 1.0 for r in rs], dtype=float)
        w = w / w.sum() * len(rs)
        b = logistic(x, y, w)
        if b[1] >= 0:
            continue
        p50 = 2 ** (-b[0] / b[1])
        p80 = 2 ** ((math.log(0.8 / 0.2) - b[0]) / b[1])
        k = mkey(re.sub(r'\(.*?\)', '', alias))
        pr = pub.get(k)
        frows.append({'model': alias, 'key': k, 'n_runs': len(rs), 'n_tasks': len(set(r['task_id'] for r in rs)), 'intercept': float(b[0]), 'slope_per_doubling': float(b[1]),
                      'p50_minutes_fit': float(p50), 'p80_minutes_fit': float(p80), 'p50_minutes_published': pr['p50_minutes'] if pr else None,
                      'success_rate': float(y.mean())})
    C.stage_csv('metr_fits', [
        C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False),
        C.col('n_runs', 'int', nullable=False), C.col('n_tasks', 'int', nullable=False),
        C.col('intercept', 'float', desc='logistic intercept: logit(success) = intercept + slope * log2(human minutes)', nullable=False),
        C.col('slope_per_doubling', 'float', unit='logit per doubling of task length', desc='how fast success falls as tasks get longer', nullable=False),
        C.col('p50_minutes_fit', 'float', unit='minutes', desc='50% horizon from this refit'),
        C.col('p80_minutes_fit', 'float', unit='minutes'),
        C.col('p50_minutes_published', 'float', unit='minutes', desc='METR published value for the same model, to check the refit'),
        C.col('success_rate', 'float', unit='share 0-1'),
    ], frows, ['model'], 'Refit by this project from METR raw runs (github.com/METR/eval-analysis-public, reports/time-horizon-1-1/data/raw/runs.jsonl, 24,008 runs)', '2026-03-06',
        'Success-versus-task-length curves refit from METR raw runs: the slope gives the probability an agent finishes a task of any length, which is the rework term of the cost test', fmt_nd=5,
        notes='Weighted logistic regression of success on log2(human minutes), weights invsqrt_task_weight, ridge 0.1 on the slope, as in the METR paper. The raw file stops at models released by February 2026.')

    recent = sorted(frows, key=lambda r: -(r['p50_minutes_published'] or r['p50_minutes_fit']))[:6]
    slope_med = float(np.median([r['slope_per_doubling'] for r in recent]))
    names = set(r['model'] for r in recent)
    tok = [r for a in names for r in by[a] if r.get('tokens_count') and r['tokens_count'] > 0]
    x = np.log10([r['human_minutes'] for r in tok])
    y = np.log10([r['tokens_count'] for r in tok])
    tb, ta = np.polyfit(x, y, 1)
    resid = y - (ta + tb * x)
    long_ = [r for r in tok if r['human_minutes'] >= 1.0]
    xl = np.log10([r['human_minutes'] for r in long_])
    yl = np.log10([r['tokens_count'] for r in long_])
    tbl, tal = np.polyfit(xl, yl, 1)
    bins = collections.defaultdict(list)
    for r in tok:
        bins[math.floor(math.log2(r['human_minutes']))].append(r)
    brow = []
    for k in sorted(bins):
        v = bins[k]
        t = np.array([r['tokens_count'] for r in v])
        brow.append({'log2_minutes': k, 'minutes_low': 2.0 ** k, 'minutes_high': 2.0 ** (k + 1), 'n_runs': len(v), 'success_rate': float(np.mean([r['score_binarized'] for r in v])),
                     'tokens_p25': float(np.percentile(t, 25)), 'tokens_median': float(np.median(t)), 'tokens_p75': float(np.percentile(t, 75)),
                     'tokens_per_minute_median': float(np.median([r['tokens_count'] / r['human_minutes'] for r in v])),
                     'human_cost_median': float(np.median([r['human_cost'] for r in v if r.get('human_cost') is not None]))})
    C.stage_csv('metr_token_bins', [
        C.col('log2_minutes', 'int', desc='task length bin: floor(log2(human minutes))', nullable=False),
        C.col('minutes_low', 'float', unit='minutes', nullable=False), C.col('minutes_high', 'float', unit='minutes', nullable=False),
        C.col('n_runs', 'int', nullable=False), C.col('success_rate', 'float', unit='share 0-1'),
        C.col('tokens_p25', 'float', unit='tokens'), C.col('tokens_median', 'float', unit='tokens', desc='total tokens (prompt plus completion, every step) an agent run used'),
        C.col('tokens_p75', 'float', unit='tokens'), C.col('tokens_per_minute_median', 'float', unit='tokens per human minute'),
        C.col('human_cost_median', 'float', unit='USD', desc='METR cost of a human expert doing the task (about $143.61 an hour)'),
    ], brow, ['log2_minutes'], 'Derived from METR raw runs, the six agents with the longest horizons in the file (' + ', '.join(sorted(names)) + ')', '2026-03-06',
        'Tokens an agent actually spent against the human time the task takes, by task-length bin: the measured basis for the token estimate in the cost test', fmt_nd=4,
        notes='Software, ML and cyber tasks under a ReAct scaffold; tokens_count is the run total, so context re-read at each step is counted each time.')
    hc = [r['human_cost'] / r['human_minutes'] * 60 for r in runs if r.get('human_cost') and r.get('human_minutes')]
    C.register_source('metr', name='METR time horizons', url='https://metr.org/time-horizons/',
        gives='50% and 80% task-length horizons with confidence intervals for 26 models (2019 to April 2026), doubling-time estimates, and 24,008 raw agent runs with task length, success, tokens used and human cost',
        license='No license file on the repository; published research data, cite METR', vintage='page last updated 2026-09-08 and frozen; raw runs pushed 2026-03-06',
        cadence='monthly check for a successor suite; the page itself no longer updates', status='live but frozen',
        files=['benchmark_results_1_1.yaml', 'benchmark_results_1_0.yaml', 'task_results_1_1.yaml', 'repo.tar.gz'], tables=['metr_horizons', 'metr_fits', 'metr_token_bins'],
        note='The research list said a 2026-11-20 update added a lifecycle cost horizon; no such data is on the page or in the assets. Later model reports (GPT-5.6 Sol 2026-06-26, Claude Opus 5.5 2026-09-22) give no robust horizon.')
    return {
        'published_doubling_days': trend, 'fits': fits,
        'frontier': {'model': best['model'], 'release_date': best['release_date'], 'p50_minutes': best['p50_minutes'], 'p50_ci_low': best['p50_ci_low'], 'p50_ci_high': best['p50_ci_high'],
                     'p80_minutes': best['p80_minutes'], 'p80_ci_low': best['p80_ci_low'], 'p80_ci_high': best['p80_ci_high']},
        'slope_per_doubling_median': slope_med, 'slope_models': sorted(names),
        'tokens_fit': {'log10_a': float(ta), 'b': float(tb), 'resid_sd_log10': float(resid.std()), 'n_runs': len(tok),
                       'log10_a_tasks_over_1min': float(tal), 'b_tasks_over_1min': float(tbl), 'n_runs_over_1min': len(long_)},
        'human_cost_per_hour_metr': float(np.median(hc)),
    }


WORK_BENCH = {
    'gdpval_external.csv': 'GDPval', 'rli_external.csv': 'Remote Labor Index', 'apex_agents_external.csv': 'APEX-Agents', 'the_agent_company_external.csv': 'TheAgentCompany',
    'os_world_external.csv': 'OSWorld', 'osworld_2_external.csv': 'OSWorld 2', 'swe_bench_verified.csv': 'SWE-bench Verified', 'terminalbench_external.csv': 'Terminal-Bench',
    'metr_time_horizons_external.csv': 'METR time horizon', 'deepresearchbench_external.csv': 'DeepResearchBench', 'vending_bench_2_external.csv': 'Vending-Bench 2',
    'frontierswe_external.csv': 'FrontierSWE', 'deepswe_external.csv': 'DeepSWE', 'cursorbench_external.csv': 'CursorBench', 'webdev_arena_external.csv': 'WebDev Arena',
    'simpleqa_verified.csv': 'SimpleQA Verified', 'gdp_pdf_external.csv': 'GDP.pdf', 'forecastbench_external.csv': 'ForecastBench', 'gpqa_diamond.csv': 'GPQA Diamond',
    'frontiermath_tiers_1_3_v2.csv': 'FrontierMath Tiers 1-3 v2', 'hle_external.csv': "Humanity's Last Exam", 'cybench_external.csv': 'Cybench', 'aider_polyglot_external.csv': 'Aider polyglot',
    'live_bench_external.csv': 'LiveBench',
}
COST_COLS = [('Cost per task', 'cost_per_task'), ('Mean cost (USD)', 'cost_per_task'), ('Average cost (USD)', 'cost_per_task'), ('Average costs', 'cost_per_task'), ('Cost per run', 'cost_per_task'),
             ('Estimated cost (USD)', 'cost_total'), ('Cost per test (USD)', 'cost_per_task'), ('Cost', 'cost_reported')]


def epoch():
    for f in ('benchmark_data.zip', 'eci_scores.csv'):
        C.fetch('epoch', 'https://epoch.ai/data/' + f, refresh=True)
    z = zipfile.ZipFile(C.src_path('epoch', 'benchmark_data.zip'))
    eci = zrows(z, 'epoch_capabilities_index/eci_scores.csv')
    erows = []
    for r in eci:
        if not r.get('eci') or not r.get('date'):
            continue
        erows.append({'model': r['Model'], 'key': mkey(r['Model']), 'date': r['date'][:10], 'eci': C.fnum(r['eci']), 'eci_ci_low': C.fnum(r['eci_ci_low']), 'eci_ci_high': C.fnum(r['eci_ci_high']),
                      'organization': C.norm_text(r['Organization']), 'accessibility': C.norm_text(r['Accessibility group'])})
    erows.sort(key=lambda r: r['date'])
    top = -1e9
    for r in erows:
        r['is_frontier'] = 1 if r['eci'] > top else 0
        top = max(top, r['eci'])
    C.stage_csv('epoch_eci', [
        C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False), C.col('date', 'date', desc='release date', nullable=False),
        C.col('eci', 'float', unit='index', desc='Epoch Capabilities Index: one scale fitted across 58 benchmarks; Claude 3.5 Sonnet is anchored at 130 and GPT-5 at 150', nullable=False),
        C.col('eci_ci_low', 'float'), C.col('eci_ci_high', 'float'), C.col('organization', 'string'), C.col('accessibility', 'string'),
        C.col('is_frontier', 'bool', desc='1 when the model set a new high at release', nullable=False),
    ], erows, ['model'], 'Epoch AI, Epoch Capabilities Index (epoch.ai/data/benchmark_data.zip, epoch_capabilities_index/eci_scores.csv)', max(r['date'] for r in erows),
        'One capability number per model over time: the capability history and the yardstick for choosing price tiers')

    meta = {r['source_file']: r for r in zrows(z, 'benchmark_metadata.csv')}
    brows = []
    cost = []
    for name in z.namelist():
        if not name.endswith('.csv') or '/' in name or name in ('benchmark_metadata.csv', 'model_metadata.csv'):
            continue
        rows = zrows(z, name)
        if not rows:
            continue
        m = meta.get(name)
        cols = list(rows[0].keys())
        sc = m['score_column'] if m and m['score_column'] in cols else cols[1]
        scale = C.fnum(m['scale']) if m else 1.0
        bname = WORK_BENCH.get(name) or (m['benchmark'] if m else name[:-4])
        for r in rows:
            v = C.fnum(r.get(sc))
            if v is None or not r.get('Model version'):
                continue
            row = {'benchmark': bname, 'file': name, 'model_version': C.norm_text(r['Model version']), 'key': mkey(r.get('Name') or r['Model version']) if name.endswith('_external.csv') and r.get('Name') and not WORK_BENCH.get(name) else mkey(r['Model version']),
                   'score': v * (scale or 1.0), 'release_date': (r.get('Release date') or '')[:10], 'organization': C.norm_text(r.get('Organization')),
                   'setting': C.norm_text(r.get('Agent') or r.get('Harness') or r.get('Scaffold') or r.get('Reasoning effort') or r.get('Reasoning level') or r.get('Reasoning') or ''),
                   'work_relevant': 1 if name in WORK_BENCH else 0}
            brows.append(row)
            c = {}
            for col, key in COST_COLS:
                if col in r and C.fnum(r[col]) is not None:
                    c[key] = C.fnum(r[col])
                    break
            for col, key in (('Tokens per task', 'tokens_per_task'), ('Mean output tokens', 'output_tokens_per_task'), ('Steps per task', 'steps'), ('Mean agent steps', 'steps'), ('Average steps', 'steps'),
                             ('Average duration (hours)', 'duration_hours'), ('Time per case (seconds)', 'seconds_per_task'), ('Total tokens (K)', 'total_tokens_k'), ('Input tokens (K)', 'input_tokens_k'), ('Output tokens (K)', 'output_tokens_k')):
                if col in r and C.fnum(r[col]) is not None:
                    c[key] = C.fnum(r[col])
            if c:
                c.update({'benchmark': bname, 'model_version': row['model_version'], 'key': row['key'], 'score': row['score'], 'release_date': row['release_date'], 'setting': row['setting']})
                cost.append(c)
    seen = {}
    for r in brows:
        k = (r['benchmark'], r['model_version'], r['setting'])
        if k not in seen or r['score'] > seen[k]['score']:
            seen[k] = r
    brows = list(seen.values())
    C.stage_csv('epoch_benchmarks', [
        C.col('benchmark', 'string', nullable=False), C.col('model_version', 'string', nullable=False), C.col('setting', 'string', desc='agent harness, scaffold or reasoning effort where the benchmark reports one'),
        C.col('key', 'string', nullable=False), C.col('score', 'float', unit='share 0-1 unless the benchmark is a rating', desc='the benchmark headline score', nullable=False),
        C.col('release_date', 'date', desc='model release date'), C.col('organization', 'string'), C.col('file', 'string', nullable=False),
        C.col('work_relevant', 'bool', desc='1 for benchmarks built from real work or long agentic tasks (GDPval, Remote Labor Index, APEX-Agents, OSWorld, SWE-bench and the like)', nullable=False),
    ], brows, ['benchmark', 'model_version', 'setting'], 'Epoch AI Benchmarking Hub (epoch.ai/data/benchmark_data.zip)', C.fetched_date('epoch', 'benchmark_data.zip'),
        'Benchmark scores by model across 90 benchmarks, including the real-work ones: GDPval win rate against human experts, Remote Labor Index, APEX-Agents, OSWorld, SWE-bench Verified', fmt_nd=5,
        notes='Scores are as Epoch reports them (its own runs, or the benchmark owner\'s for files ending _external). Remote Labor Index is the share of paid freelance projects an agent completed to client standard. GDPval is the share of 220 expert deliverables where the model output was preferred to the human expert\'s.')
    fr = []
    byb = collections.defaultdict(list)
    for r in brows:
        if r['release_date']:
            byb[r['benchmark']].append(r)
    for b, rs in byb.items():
        rs.sort(key=lambda r: r['release_date'])
        best = None
        for r in rs:
            if best is None or r['score'] > best:
                best = r['score']
                fr.append({'series': b, 'date': r['release_date'], 'value': best, 'model': r['model_version']})
    for r in erows:
        if r['is_frontier']:
            fr.append({'series': 'Epoch Capabilities Index', 'date': r['date'], 'value': r['eci'], 'model': r['model']})
    seen = {}
    for r in fr:
        k = (r['series'], r['date'], r['model'])
        if k not in seen or r['value'] > seen[k]['value']:
            seen[k] = r
    fr = list(seen.values())
    C.stage_csv('capability_frontier', [
        C.col('series', 'string', desc='benchmark name, or Epoch Capabilities Index', nullable=False), C.col('date', 'date', desc='release date of the model that set the record', nullable=False),
        C.col('value', 'float', desc='record score at that date', nullable=False), C.col('model', 'string', nullable=False),
    ], fr, ['series', 'date', 'model'], 'Derived from epoch_benchmarks and epoch_eci: the running best score by model release date', C.today(),
        'The frontier over time for every benchmark and for the capability index: each row is a new record', fmt_nd=5)
    ccols = [
        C.col('benchmark', 'string', nullable=False), C.col('model_version', 'string', nullable=False), C.col('setting', 'string'), C.col('key', 'string', nullable=False),
        C.col('score', 'float'), C.col('release_date', 'date'),
        C.col('cost_per_task', 'float', unit='USD', desc='reported mean or median cost of one benchmark task'),
        C.col('cost_total', 'float', unit='USD', desc='reported cost of the whole benchmark run'), C.col('cost_reported', 'float', unit='USD', desc='cost as reported, basis varies'),
        C.col('tokens_per_task', 'float', unit='tokens'), C.col('output_tokens_per_task', 'float', unit='tokens'),
        C.col('total_tokens_k', 'float', unit='thousand tokens'), C.col('input_tokens_k', 'float', unit='thousand tokens'), C.col('output_tokens_k', 'float', unit='thousand tokens'),
        C.col('steps', 'float', unit='agent steps'), C.col('duration_hours', 'float', unit='hours'), C.col('seconds_per_task', 'float', unit='seconds'),
    ]
    seen = {}
    for r in cost:
        seen[(r['benchmark'], r['model_version'], r['setting'])] = r
    cost = list(seen.values())
    C.stage_csv('agent_cost_evidence', ccols, cost, ['benchmark', 'model_version', 'setting'], 'Epoch AI Benchmarking Hub: the cost, token, step and duration columns benchmark owners publish', C.fetched_date('epoch', 'benchmark_data.zip'),
        'What agent runs actually cost: dollars, tokens, steps and wall-clock hours per task on benchmarks that report them', fmt_nd=4)
    share = [r['output_tokens_k'] / r['total_tokens_k'] for r in cost if r.get('output_tokens_k') and r.get('total_tokens_k')]
    C.register_source('epoch', name='Epoch AI data hub', url='https://epoch.ai/benchmarks',
        gives='Epoch Capabilities Index for 263 models, scores on 90 benchmarks (including GDPval, Remote Labor Index, APEX-Agents, OSWorld, SWE-bench Verified, METR horizons), per-task cost, token and duration columns',
        license='CC BY 4.0', vintage='zip fetched ' + C.fetched_date('epoch', 'benchmark_data.zip'), cadence='weekly; the hub updates daily', status='live',
        files=['benchmark_data.zip', 'eci_scores.csv'], tables=['epoch_eci', 'epoch_benchmarks', 'capability_frontier', 'agent_cost_evidence'])
    return erows, {'output_token_share_ale_bench_median': float(np.median(share)) if share else None, 'n': len(share)}


def lmarena():
    import pyarrow.parquet as pq
    hf = 'https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/main/'
    files = ['README.md', 'text/latest-00000-of-00001.parquet', 'agent/latest-00000-of-00001.parquet', 'agent/full-00000-of-00001.parquet', 'agent_task_outcome/latest-00000-of-00001.parquet',
             'agent_tool_hallucination/latest-00000-of-00001.parquet', 'agent_bash_reliability/latest-00000-of-00001.parquet', 'agent_capability/latest-00000-of-00001.parquet',
             'text_factuality/latest-00000-of-00001.parquet']
    for f in files:
        C.fetch('lmarena', hf + f, name=f.replace('/', '__'), refresh=True, quiet=True)

    def tbl(f):
        return pq.read_table(C.src_path('lmarena', f.replace('/', '__'))).to_pylist()

    text = tbl('text/latest-00000-of-00001.parquet')
    keep = set(['overall', 'coding', 'math', 'expert', 'hard_prompts', 'creative_writing', 'instruction_following', 'longer_query', 'multi_turn'])
    trows = []
    for r in text:
        cat = r['category']
        if cat in keep or cat.startswith('industry_'):
            trows.append({'model': r['model_name'], 'key': mkey(r['model_name']), 'organization': r['organization'], 'category': cat, 'rating': r['rating'], 'rating_low': r['rating_lower'], 'rating_high': r['rating_upper'],
                          'votes': r['vote_count'], 'rank': r['rank'], 'published': str(r['leaderboard_publish_date'])[:10]})
    pub = max(r['published'] for r in trows)
    C.stage_csv('lmarena_text', [
        C.col('model', 'string', nullable=False), C.col('category', 'string', desc='overall, a skill (coding, math, expert, hard_prompts and so on) or industry_<field>', nullable=False),
        C.col('key', 'string', nullable=False), C.col('organization', 'string'),
        C.col('rating', 'float', unit='Arena score', desc='Bradley-Terry rating from blind human pairwise votes', nullable=False), C.col('rating_low', 'float'), C.col('rating_high', 'float'),
        C.col('votes', 'float', unit='votes'), C.col('rank', 'float'), C.col('published', 'date', nullable=False),
    ], trows, ['model', 'category'], 'LMArena leaderboard dataset, text arena (huggingface.co/datasets/lmarena-ai/leaderboard-dataset), published ' + pub, pub,
        'Human-preference rating of each model overall, by skill and by industry of the prompt (software, legal, medicine, business, writing, science, media, mathematics)', fmt_nd=2)

    agent = {}
    for r in tbl('agent/latest-00000-of-00001.parquet'):
        agent[r['model_name']] = {'model': r['model_name'], 'key': mkey(r['model_name']), 'organization': r['organization'], 'published': str(r['leaderboard_publish_date'])[:10],
                                  'agent_score': r['score'], 'agent_score_low': r['score_ci_lower'], 'agent_score_high': r['score_ci_upper'], 'sessions': r['session_count'],
                                  'cost_per_task_p50': r['cost_per_task_p50'], 'output_tokens_per_task_p50': r['output_tokens_per_task_p50']}
    for r in tbl('agent_task_outcome/latest-00000-of-00001.parquet'):
        a = agent.get(r['model_name'])
        if a is not None:
            a['outcome_index_' + r['category']] = r['index_score']
    for f, k in (('agent_tool_hallucination/latest-00000-of-00001.parquet', 'tool_hallucination_ips'), ('agent_bash_reliability/latest-00000-of-00001.parquet', 'bash_reliability_ips')):
        for r in tbl(f):
            a = agent.get(r['model_name'])
            if a is not None:
                a[k] = r['score']
    C.stage_csv('lmarena_agent', [
        C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False), C.col('organization', 'string'), C.col('published', 'date', nullable=False),
        C.col('agent_score', 'float', unit='IPS score', desc='Agent Arena aggregate: an inverse-propensity estimate of the model effect on session signals relative to the average model; higher is better, 0 is average'), C.col('agent_score_low', 'float'), C.col('agent_score_high', 'float'),
        C.col('sessions', 'float', unit='sessions'),
        C.col('cost_per_task_p50', 'float', unit='USD', desc='median cost of one agent task in real sessions'),
        C.col('output_tokens_per_task_p50', 'float', unit='tokens', desc='median output tokens per agent task'),
        C.col('outcome_index_overall', 'float', unit='index', desc='task-outcome index: did the user get what they asked for'),
        C.col('outcome_index_work', 'float', unit='index', desc='the same for work tasks'), C.col('outcome_index_code', 'float', unit='index'), C.col('outcome_index_chat', 'float', unit='index'),
        C.col('tool_hallucination_ips', 'float', unit='IPS score', desc='model effect on the tool-hallucination signal (calls to tools or arguments that do not exist); higher is better; an effect size, not a rate'),
        C.col('bash_reliability_ips', 'float', unit='IPS score', desc='model effect on the shell-command reliability signal; higher is better; not a rate'),
    ], list(agent.values()), ['model'], 'LMArena leaderboard dataset, agent arena tables, published ' + pub, pub,
        'Agents in the wild: median cost and output tokens per task from real sessions, with the Agent Arena scores for outcome, tool hallucination and command reliability', fmt_nd=6,
        notes='Measured on real user sessions with coding and work agents; the task mix is whatever users brought. cost_per_task_p50 and output_tokens_per_task_p50 are plain medians. The scores are relative effect estimates (LMArena IPS method), useful for ranking models and not convertible to an error rate.')
    hist = []
    for r in tbl('agent/full-00000-of-00001.parquet'):
        hist.append({'published': str(r['leaderboard_publish_date'])[:10], 'model': r['model_name'], 'key': mkey(r['model_name']), 'agent_score': r['score'], 'rank': C.fnum(r['rank']),
                     'cost_per_task_p50': r['cost_per_task_p50'], 'output_tokens_per_task_p50': r['output_tokens_per_task_p50']})
    seen = {}
    for r in hist:
        seen.setdefault((r['published'], r['model']), r)
    hist = list(seen.values())
    C.stage_csv('lmarena_agent_history', [
        C.col('published', 'date', nullable=False), C.col('model', 'string', nullable=False), C.col('key', 'string', nullable=False),
        C.col('agent_score', 'float'), C.col('rank', 'float'), C.col('cost_per_task_p50', 'float', unit='USD'), C.col('output_tokens_per_task_p50', 'float', unit='tokens'),
    ], hist, ['published', 'model'], 'LMArena leaderboard dataset, agent arena, every published snapshot', pub, 'Agent Arena aggregate score, median cost and output tokens per task at every publication date since June 2026', fmt_nd=6)
    ex = C.src_path('lmarena', 'extract_text_history.json')
    cached = {}
    if os.path.exists(ex):
        with open(ex, encoding='utf-8') as f:
            cached = json.load(f)
    if cached.get('published') != pub and os.environ.get('OCC_OFFLINE') != '1':
        fp = C.fetch('lmarena', hf + 'text/full-00000-of-00001.parquet', name='text__full-00000-of-00001.parquet', refresh=True, timeout=1800)
        top = {}
        cnt = collections.Counter()
        pf = pq.ParquetFile(fp)
        for b in pf.iter_batches(batch_size=200000, columns=['model_name', 'rating', 'category', 'leaderboard_publish_date']):
            d = b.to_pydict()
            for mn, rt, ct, dt in zip(d['model_name'], d['rating'], d['category'], d['leaderboard_publish_date']):
                if rt is None or not (ct in keep or ct.startswith('industry_')):
                    continue
                k = str(dt)[:10] + '|' + ct
                cnt[k] += 1
                if k not in top or rt > top[k][0]:
                    top[k] = [rt, mn]
        cached = {'published': pub, 'rows': [[k.split('|')[0], k.split('|')[1], v[1], v[0], cnt[k]] for k, v in top.items()]}
        C.save_json(ex, cached, indent=None)
        os.remove(fp)
    th = [{'published': r[0], 'category': r[1], 'top_model': r[2], 'top_rating': r[3], 'n_models': r[4]} for r in cached.get('rows', [])]
    C.stage_csv('lmarena_text_history', [
        C.col('published', 'date', nullable=False), C.col('category', 'string', nullable=False),
        C.col('top_model', 'string', nullable=False), C.col('top_rating', 'float', unit='Arena score', desc='rating of the best model on that leaderboard', nullable=False),
        C.col('n_models', 'int', unit='models', nullable=False),
    ], th, ['published', 'category'], 'LMArena leaderboard dataset, text arena, every published snapshot since 2023-05-08', pub,
        'The best text-arena rating at every publication date since May 2023, overall, by skill and by industry of the prompt', fmt_nd=2,
        notes='Ratings are recomputed with each snapshot and the scale drifts, so compare models within a snapshot and read the series as a trend, not an absolute.')
    C.register_source('lmarena', name='LMArena leaderboard dataset', url='https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset',
        gives='Human-preference ratings for about 430 models overall, by skill and by industry of the prompt, with history since 2023; Agent Arena scores with median cost and output tokens per task, task-outcome index and relative scores for tool hallucination and shell reliability',
        license='CC BY 4.0', vintage='published ' + pub, cadence='weekly', status='live', files=[f.replace('/', '__') for f in files],
        tables=['lmarena_text', 'lmarena_agent', 'lmarena_agent_history', 'lmarena_text_history'],
        note='The full text history (text/full, 66 MB) is read once per new publication into extract_text_history.json (the best rating per date and category) and deleted.')
    return agent, pub


def tiers(price_rows, eci_rows, halluc_rows, agent):
    cand = [r for r in price_rows if r['text_out'] and not r['variant'] and not r['is_free'] and r['input_per_mtok'] > 0 and r['org'] != 'openrouter']
    by_key = collections.defaultdict(list)
    for r in cand:
        by_key[r['key']].append(r)
    eci = {r['key']: r for r in eci_rows}
    hal = {r['key']: r for r in halluc_rows}
    ag = {a['key']: a for a in agent.values()}
    today = datetime.date.today()
    matched = []
    for k, e in eci.items():
        ps = by_key.get(k)
        if ps:
            p = min(ps, key=lambda r: r['blended_3to1_per_mtok'])
            matched.append((e, p))
    if not matched:
        raise SystemExit('no model matched between OpenRouter and Epoch ECI')

    def frontier_eci(days):
        cut = (today - datetime.timedelta(days=days)).isoformat()
        xs = [r['eci'] for r in eci_rows if r['date'] <= cut]
        return max(xs) if xs else None

    lag = {'frontier': 0, 'mid': 183, 'cheap': 365}
    rows = []
    front = max(matched, key=lambda x: x[0]['eci'])
    for tier, days in lag.items():
        if tier == 'frontier':
            e, p = front
            thr = e['eci']
        else:
            thr = frontier_eci(days)
            ok = [x for x in matched if x[0]['eci'] >= thr]
            e, p = min(ok, key=lambda x: x[1]['blended_3to1_per_mtok'])
        h = hal.get(p['key'])
        a = ag.get(p['key'])
        rows.append({'tier': tier, 'model_id': p['model_id'], 'name': p['name'], 'key': p['key'], 'rule_lag_days': days, 'rule_eci_floor': thr, 'eci': e['eci'], 'released': e['date'],
                     'input_per_mtok': p['input_per_mtok'], 'output_per_mtok': p['output_per_mtok'], 'cache_read_per_mtok': p['cache_read_per_mtok'], 'blended_3to1_per_mtok': p['blended_3to1_per_mtok'],
                     'context_length': p['context_length'], 'hallucination_rate': h['hallucination_rate'] if h else None,
                     'tool_hallucination_ips': a.get('tool_hallucination_ips') if a else None, 'agent_cost_per_task_p50': a.get('cost_per_task_p50') if a else None,
                     'agent_output_tokens_p50': a.get('output_tokens_per_task_p50') if a else None})
    C.stage_csv('model_tiers', [
        C.col('tier', 'string', desc='frontier, mid or cheap', nullable=False), C.col('model_id', 'string', desc='OpenRouter model id', nullable=False), C.col('name', 'string'), C.col('key', 'string', nullable=False),
        C.col('rule_lag_days', 'int', unit='days', desc='the tier takes the cheapest model at least as capable as the frontier was this many days ago', nullable=False),
        C.col('rule_eci_floor', 'float', unit='index', desc='the capability floor that rule produced'),
        C.col('eci', 'float', unit='index', desc='Epoch Capabilities Index of the chosen model'), C.col('released', 'date'),
        C.col('input_per_mtok', 'float', unit='USD per million tokens', nullable=False), C.col('output_per_mtok', 'float', unit='USD per million tokens', nullable=False),
        C.col('cache_read_per_mtok', 'float', unit='USD per million tokens'), C.col('blended_3to1_per_mtok', 'float', unit='USD per million tokens'),
        C.col('context_length', 'int', unit='tokens'),
        C.col('hallucination_rate', 'float', unit='percent 0-100', desc='Vectara rate for the model, when it is on the leaderboard'),
        C.col('tool_hallucination_ips', 'float', unit='IPS score', desc='LMArena Agent Arena effect on tool hallucination, higher is better; not a rate'),
        C.col('agent_cost_per_task_p50', 'float', unit='USD', desc='LMArena median cost of one agent task'), C.col('agent_output_tokens_p50', 'float', unit='tokens'),
    ], rows, ['tier'], 'Chosen by rule from model_prices (OpenRouter) joined to epoch_eci on the normalized model name', C.today(),
        'The three price points of the cost test: today\'s most capable model, and the cheapest models that match where the frontier stood six and twelve months ago', fmt_nd=6,
        notes='Rule: frontier is the priced model with the highest Epoch Capabilities Index; mid and cheap are the cheapest priced models (three parts input to one part output) whose index is at least the best index of models released 183 and 365 days ago. The lags are parameters. %d of %d Epoch models matched a priced OpenRouter model by name.' % (len(matched), len(eci)))
    return rows, len(matched)


def main():
    price_rows = prices()
    halluc_rows = vectara()
    m = metr()
    eci_rows, tokshare = epoch()
    agent, pub = lmarena()
    tier_rows, n_match = tiers(price_rows, eci_rows, halluc_rows, agent)
    C.save_json(os.path.join(C.SOURCES, 'metr', 'derived.json'), {'metr': m, 'token_share': tokshare, 'generated': C.now_iso()})
    C.log('METR frontier', m['frontier']['model'], round(m['frontier']['p50_minutes'], 1), 'min; doubling fits', {k: round(v['doubling_days'], 1) for k, v in m['fits'].items()}, 'published', m['published_doubling_days']['1.1'])
    C.log('tokens fit', m['tokens_fit'], 'slope', round(m['slope_per_doubling_median'], 3), 'output share', tokshare)
    for r in tier_rows:
        C.log('tier', r['tier'], r['model_id'], 'eci', r['eci'], 'in', r['input_per_mtok'], 'out', r['output_per_mtok'], 'vectara', r['hallucination_rate'])


if __name__ == '__main__':
    main()
