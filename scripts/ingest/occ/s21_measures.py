import collections
import csv
import io
import os
import re
import sys
import tarfile
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

csv.field_size_limit(1 << 30)


def repo(source, slug, branch):
    p = C.fetch(source, 'https://codeload.github.com/%s/tar.gz/refs/heads/%s' % (slug, branch), name='repo.tar.gz')
    return tarfile.open(p)


def member(tar, suffix):
    for m in tar.getmembers():
        if m.isfile() and m.name.endswith(suffix):
            return tar.extractfile(m)
    raise SystemExit('missing in archive: ' + suffix)


def text(tar, suffix, encoding='utf-8-sig'):
    return io.TextIOWrapper(member(tar, suffix), encoding=encoding, errors='replace', newline='')


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def crosswalk_2010():
    m = collections.defaultdict(set)
    for r in C.read_stage('soc2010_soc2018'):
        m[r['soc2018']].add(r['soc2010'])
    return m


def to_2018(vals2010, x):
    out = {}
    for s18, s10s in x.items():
        v = [vals2010[s] for s in s10s if s in vals2010]
        if v:
            if isinstance(v[0], dict):
                keys = set(k for d in v for k in d)
                out[s18] = {k: mean([d.get(k) for d in v]) for k in keys}
            else:
                out[s18] = mean(v)
    return out


def roll_onet(vals):
    by = collections.defaultdict(dict)
    for code, v in vals.items():
        by[C.soc6(code)][code] = v
    out = {}
    for soc, d in by.items():
        if soc + '.00' in d:
            out[soc] = d[soc + '.00']
        else:
            keys = set(k for v in d.values() for k in v)
            out[soc] = {k: mean([v.get(k) for v in d.values()]) for k in keys}
    return out


E = {'E0': 0.0, 'E1': 1.0, 'E2': 0.5, 'E3': 0.5}
T = {'T0': 0.0, 'T1': 0.25, 'T2': 0.5, 'T3': 0.75, 'T4': 1.0}


