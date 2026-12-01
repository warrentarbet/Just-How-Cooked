import csv
import json
import os
import re
import sys

csv.field_size_limit(1 << 30)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
STAGE = os.path.join(ROOT, 'data', 'engine', 'stage', 'occ')
MANIFEST = os.path.join(STAGE, 'MANIFEST.json')

INT = re.compile(r'^-?\d+$')
FLOAT = re.compile(r'^-?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$')
DATE = re.compile(r'^\d{4}(-\d{2}(-\d{2})?)?$')
SOC = re.compile(r'^\d{2}-\d{4}$')

SOC_COLS = ('soc', 'related_soc', 'soc2018')
REFS = [
    ('task_id', 'onet_tasks', 'task_id', ('aei_task', 'aei_task_penetration', 'aei_robot_task', 'x_eloundou_task', 'x_msft_physical_task', 'x_workbank_task')),
    ('nem_code', 'ep_occupations', 'nem_code', ()),
    ('occ_code', 'oews_occ', 'occ_code', ()),
    ('census_code', 'soc_census', 'census_code', ('cps_occ_age', 'acs_major_occ')),
    ('element_id', None, None, ()),
    ('dwa_id', 'onet_dwa', 'dwa_id', ()),
    ('major', None, None, ()),
]
JOINS = [
    ('a national wage (oews_national through occupations.oews_code)', 'occupations', lambda r: r['has_wage'] == '1'),
    ('a 2025-35 projection', 'occupations', lambda r: r['has_projection'] == '1'),
    ('task statements', 'occupations', lambda r: r['has_tasks'] == '1'),
    ('work context', 'occupations', lambda r: r['has_work_context'] == '1'),
    ('its own exposure consensus', 'occupations', lambda r: r['has_exposure'] == '1'),
    ('a cost-test row', 'occupations', lambda r: r['has_cost_test'] == '1'),
    ('Claude usage in at least one period', 'occupations', lambda r: r['has_aei_usage'] == '1'),
    ('a linked degree program', 'occupations', lambda r: r['has_cip'] == '1'),
]


