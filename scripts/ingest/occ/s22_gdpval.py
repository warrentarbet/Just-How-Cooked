import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

HF = 'https://huggingface.co/datasets/openai/gdpval/resolve/main/'
FILES = {'README.md': 'README.md', 'data/train-00000-of-00001.parquet': 'data__train-00000-of-00001.parquet'}


def main():
    import pyarrow.parquet as pq
    for remote, local in FILES.items():
        C.fetch('gdpval', HF + remote, name=local)
    rows = pq.read_table(C.src_path('gdpval', FILES['data/train-00000-of-00001.parquet'])).to_pylist()
    by_title = {}
    for r in C.read_stage('soc'):
        if r['level'] == 'detailed':
            by_title[C.norm_key(r['title'])] = r['soc']
    for r in C.read_stage('onet_occupations'):
        by_title.setdefault(C.norm_key(r['title']), r['soc'])
    for r in C.read_stage('oews_occ'):
        if r['is_aggregate'] == '1':
            by_title.setdefault(C.norm_key(r['title']), r['occ_code'])
    agg = collections.defaultdict(lambda: {'n': 0, 'chars': 0, 'refs': 0, 'points': 0.0, 'sectors': set()})
    for r in rows:
        a = agg[r['occupation']]
        a['n'] += 1
        a['chars'] += len(r['prompt'] or '')
        a['refs'] += len(r['reference_files'] or [])
        a['sectors'].add(r['sector'])
        try:
            rub = json.loads(r['rubric_json'] or '[]')
            a['points'] += sum(abs(x.get('score') or 0) for x in rub if isinstance(x, dict))
        except ValueError:
            pass
    out = []
    miss = []
    for occ, a in agg.items():
        soc = by_title.get(C.norm_key(occ), '')
        if not soc:
            miss.append(occ)
        out.append({'occupation': occ, 'soc': soc, 'sector': '; '.join(sorted(a['sectors'])), 'n_tasks': a['n'], 'prompt_chars_mean': a['chars'] / a['n'],
                    'reference_files_mean': a['refs'] / a['n'], 'rubric_points_mean': a['points'] / a['n']})
    if miss:
        C.log('GDPval occupations without a SOC match:', miss)
    C.stage_csv('gdpval_occ', [
        C.col('occupation', 'string', nullable=False),
        C.col('soc', 'string', desc='SOC 2018 code matched by title (an OEWS aggregate code where the title is one)'),
        C.col('sector', 'string', desc='industry sector the tasks were drawn from'),
        C.col('n_tasks', 'int', unit='tasks', nullable=False),
        C.col('prompt_chars_mean', 'float', unit='characters'), C.col('reference_files_mean', 'float', unit='files'),
        C.col('rubric_points_mean', 'float', unit='points', desc='mean total points in the grading rubric'),
    ], out, ['occupation'], 'OpenAI GDPval gold subset (huggingface.co/datasets/openai/gdpval), 220 tasks in 44 occupations', '2026-02-10',
        'The 44 occupations whose real work deliverables are in GDPval: where "can a model produce this deliverable" has been tested against human experts', soc_col='soc',
        notes='The dataset holds the tasks, not model results. Model win rates against the human experts are in epoch_benchmarks (benchmark GDPval), overall and not by occupation.')
    C.register_source('gdpval', name='OpenAI GDPval', url='https://huggingface.co/datasets/openai/gdpval',
        gives='220 expert-written work deliverables with prompts, reference files and rubrics across 44 occupations in nine sectors',
        license='No license stated on the dataset card; released for evaluation, carries a canary string', vintage='gold subset, last modified 2026-02-10', cadence='static', status='live',
        files=list(FILES.values()), tables=['gdpval_occ'],
        note='Only the 1.9 MB task table is fetched; the 337 MB of reference and deliverable files are not. Prompts are not staged.')


if __name__ == '__main__':
    main()