def eloundou(x10):
    tar = repo('gpts_are_gpts', 'openai/GPTs-are-GPTs', 'main')
    occ = {}
    for r in csv.DictReader(text(tar, 'data/occ_level.csv')):
        occ[r['O*NET-SOC Code']] = {k: C.fnum(r[k]) for k in ('dv_rating_alpha', 'dv_rating_beta', 'dv_rating_gamma', 'human_rating_alpha', 'human_rating_beta', 'human_rating_gamma')}
    rolled = roll_onet(occ)
    rows = []
    for soc, v in rolled.items():
        rows.append({'soc': soc, 'gpt4_alpha': v.get('dv_rating_alpha'), 'gpt4_beta': v.get('dv_rating_beta'), 'gpt4_gamma': v.get('dv_rating_gamma'),
                     'human_alpha': v.get('human_rating_alpha'), 'human_beta': v.get('human_rating_beta'), 'human_gamma': v.get('human_rating_gamma')})
    C.stage_csv('x_eloundou_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('gpt4_alpha', 'float', unit='share 0-1', desc='share of tasks a language model alone can speed up by half (E1), rated by GPT-4'),
        C.col('gpt4_beta', 'float', unit='share 0-1', desc='E1 plus half of E2 (tasks needing extra software built on the model), rated by GPT-4; the paper\'s headline'),
        C.col('gpt4_gamma', 'float', unit='share 0-1', desc='E1 plus E2, rated by GPT-4'),
        C.col('human_alpha', 'float', unit='share 0-1'), C.col('human_beta', 'float', unit='share 0-1', desc='the same, rated by human annotators'), C.col('human_gamma', 'float', unit='share 0-1'),
    ], rows, ['soc'], 'Eloundou, Manning, Mishkin, Rock, "GPTs are GPTs" (Science 2024), github.com/openai/GPTs-are-GPTs data/occ_level.csv', '2023-03 ratings; repository updated 2025-10-04',
        'Share of each occupation\'s tasks exposed to language models under the Eloundou et al. rubric, GPT-4 and human ratings', soc_col='soc',
        notes='Rated against GPT-4 era capability (2023). O*NET-SOC detail codes averaged to SOC 2018 when there is no .00 row.')

    tr = []
    seen = set()
    for r in csv.DictReader(text(tar, 'data/full_labelset.tsv'), delimiter='\t'):
        tid = C.fnum(r['Task ID'])
        if tid is None or int(tid) in seen:
            continue
        seen.add(int(tid))
        tr.append({'task_id': int(tid), 'soc': C.soc6(r['O*NET-SOC Code']), 'human_label': r['human_exposure_agg'], 'gpt4_label': r['gpt4_exposure'],
                   'gpt4_automation_label': r['gpt4_automation'], 'human_beta': E.get(r['human_exposure_agg']), 'gpt4_beta': E.get(r['gpt4_exposure']),
                   'gpt4_automation': T.get(r['gpt4_automation'])})
    C.stage_csv('x_eloundou_task', [
        C.col('task_id', 'int', nullable=False), C.col('soc', 'string'),
        C.col('human_label', 'string', desc='E0 no exposure, E1 a language model alone cuts the time by half, E2 it does with additional software'),
        C.col('gpt4_label', 'string'), C.col('gpt4_automation_label', 'string', desc='T0 not automatable to T4 fully automatable, rated by GPT-4'),
        C.col('human_beta', 'float', unit='0, 0.5 or 1', desc='E1 = 1, E2 = 0.5, E0 = 0'), C.col('gpt4_beta', 'float', unit='0, 0.5 or 1'),
        C.col('gpt4_automation', 'float', unit='0-1', desc='T0 = 0 to T4 = 1 in steps of 0.25'),
    ], tr, ['task_id'], 'Eloundou et al., "GPTs are GPTs", data/full_labelset.tsv', '2023-03', 'Task-level exposure labels for 19,265 O*NET tasks, human and GPT-4', soc_col='soc')

    other = {}
    for r in csv.DictReader(text(tar, 'data/autoScores.csv')):
        if r['year'] != '2019':
            continue
        other[r['simpleOcc']] = {'webb_ai': C.fnum(r['pct_ai']), 'webb_software': C.fnum(r['pct_software']), 'webb_robot': C.fnum(r['pct_robot']),
                                 'sml': C.fnum(r['mSML']), 'routine_cognitive': C.fnum(r['normalized_r_cog']), 'routine_manual': C.fnum(r['normalized_r_man']),
                                 'felten_2018': C.fnum(r['felten_raj_seamans']), 'frey_osborne': C.fnum(r['freyOsborne'])}
    o18 = to_2018(other, x10)
    C.stage_csv('x_prellm_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('webb_ai', 'float', unit='percentile 1-100', desc='Webb (2020): overlap of job tasks with AI patent text, employment-weighted percentile'),
        C.col('webb_software', 'float', unit='percentile 1-100', desc='Webb (2020): overlap with software patents'),
        C.col('webb_robot', 'float', unit='percentile 1-100', desc='Webb (2020): overlap with robot patents'),
        C.col('sml', 'float', unit='1-5', desc='Brynjolfsson, Mitchell and Rock (2018): suitability for machine learning, mean over tasks'),
        C.col('routine_cognitive', 'float', unit='z-score', desc='Acemoglu and Autor (2011) routine cognitive task intensity'),
        C.col('routine_manual', 'float', unit='z-score', desc='Acemoglu and Autor (2011) routine manual task intensity'),
        C.col('felten_2018', 'float', unit='index', desc='Felten, Raj and Seamans (2018) AI occupational impact score'),
        C.col('frey_osborne', 'float', unit='probability 0-1', desc='Frey and Osborne (2013) probability of computerisation'),
    ], [dict(soc=s, **v) for s, v in o18.items()], ['soc'],
        'Webb (2020), Brynjolfsson-Mitchell-Rock (2018), Acemoglu-Autor (2011), Felten-Raj-Seamans (2018), Frey-Osborne (2013), as compiled in github.com/openai/GPTs-are-GPTs data/autoScores.csv', '2013 to 2020',
        'Automation and AI exposure measures that predate large language models, carried from SOC 2010 to SOC 2018', soc_col='soc',
        notes='These describe earlier technology (robots, software, pre-2020 machine learning). They are staged for contrast and are not part of the language-model consensus. A SOC 2018 code takes the mean of the SOC 2010 codes that map to it.')
    tar.close()