def load(name, entry):
    path = os.path.join(STAGE, entry['file'])
    if entry['format'] == 'csv':
        with open(path, encoding='utf-8', newline='') as f:
            rd = csv.reader(f)
            hdr = next(rd)
            rows = list(rd)
        return hdr, rows
    if entry['format'] == 'ndjson':
        rows = []
        with open(path, encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        return None, rows
    with open(path, encoding='utf-8') as f:
        return None, json.load(f)


def ok_type(v, t):
    if t == 'int':
        return bool(INT.match(v))
    if t == 'float':
        return bool(FLOAT.match(v))
    if t == 'bool':
        return v in ('0', '1')
    if t == 'date':
        return bool(DATE.match(v))
    return True


def main():
    fix = '--fix' in sys.argv
    quiet = '--quiet' in sys.argv
    with open(MANIFEST, encoding='utf-8') as f:
        man = json.load(f)
    tables = man['tables']
    errors = []
    warns = []
    data = {}
    soc_all = set()
    soc_det = set()
    listed = set(e['file'] for e in tables.values()) | {'MANIFEST.json'}
    for fn in sorted(os.listdir(STAGE)):
        if fn not in listed:
            errors.append('file not in manifest: ' + fn)
    for name in sorted(tables):
        e = tables[name]
        path = os.path.join(STAGE, e['file'])
        if not os.path.exists(path):
            errors.append('%s: file missing' % name)
            continue
        for k in ('file', 'format', 'desc', 'key', 'columns', 'source', 'source_date', 'rows'):
            if k not in e:
                errors.append('%s: manifest entry lacks %s' % (name, k))
        try:
            hdr, rows = load(name, e)
        except Exception as ex:
            errors.append('%s: unreadable: %r' % (name, ex))
            continue
        if e['format'] == 'json':
            data[name] = (None, rows)
            if fix:
                e['bytes'] = os.path.getsize(path)
            continue
        cols = e['columns']
        names = [c['name'] for c in cols]
        for c in cols:
            if c.get('type') not in ('string', 'int', 'float', 'bool', 'date'):
                errors.append('%s.%s: unknown type %r' % (name, c['name'], c.get('type')))
            if c['type'] in ('int', 'float') and 'unit' not in c and 'desc' not in c and c['name'] not in ('n', 'rank'):
                warns.append('%s.%s: numeric column with neither unit nor description' % (name, c['name']))
        if e['format'] == 'csv':
            if hdr != names:
                errors.append('%s: header differs from manifest columns: %s' % (name, [x for x in set(hdr) ^ set(names)][:6]))
                continue
            with open(path, encoding='utf-8', newline='') as f:
                physical = sum(1 for _ in f)
            if physical != len(rows) + 1:
                errors.append('%s: %d physical lines for %d records: a field holds a line break' % (name, physical, len(rows)))
            bad = 0
            for ci, c in enumerate(cols):
                t = c['type']
                nullable = c.get('nullable', True)
                for r in rows:
                    if len(r) != len(names):
                        bad += 1
                        continue
                    v = r[ci]
                    if v == '':
                        if not nullable:
                            errors.append('%s.%s: empty value in a non-nullable column' % (name, c['name']))
                            break
                        continue
                    if '\t' in v:
                        errors.append('%s.%s: tab in a field' % (name, c['name']))
                        break
                    if not ok_type(v, t):
                        errors.append('%s.%s: %r is not %s' % (name, c['name'], v[:40], t))
                        break
            if bad:
                errors.append('%s: %d rows with the wrong number of fields' % (name, bad))
            dict_rows = [dict(zip(names, r)) for r in rows]
        else:
            dict_rows = [{k: ('' if v is None else str(v)) for k, v in r.items()} for r in rows]
            for r in rows:
                extra = set(r) - set(names)
                if extra:
                    errors.append('%s: keys not in manifest: %s' % (name, sorted(extra)[:5]))
                    break
        if len(rows) != e['rows']:
            (warns if fix else errors).append('%s: %d rows on disk, manifest says %d' % (name, len(rows), e['rows']))
        key = e.get('key') or []
        if key:
            seen = set()
            dup = 0
            for r in dict_rows:
                k = tuple(r.get(x, '') for x in key)
                if k in seen:
                    dup += 1
                seen.add(k)
            if dup:
                errors.append('%s: %d duplicate keys on %s' % (name, dup, key))
        data[name] = (names, dict_rows)
        if fix:
            e['rows'] = len(rows)
            e['bytes'] = os.path.getsize(path)

    if 'soc' in data:
        for r in data['soc'][1]:
            soc_all.add(r['soc'])
            if r['level'] == 'detailed':
                soc_det.add(r['soc'])
    agg = set()
    if 'oews_occ' in data:
        agg = set(r['occ_code'] for r in data['oews_occ'][1])
    priced = set()
    if 'occupations' in data:
        priced = set(r['soc'] for r in data['occupations'][1] if r['oews_code'])
    cover = []
    for name in sorted(data):
        names, rows = data[name]
        if not names:
            continue
        for col in SOC_COLS:
            if col not in names:
                continue
            vals = set(r[col] for r in rows if r.get(col))
            unknown = [v for v in vals if v not in soc_all and v not in agg and v != '00-0000']
            if unknown:
                malformed = [v for v in unknown if not SOC.match(v)]
                if malformed:
                    errors.append('%s.%s: %d malformed codes, e.g. %s' % (name, col, len(malformed), malformed[:3]))
                else:
                    warns.append('%s.%s: %d codes not in SOC 2018 (legacy O*NET or 2010 codes), e.g. %s' % (name, col, len(unknown), sorted(unknown)[:3]))
            if col == 'soc':
                det = vals & soc_det
                cover.append((name, len(det), len(det & priced), len(rows)))
                e = tables[name]
                cov = {'soc_col': 'soc', 'distinct': len(vals), 'soc2018_detailed': len(det), 'soc2018_detailed_total': len(soc_det), 'of_oews_priced': len(det & priced), 'oews_priced_total': len(priced)}
                if fix:
                    e['coverage'] = cov
                elif e.get('coverage') and (e['coverage'].get('soc2018_detailed') != len(det) or e['coverage'].get('of_oews_priced') != len(det & priced)):
                    errors.append('%s: manifest coverage %s differs from the file (%d detailed, %d priced)' % (name, {k: e['coverage'].get(k) for k in ('soc2018_detailed', 'of_oews_priced')}, len(det), len(det & priced)))
    for col, target, tcol, legacy_ok in REFS:
        if not target or target not in data:
            continue
        valid = set(r[tcol] for r in data[target][1])
        for name in sorted(data):
            names, rows = data[name]
            if not names or name == target or col not in names:
                continue
            vals = set(r[col] for r in rows if r.get(col))
            missing = vals - valid
            if col == 'occ_code':
                missing = set()
            missing.discard('0000')
            if missing:
                msg = '%s.%s: %d of %d values not in %s.%s, e.g. %s' % (name, col, len(missing), len(vals), target, tcol, sorted(missing)[:3])
                (warns if name in legacy_ok else errors).append(msg)
    if 'occupations' in data and 'oews_national' in data:
        nat = set(r['occ_code'] for r in data['oews_national'][1])
        miss = [r['soc'] for r in data['occupations'][1] if r['oews_code'] and r['oews_code'] not in nat]
        if miss:
            errors.append('occupations.oews_code: %d codes absent from oews_national' % len(miss))
        ep = set(r['nem_code'] for r in data['ep_occupations'][1]) if 'ep_occupations' in data else set()
        miss = [r['soc'] for r in data['occupations'][1] if r['nem_code'] and r['nem_code'] not in ep]
        if miss:
            errors.append('occupations.nem_code: %d codes absent from ep_occupations' % len(miss))
    if 'oews_metro' in data and 'oews_areas' in data:
        areas = set(r['area'] for r in data['oews_areas'][1])
        miss = set(r['area'] for r in data['oews_metro'][1]) - areas
        if miss:
            errors.append('oews_metro.area: %d areas absent from oews_areas' % len(miss))
        if 'oflc_wage_levels' in data:
            miss = set(r['area'] for r in data['oflc_wage_levels'][1]) - areas
            if miss:
                errors.append('oflc_wage_levels.area: %d areas absent from oews_areas' % len(miss))
    if 'cip_nyfed' in data and 'nyfed_majors' in data:
        majors = set(r['major'] for r in data['nyfed_majors'][1])
        for name in ('cip_nyfed', 'acs_major_occ', 'acs_major'):
            if name in data:
                miss = set(r['major'] for r in data[name][1]) - majors
                if miss:
                    errors.append('%s.major: %s not in nyfed_majors' % (name, sorted(miss)[:3]))

    if fix:
        man['tables'] = dict(sorted(tables.items()))
        tmp = MANIFEST + '.tmp.%d' % os.getpid()
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(man, f, indent=1, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, MANIFEST)

    out = []
    out.append('stage: %s' % STAGE)
    out.append('tables: %d, rows: %d, bytes: %d' % (len(tables), sum(e.get('rows', 0) for e in tables.values()), sum(e.get('bytes', 0) for e in tables.values())))
    out.append('universe: %d SOC 2018 detailed occupations, %d priced by OEWS' % (len(soc_det), len(priced)))
    out.append('')
    out.append('joins: of %d occupations, how many have' % len(soc_det))
    if 'occupations' in data:
        occ = data['occupations'][1]
        for label, _, fn in JOINS:
            out.append('  %4d  %s' % (sum(1 for r in occ if fn(r)), label))
        for n in range(8):
            c = sum(1 for r in occ if r['n_exposure_measures'] == str(n))
            if c:
                out.append('  %4d  exactly %d of the 7 language-model exposure measures' % (c, n))
    if 'exposure_occ' in data:
        ex = data['exposure_occ'][1]
        ms = [c for c in data['exposure_occ'][0] if c.endswith('_pct') and not c.startswith('consensus')]
        out.append('')
        out.append('exposure measures: occupations covered')
        for m in ms:
            out.append('  %4d  %s' % (sum(1 for r in ex if r[m]), m[:-4]))
        out.append('  %4d  consensus (theory and usage both present)' % sum(1 for r in ex if r['consensus']))
        out.append('  %4d  consensus_filled (own, partial or group fallback)' % sum(1 for r in ex if r['consensus_filled']))
    if 'oews_state' in data and 'occupations' in data:
        code = {r['soc']: r['oews_code'] for r in data['occupations'][1]}
        st = {}
        for r in data['oews_state'][1]:
            if r['h_median'] or r['a_median']:
                st.setdefault(r['occ_code'], set()).add(r['state'])
        ma = {}
        for r in data['oews_metro'][1]:
            if r['h_median'] or r['a_median']:
                ma.setdefault(r['occ_code'], set()).add(r['area'])
        ns = [len(st.get(code[s], ())) for s in soc_det if code.get(s)]
        nm = [len(ma.get(code[s], ())) for s in soc_det if code.get(s)]
        out.append('')
        out.append('wages by place: of %d priced occupations' % len(ns))
        out.append('  %4d  have a wage in at least one state; median %d states' % (sum(1 for x in ns if x), sorted(ns)[len(ns) // 2]))
        out.append('  %4d  have a wage in at least one metro or nonmetro area; median %d areas' % (sum(1 for x in nm if x), sorted(nm)[len(nm) // 2]))
    if 'cost_test_task' in data:
        ct = data['cost_test_task'][1]
        out.append('')
        out.append('cost test: of %d tasks' % len(ct))
        out.append('  %5d  have a human-time estimate' % sum(1 for r in ct if r['hours_per_occurrence']))
        out.append('  %5d  are agent-feasible (not physical)' % sum(1 for r in ct if r['agent_feasible'] == '1'))
        out.append('  %5d  have a cost ratio at the frontier tier' % sum(1 for r in ct if r['cost_ratio_frontier']))
        out.append('  %5d  fit the measured 80%% horizon in one occurrence' % sum(1 for r in ct if r['fits_h80'] == '1' and r['agent_feasible'] == '1'))
    if not quiet:
        out.append('')
        out.append('coverage by table (distinct detailed SOC, of which priced, rows)')
        for name, a, b, n in sorted(cover):
            out.append('  %-26s %4d %4d %8d' % (name, a, b, n))
    out.append('')
    for w in warns:
        out.append('warn: ' + w)
    for e in errors:
        out.append('ERROR: ' + e)
    out.append('%d errors, %d warnings' % (len(errors), len(warns)))
    sys.stdout.write('\n'.join(out) + '\n')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