def felten(x10):
    b = 'https://raw.githubusercontent.com/AIOE-Data/AIOE/main/'
    names = {'AIOE_DataAppendix.xlsx': 'AIOE_DataAppendix.xlsx', 'Language Modeling AIOE and AIIE.xlsx': 'Language_Modeling_AIOE_and_AIIE.xlsx', 'Image Generation AIOE and AIIE.xlsx': 'Image_Generation_AIOE_and_AIIE.xlsx'}
    for remote, local in names.items():
        C.fetch('felten_aioe', b + urllib.parse.quote(remote), name=local)
    vals = collections.defaultdict(dict)
    for local, sheet, key in (('AIOE_DataAppendix.xlsx', 'Appendix A', 'aioe'), ('Language_Modeling_AIOE_and_AIIE.xlsx', 'LM AIOE', 'lm_aioe'), ('Image_Generation_AIOE_and_AIIE.xlsx', 'IG AIOE', 'img_aioe')):
        for i, row in enumerate(C.xlsx_rows(C.src_path('felten_aioe', local), sheet)):
            if i == 0 or not row or not row[0]:
                continue
            vals[str(row[0]).strip()][key] = C.fnum(row[2])
    v18 = to_2018(vals, x10)
    C.stage_csv('x_felten_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('aioe', 'float', unit='z-score', desc='AI Occupational Exposure (Felten, Raj, Seamans 2021): abilities used in the occupation weighted by AI progress across ten applications'),
        C.col('lm_aioe', 'float', unit='z-score', desc='the same restricted to language modeling (Felten, Raj, Seamans 2023)'),
        C.col('img_aioe', 'float', unit='z-score', desc='the same restricted to image generation'),
    ], [dict(soc=s, **v) for s, v in v18.items()], ['soc'], 'Felten, Raj, Seamans, AIOE data (github.com/AIOE-Data/AIOE)', '2021 (AIOE); 2023 (language modeling and image generation)',
        'Ability-based AI exposure by occupation, including the language-model variant', soc_col='soc',
        notes='Ability-based: it says which occupations use the abilities AI has advanced on, not whether tasks can be done. Published on SOC 2010; a SOC 2018 code takes the mean of its SOC 2010 sources.')
    ind = collections.defaultdict(dict)
    for local, sheet, key in (('AIOE_DataAppendix.xlsx', 'Appendix B', 'aiie'), ('Language_Modeling_AIOE_and_AIIE.xlsx', 'LM AIIE', 'lm_aiie'), ('Image_Generation_AIOE_and_AIIE.xlsx', 'IG AIIE', 'img_aiie')):
        for i, row in enumerate(C.xlsx_rows(C.src_path('felten_aioe', local), sheet)):
            if i == 0 or not row or row[0] is None:
                continue
            code = str(row[0]).strip().split('.')[0]
            code = code[:4]
            if not code.isdigit():
                continue
            ind[code][key] = C.fnum(row[2])
            ind[code]['title'] = C.norm_text(row[1])
    C.stage_csv('x_felten_industry', [
        C.col('naics4', 'string', desc='four-digit NAICS (2017)', nullable=False), C.col('title', 'string'),
        C.col('aiie', 'float', unit='z-score', desc='AI Industry Exposure: employment-weighted AIOE of the industry\'s occupations'),
        C.col('lm_aiie', 'float', unit='z-score'), C.col('img_aiie', 'float', unit='z-score'),
    ], [dict(naics4=k, **v) for k, v in ind.items()], ['naics4'], 'Felten, Raj, Seamans, AIOE data', '2021; 2023',
        'AI exposure by four-digit industry, for the company modifier')
    geo = []
    for i, row in enumerate(C.xlsx_rows(C.src_path('felten_aioe', 'AIOE_DataAppendix.xlsx'), 'Appendix C')):
        if i == 0 or not row or row[0] is None:
            continue
        f = C.fnum(row[0])
        if f is None:
            continue
        fips = '%05d' % int(f)
        geo.append({'fips': fips, 'area': C.norm_text(row[1]), 'is_state': 1 if fips.endswith('000') else 0, 'aige': C.fnum(row[2])})
    C.stage_csv('x_felten_geo', [
        C.col('fips', 'string', desc='five-digit FIPS: county, or state as SS000', nullable=False), C.col('area', 'string'),
        C.col('is_state', 'bool', nullable=False), C.col('aige', 'float', unit='z-score', desc='AI Geographic Exposure: employment-weighted AIOE of the area'),
    ], geo, ['fips'], 'Felten, Raj, Seamans, AIOE data, Appendix C', '2021', 'AI exposure by county and state, for the location modifier')
    C.register_source('felten_aioe', name='Felten, Raj, Seamans AIOE', url='https://github.com/AIOE-Data/AIOE',
        gives='AI Occupational Exposure by SOC 2010 occupation, with language-modeling and image-generation variants; industry (NAICS 4) and county exposure',
        license='No license file; academic data released for reuse with citation (Strategic Management Journal 2021)', vintage='2021 index; 2023 generative variants; repository last pushed 2024-06-03',
        cadence='static; check yearly', status='live', files=list(names.values()), tables=['x_felten_occ', 'x_felten_industry', 'x_felten_geo'])


def microsoft():
    tar = repo('msft_working_with_ai', 'microsoft/working-with-ai', 'main')
    occ = {}
    for r in csv.DictReader(text(tar, '/ai_applicability_scores.csv')):
        occ[r['SOC Code']] = {'soc': r['SOC Code'], 'applicability': C.fnum(r['ai_applicability_score'])}
    for r in csv.DictReader(text(tar, '/soc_metrics.csv')):
        o = occ.setdefault(r['SOC Code'], {'soc': r['SOC Code']})
        for k, src in (('coverage_user', 'coverage_user'), ('coverage_ai', 'coverage_ai'), ('completion_user', 'completion_user'), ('completion_ai', 'completion_ai'),
                       ('scope_user', 'impact_scope_user'), ('scope_ai', 'impact_scope_ai'), ('applicability_user', 'ai_applicability_score_user'),
                       ('applicability_ai_nonphysical', 'ai_applicability_score_ai_nonphysical')):
            o[k] = C.fnum(r[src])
    C.stage_csv('x_msft_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('applicability', 'float', unit='score 0-1', desc='AI applicability score: mean of the user-goal and AI-action scores'),
        C.col('coverage_user', 'float', unit='share 0-1', desc='weighted share of the occupation\'s work activities that users bring to Copilot'),
        C.col('coverage_ai', 'float', unit='share 0-1', desc='weighted share of activities the AI itself performs in conversations'),
        C.col('completion_user', 'float', unit='share 0-1', desc='share of those conversations where the model completed the goal'),
        C.col('completion_ai', 'float', unit='share 0-1'),
        C.col('scope_user', 'float', unit='share 0-1', desc='share where the scope of impact on the activity is moderate or higher'),
        C.col('scope_ai', 'float', unit='share 0-1'),
        C.col('applicability_user', 'float', unit='score 0-1'), C.col('applicability_ai_nonphysical', 'float', unit='score 0-1', desc='AI-action score over nonphysical tasks only'),
    ], list(occ.values()), ['soc'], 'Tomlinson, Jaffe, Wang, Counts, Suri, "Working with AI" (Microsoft Research, NeurIPS 2026), github.com/microsoft/working-with-ai v1.1', '2024-01 to 2024-09 conversations; v1.1 files 2026-10',
        'AI applicability by occupation from 200k Bing Copilot conversations: what people use it for and how well it does', soc_col='soc',
        notes='Microsoft: the scores "should not be misconstrued as measuring the ability of AI to replace jobs". Consumer Copilot in the US, 2024.')
    iwa = []
    for r in csv.DictReader(text(tar, '/iwa_metrics.csv')):
        iwa.append({'iwa_old_id': r['IWA'], 'title': C.norm_text(r['title']), 'share_user': C.fnum(r['share_user']), 'share_ai': C.fnum(r['share_ai']),
                    'completion_user': C.fnum(r['completion_user']), 'completion_ai': C.fnum(r['completion_ai']), 'scope_user': C.fnum(r['impact_scope_user']), 'scope_ai': C.fnum(r['impact_scope_ai']),
                    'score_user': C.fnum(r['completion_x_scope_x_coverage_user']), 'score_ai': C.fnum(r['completion_x_scope_x_coverage_ai'])})
    by_title = {}
    for r in C.read_stage('onet_dwa'):
        by_title[C.norm_key(r['iwa'])] = r['iwa_id']
    miss = 0
    for r in iwa:
        r['iwa_id'] = by_title.get(C.norm_key(r['title']), '')
        miss += 0 if r['iwa_id'] else 1
    C.log('microsoft IWA rows', len(iwa), 'unmatched to O*NET 31.0 IWA titles', miss)
    C.stage_csv('x_msft_iwa', [
        C.col('iwa_old_id', 'string', desc='O*NET 29.0 intermediate work activity id as Microsoft published it', nullable=False),
        C.col('iwa_id', 'string', desc='O*NET 31.0 element id, matched by title; join onet_dwa.iwa_id'),
        C.col('title', 'string', nullable=False),
        C.col('share_user', 'float', unit='share 0-1', desc='share of conversations where the user seeks help with this activity'),
        C.col('share_ai', 'float', unit='share 0-1', desc='share where the AI performs it'),
        C.col('completion_user', 'float', unit='share 0-1'), C.col('completion_ai', 'float', unit='share 0-1'),
        C.col('scope_user', 'float', unit='share 0-1'), C.col('scope_ai', 'float', unit='share 0-1'),
        C.col('score_user', 'float', unit='score 0-1', desc='completion times scope where share exceeds 0.05%, else 0'),
        C.col('score_ai', 'float', unit='score 0-1'),
    ], iwa, ['iwa_old_id'], 'Tomlinson et al., "Working with AI", iwa_metrics.csv', '2024-01 to 2024-09', 'AI applicability by intermediate work activity: the activity-level measure tasks inherit')
    ph = []
    for r in csv.DictReader(text(tar, '/physical_tasks.csv')):
        ph.append({'task_id': int(float(r['Task ID'])), 'physical': 1 if r['Physical'].strip().lower() == 'true' else 0})
    C.stage_csv('x_msft_physical_task', [
        C.col('task_id', 'int', nullable=False), C.col('physical', 'bool', desc='1 when Microsoft classes the task as physical', nullable=False),
    ], ph, ['task_id'], 'Tomlinson et al., "Working with AI" v1.1, physical_tasks.csv', '2026-10', 'A second, independent physical/nonphysical flag for every O*NET task')
    tar.close()
    C.register_source('msft_working_with_ai', name='Microsoft Research, Working with AI', url='https://github.com/microsoft/working-with-ai',
        gives='AI applicability score for 785 SOC 2018 occupations, activity-level completion and scope for 332 intermediate work activities, a physical flag for every O*NET task',
        license='CC BY 4.0', vintage='v1.1 (2026-10-23), Bing Copilot conversations January to September 2024', cadence='static per paper version; check quarterly', status='live',
        files=['repo.tar.gz'], tables=['x_msft_occ', 'x_msft_iwa', 'x_msft_physical_task'])


def ilo(x10):
    tar = repo('ilo_genai', 'pgmyrek/2025_GenAI_scores_ISCO08', 'main')
    raw = member(tar, 'Final_Scores_ISCO08_Gmyrek_et_al_2025.xlsx').read()
    tmp = C.src_path('ilo_genai', 'Final_Scores_ISCO08_Gmyrek_et_al_2025.xlsx')
    with open(tmp, 'wb') as f:
        f.write(raw)
    tar.close()
    occ = {}
    hdr = None
    for row in C.xlsx_rows(tmp):
        if hdr is None:
            hdr = [str(c) for c in row]
            continue
        d = dict(zip(hdr, row))
        code = str(d['ISCO_08']).strip().zfill(4)
        if code not in occ:
            occ[code] = {'isco08': code, 'title': C.norm_text(d['Title']), 'score_2023': C.fnum(d['mean_score_2023']), 'score_2025': C.fnum(d['mean_score_2025']),
                         'sd_2025': C.fnum(d['SD_2025']), 'gradient': C.norm_text(d['potential25']), 'n_tasks': 0}
        occ[code]['n_tasks'] += 1
    grad = {'Not Exposed': 0, 'Minimal Exposure': 1}
    for o in occ.values():
        g = o['gradient']
        m = re.search(r'Gradient (\d)', g)
        o['gradient_rank'] = (int(m.group(1)) + 1) if m else next((v for k, v in grad.items() if g.startswith(k)), None)
    C.stage_csv('x_ilo_isco', [
        C.col('isco08', 'string', desc='ISCO-08 four-digit unit group', nullable=False), C.col('title', 'string'),
        C.col('score_2023', 'float', unit='score 0-1', desc='mean task exposure, 2023 index (ILO Working Paper 96)'),
        C.col('score_2025', 'float', unit='score 0-1', desc='mean task exposure, 2025 refined index (ILO Working Paper 140)'),
        C.col('sd_2025', 'float', unit='score 0-1', desc='standard deviation of task scores within the occupation'),
        C.col('gradient', 'string', desc='ILO exposure gradient label'),
        C.col('gradient_rank', 'int', unit='0-5', desc='0 not exposed, 1 minimal, 2-5 gradients 1-4'),
        C.col('n_tasks', 'int', nullable=False),
    ], list(occ.values()), ['isco08'], 'Gmyrek et al. 2025, Generative AI and Jobs: A Refined Global Index of Occupational Exposure (ILO Working Paper 140), github.com/pgmyrek/2025_GenAI_scores_ISCO08', '2025',
        'ILO generative AI exposure by ISCO-08 occupation, as published')

    C.fetch('bls_soc', 'https://www.bls.gov/soc/ISCO_SOC_Crosswalk.xls')
    import xlrd
    wb = xlrd.open_workbook(C.src_path('bls_soc', 'ISCO_SOC_Crosswalk.xls'))
    sh = wb.sheet_by_name('ISCO-08 to 2010 SOC')
    link = collections.defaultdict(set)
    for i in range(sh.nrows):
        row = sh.row_values(i)
        code = str(row[0]).strip().split('.')[0].zfill(4)
        soc = str(row[3]).strip()
        if code.isdigit() and re.match(r'^\d{2}-\d{4}$', soc):
            link[soc].add(code)
    v10 = {}
    for soc, codes in link.items():
        got = [occ[c] for c in codes if c in occ]
        if got:
            v10[soc] = {'score_2025': mean([g['score_2025'] for g in got]), 'score_2023': mean([g['score_2023'] for g in got]),
                        'sd_2025': mean([g['sd_2025'] for g in got]), 'gradient_rank': mean([g['gradient_rank'] for g in got]), 'n_isco': float(len(got))}
    v18 = to_2018(v10, x10)
    C.stage_csv('x_ilo_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('score_2025', 'float', unit='score 0-1', desc='mean ILO 2025 task exposure of the ISCO-08 unit groups linked to the occupation'),
        C.col('score_2023', 'float', unit='score 0-1'),
        C.col('sd_2025', 'float', unit='score 0-1', desc='mean within-occupation task spread'),
        C.col('gradient_rank', 'float', unit='0-5', desc='mean gradient rank of the linked unit groups'),
        C.col('n_isco', 'float', desc='ISCO-08 unit groups averaged (through SOC 2010)'),
    ], [dict(soc=s, **v) for s, v in v18.items()], ['soc'], 'ILO Working Paper 140 scores through the BLS ISCO-08 to SOC 2010 crosswalk and the SOC 2010 to 2018 crosswalk', '2025',
        'ILO generative AI exposure carried to SOC 2018', soc_col='soc',
        notes='ISCO-08 has 427 unit groups against 867 SOC occupations, so several SOC occupations share one ILO value; the two crosswalk hops are many-to-many and averaged without weights.')
    C.register_source('ilo_genai', name='ILO generative AI exposure index (Gmyrek et al. 2025)', url='https://github.com/pgmyrek/2025_GenAI_scores_ISCO08',
        gives='Task-level and occupation-level generative AI exposure for 3,265 tasks in 427 ISCO-08 occupations, 2023 and 2025 scores, exposure gradients',
        license='CC BY 4.0, credit the ILO; this is an adaptation not endorsed by the ILO', vintage='2025 refined index; repository pushed 2026-10-12', cadence='static; a new index every two years or so', status='live',
        files=['repo.tar.gz'], tables=['x_ilo_isco', 'x_ilo_occ'])


def eisfeldt(x10):
    b = 'https://raw.githubusercontent.com/gschubert/website/gh-pages/'
    C.fetch('eisfeldt_genai', b + 'genaiexp_estz_occscores.csv')
    vals = {}
    with open(C.src_path('eisfeldt_genai', 'genaiexp_estz_occscores.csv'), encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            vals[r['soc2010'].strip()] = {'total': C.fnum(r['genaiexp_estz_total']), 'core': C.fnum(r['genaiexp_estz_core']), 'supplemental': C.fnum(r['genaiexp_estz_supplemental'])}
    v18 = to_2018(vals, x10)
    C.stage_csv('x_eisfeldt_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('total', 'float', unit='share 0-1', desc='share of the occupation\'s tasks that generative AI tools can make more productive'),
        C.col('core', 'float', unit='share 0-1', desc='the part of that share coming from core tasks'),
        C.col('supplemental', 'float', unit='share 0-1', desc='the part coming from supplemental tasks'),
    ], [dict(soc=s, **v) for s, v in v18.items()], ['soc'], 'Eisfeldt, Schubert, Taska, Zhang, "Generative AI and Firm Values" (2025), github.com/gschubert/website genaiexp_estz_occscores.csv', '2023-03',
        'Generative AI exposure by occupation, split into core and supplemental tasks', soc_col='soc',
        notes='Measured against GPT-4 level functionality in March 2023. High core exposure with low supplemental exposure is the paper\'s marker for substitution rather than augmentation. SOC 2010 carried to SOC 2018 by averaging.')
    C.register_source('eisfeldt_genai', name='Eisfeldt, Schubert, Taska, Zhang generative AI exposure', url='https://sites.google.com/view/gregorschubert/data',
        gives='Occupation-level generative AI exposure (total, core, supplemental) for 840 SOC 2010 occupations; a firm-level file keyed by Compustat GVKEY',
        license='Academic data, cite the paper', vintage='March 2023 measurement, paper 2025', cadence='static', status='live',
        files=['genaiexp_estz_occscores.csv'], tables=['x_eisfeldt_occ'],
        note='The firm-level file (genaiexp_estz_firmscores.csv, 5,907 firms) is keyed only by GVKEY, which has no keyless link to CIK or name, so it is not staged.')


def dingel():
    tar = repo('dingel_neiman', 'jdingel/DingelNeiman-workathome', 'master')
    vals = {}
    for r in csv.DictReader(text(tar, 'occ_onet_scores/output/occupations_workathome.csv', 'latin-1')):
        vals[r['onetsoccode']] = {'teleworkable': C.fnum(r['teleworkable'])}
    tar.close()
    by = collections.defaultdict(list)
    for code, v in vals.items():
        by[C.soc6(code)].append(v['teleworkable'])
    uni = C.soc_universe()
    x10 = crosswalk_2010()
    v10 = {s: mean(v) for s, v in by.items()}
    rows = []
    for s in sorted(uni):
        if s in v10:
            rows.append({'soc': s, 'teleworkable': v10[s]})
        else:
            got = [v10[c] for c in x10.get(s, ()) if c in v10]
            if got:
                rows.append({'soc': s, 'teleworkable': mean(got)})
    C.stage_csv('x_dingel_neiman_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('teleworkable', 'float', unit='share 0-1', desc='1 when the job can be done entirely from home by the O*NET work context and activity rules, averaged over O*NET-SOC codes'),
    ], rows, ['soc'], 'Dingel and Neiman, "How many jobs can be done at home?" (2020), github.com/jdingel/DingelNeiman-workathome', '2020',
        'Whether the occupation can be done from home: a proxy for work that is already fully mediated by a screen', soc_col='soc',
        notes='Not an AI measure. Built on O*NET-SOC 2010 codes; codes that changed in 2018 are carried through the SOC crosswalk.')
    C.register_source('dingel_neiman', name='Dingel and Neiman work-from-home classification', url='https://github.com/jdingel/DingelNeiman-workathome',
        gives='Teleworkable flag for 968 O*NET-SOC occupations', license='Code GPL-3.0; data derived from O*NET, cite the paper', vintage='2020', cadence='static', status='live',
        files=['repo.tar.gz'], tables=['x_dingel_neiman_occ'])


def workbank():
    hf = 'https://huggingface.co/datasets/SALT-NLP/WORKBank/resolve/main/'
    files = {'expert_ratings/expert_rated_technological_capability.csv': 'expert', 'worker_data/domain_worker_desires.csv': 'worker', 'task_data/task_statement_with_metadata.csv': 'meta', 'README.md': 'readme'}
    for f in files:
        C.fetch('workbank', hf + f, name=f.replace('/', '__'))
    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    with open(C.src_path('workbank', 'expert_ratings__expert_rated_technological_capability.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            a = agg[int(float(r['Task ID']))]
            a['auto'].append(C.fnum(r['Automation Capacity Rating']))
            a['has_e'].append(C.fnum(r['Human Agency Scale Rating']))
            a['phys'].append(C.fnum(r['Physical Action Requirement']))
            a['unc'].append(C.fnum(r['Involved Uncertainty']))
            a['dom'].append(C.fnum(r['Domain Expertise Requirement']))
            a['inter'].append(C.fnum(r['Interpersonal Communication Requirement']))
    with open(C.src_path('workbank', 'worker_data__domain_worker_desires.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            a = agg[int(float(r['Task ID']))]
            a['desire'].append(C.fnum(r['Automation Desire Rating']))
            a['has_w'].append(C.fnum(r['Human Agency Scale Rating']))
            a['security'].append(C.fnum(r['Job Security Rating']))
    soc = {}
    with open(C.src_path('workbank', 'task_data__task_statement_with_metadata.csv'), encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            soc[int(float(r['Task ID']))] = C.soc6(r['O*NET-SOC Code'])
    rows = []
    for tid, a in agg.items():
        rows.append({'task_id': tid, 'soc': soc.get(tid, ''), 'expert_automation_capacity': mean(a['auto']), 'expert_human_agency': mean(a['has_e']), 'n_expert': len([x for x in a['auto'] if x is not None]),
                     'worker_automation_desire': mean(a['desire']), 'worker_human_agency': mean(a['has_w']), 'worker_job_security_concern': mean(a['security']), 'n_worker': len([x for x in a['desire'] if x is not None]),
                     'physical_requirement': mean(a['phys']), 'uncertainty': mean(a['unc']), 'domain_expertise': mean(a['dom']), 'interpersonal': mean(a['inter'])})
    C.stage_csv('x_workbank_task', [
        C.col('task_id', 'int', nullable=False), C.col('soc', 'string'),
        C.col('expert_automation_capacity', 'float', unit='1-5', desc='AI experts: how capable current AI agents are of doing the task; mean rating'),
        C.col('expert_human_agency', 'float', unit='1-5', desc='AI experts: human agency the task requires (H1 fully automated to H5 human essential)'),
        C.col('n_expert', 'int', nullable=False),
        C.col('worker_automation_desire', 'float', unit='1-5', desc='workers in the occupation: how much they want an AI agent to do the task'),
        C.col('worker_human_agency', 'float', unit='1-5', desc='workers: human agency they want to keep'),
        C.col('worker_job_security_concern', 'float', unit='1-5'),
        C.col('n_worker', 'int', nullable=False),
        C.col('physical_requirement', 'float', unit='1-5'), C.col('uncertainty', 'float', unit='1-5'), C.col('domain_expertise', 'float', unit='1-5'), C.col('interpersonal', 'float', unit='1-5'),
    ], rows, ['task_id'], 'Shao et al. (Stanford SALT Lab), WORKBank: Future of Work with AI Agents (huggingface.co/datasets/SALT-NLP/WORKBank)', '2025-01 to 2025-05',
        'Expert-rated capability of AI agents and worker-stated desire for automation on 844 tasks in 104 occupations', soc_col='soc',
        notes='Only task-level means are staged; the per-respondent files are not carried.')
    C.register_source('workbank', name='Stanford WORKBank', url='https://huggingface.co/datasets/SALT-NLP/WORKBank',
        gives='Expert ratings of AI agent capability and 1,500 workers\' automation preferences for 844 O*NET tasks in 104 occupations', license='No license stated on the dataset card; research release, cite arXiv:2506.06576',
        vintage='collected January to May 2025; files 2025-07', cadence='static', status='live', files=[f.replace('/', '__') for f in files], tables=['x_workbank_task'])


def yale():
    u = 'https://budgetlab.yale.edu/sites/default/files/2026-02/TBL-Data-AI-Exposure-What-do-we-know-202602-Updated.xlsx'
    u2 = 'https://budgetlab.yale.edu/sites/default/files/2026-05/TBL-Data-AI-Effects-20260506.xlsx'
    p = C.fetch('yale_budget_lab', u)
    p2 = C.fetch('yale_budget_lab', u2)
    rows = {}
    hdr = None
    for row in C.xlsx_rows(p, 'F1'):
        if hdr is None:
            if row and row[0] == 'SOC2018':
                hdr = True
            continue
        if row and row[0] and re.match(r'^\d{2}-\d{4}$', str(row[0]).strip()):
            rows[str(row[0]).strip()] = {'soc': str(row[0]).strip(), 'pca_score': C.fnum(row[2]), 'zscore_variance': C.fnum(row[3])}
    hdr = None
    for row in C.xlsx_rows(p, 'FA4'):
        if hdr is None:
            if row and row[0] == 'SOC2018':
                hdr = True
            continue
        if row and row[0] and str(row[0]).strip() in rows:
            r = rows[str(row[0]).strip()]
            r.update({'z_aioe': C.fnum(row[1]), 'z_gpt4_beta': C.fnum(row[2]), 'z_human_beta': C.fnum(row[3]), 'z_genai_total': C.fnum(row[4]), 'z_genai_core': C.fnum(row[5]), 'z_applicability': C.fnum(row[6])})
    C.stage_csv('x_yale_occ', [
        C.col('soc', 'string', nullable=False),
        C.col('pca_score', 'float', unit='index', desc='Budget Lab consensus: first principal component of the standardized measures'),
        C.col('zscore_variance', 'float', unit='variance', desc='Budget Lab disagreement: variance of the z-scores across measures'),
        C.col('z_aioe', 'float', unit='z-score', desc='Felten et al. AIOE'), C.col('z_gpt4_beta', 'float', unit='z-score', desc='Eloundou et al. GPT-4 beta'),
        C.col('z_human_beta', 'float', unit='z-score', desc='Eloundou et al. human beta'), C.col('z_genai_total', 'float', unit='z-score', desc='Eisfeldt et al. total'),
        C.col('z_genai_core', 'float', unit='z-score', desc='Eisfeldt et al. core'), C.col('z_applicability', 'float', unit='z-score', desc='Tomlinson et al. applicability'),
    ], list(rows.values()), ['soc'], 'The Budget Lab at Yale, "Labor Market AI Exposure: What Do We Know?" data workbook (February 2026)', '2026-02',
        'An independent published reconciliation of six exposure measures on SOC 2018: consensus and disagreement, kept to check ours against', soc_col='soc')

    series = {'Figure 2': ('employment_share_diff', 'percentage points'), 'Figure 4': ('real_wage_diff', 'percent'), 'Figure A2': ('unemployment_rate_diff', 'percentage points'),
              'Figure A4': ('unemployment_rate_diff_age_16_34', 'percentage points')}
    out = []
    for sheet, (name, unit) in series.items():
        hdr = None
        for row in C.xlsx_rows(p2, sheet):
            if hdr is None:
                if row and row[0] == 'Time':
                    hdr = True
                continue
            if not row or row[0] is None:
                continue
            t = row[0]
            ts = t.strftime('%Y-%m') if hasattr(t, 'strftime') else C.norm_text(t)
            v = C.fnum(row[1])
            if v is None:
                continue
            out.append({'series': name, 'time': ts, 'value': v, 'ci_low': C.fnum(row[2]) if len(row) > 2 else None, 'ci_high': C.fnum(row[3]) if len(row) > 3 else None, 'unit': unit})
    C.stage_csv('x_yale_effects', [
        C.col('series', 'string', desc='employment_share_diff, real_wage_diff, unemployment_rate_diff, unemployment_rate_diff_age_16_34: AI-exposed occupations minus a synthetic control of comparable unexposed ones', nullable=False),
        C.col('time', 'string', desc='month or period label as published', nullable=False),
        C.col('value', 'float', desc='estimated difference'), C.col('ci_low', 'float', desc='95% confidence bound'), C.col('ci_high', 'float'),
        C.col('unit', 'string', nullable=False),
    ], out, ['series', 'time'], 'The Budget Lab at Yale, "What We Do and Don\'t Know About How AI is Affecting the Labor Market" data workbook (May 2026; CPS via IPUMS)', '2026-05',
        'Measured labor-market gap between AI-exposed and comparable unexposed occupations over time: the evidence on whether exposure has shown up in jobs yet')
    C.register_source('yale_budget_lab', name='The Budget Lab at Yale, AI and the labor market', url='https://budgetlab.yale.edu/topic/artificial-intelligence',
        gives='Six exposure measures standardized on SOC 2018 with a PCA consensus and a variance-of-z-scores disagreement (February 2026); synthetic difference-in-differences series for employment share, wages and unemployment of exposed versus unexposed occupations (May 2026)',
        license='Public workbook, cite The Budget Lab at Yale', vintage='exposure workbook 2026-02-23; effects workbook 2026-05-06; tracker page updated 2026-10-14', cadence='monthly check: the tracker updates with each CPS release',
        status='live', files=[u.rsplit('/', 1)[1], u2.rsplit('/', 1)[1]], tables=['x_yale_occ', 'x_yale_effects'],
        note='Table 1 of the effects workbook (worker characteristics) is not read. The October 2026 tracker update publishes charts without a linked workbook.')


def main():
    x10 = crosswalk_2010()
    eloundou(x10)
    felten(x10)
    microsoft()
    ilo(x10)
    eisfeldt(x10)
    dingel()
    workbank()
    yale()
    C.register_source('gpts_are_gpts', name='OpenAI "GPTs are GPTs" data', url='https://github.com/openai/GPTs-are-GPTs',
        gives='Occupation-level alpha, beta, gamma exposure (GPT-4 and human ratings) for 923 O*NET-SOC occupations, exposure and automation labels for 19,265 tasks, and the paper\'s compiled comparison measures (Webb, SML, routine intensity, Frey-Osborne)',
        license='MIT', vintage='ratings March 2023; repository pushed 2025-10-04', cadence='static', status='live', files=['repo.tar.gz'], tables=['x_eloundou_occ', 'x_eloundou_task', 'x_prellm_occ'])


if __name__ == '__main__':
    main()
