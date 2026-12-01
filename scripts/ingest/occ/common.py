import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import zipfile

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SOURCES = os.path.join(ROOT, 'data', 'sources')
STAGE = os.path.join(ROOT, 'data', 'engine', 'stage', 'occ')
VENDOR = os.path.join(ROOT, 'data', 'vendor')
WORK = os.path.join(ROOT, 'data', 'work')
MANIFEST = os.path.join(STAGE, 'MANIFEST.json')
HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY = os.path.join(HERE, 'sources.json')

UA = 'Mozilla/5.0 (compatible; data-ingest/1.0)'
MIN_GAP = 0.6
WAYBACK_GAP = 1.5
BLS_HOSTS = ('www.bls.gov', 'download.bls.gov', 'data.bls.gov')
BLS_UA_FILE = os.path.join(ROOT, '.bls-user-agent')

_last = {}
_sessions = {}
_fetched = set()


def log(*a):
    sys.stderr.write(' '.join(str(x) for x in a) + '\n')
    sys.stderr.flush()


def today():
    return datetime.date.today().isoformat()


def now_iso():
    return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z'


def session(host):
    s = _sessions.get(host)
    if s is None:
        s = requests.Session()
        ad = requests.adapters.HTTPAdapter(pool_connections=1, pool_maxsize=1, max_retries=0)
        s.mount('https://', ad)
        s.mount('http://', ad)
        s.headers.update({'User-Agent': UA, 'Accept': '*/*', 'Accept-Encoding': 'gzip, deflate'})
        _sessions[host] = s
    return s


def throttle(host, gap=None):
    if gap is None:
        gap = WAYBACK_GAP if host.endswith('archive.org') else MIN_GAP
    t = _last.get(host, 0.0)
    wait = t + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    _last[host] = time.time()


def http_get(url, stream=False, headers=None, timeout=120, tries=5):
    host = urllib.parse.urlsplit(url).netloc
    s = session(host)
    delay = 2.0
    last = None
    for attempt in range(tries):
        throttle(host)
        try:
            r = s.get(url, stream=stream, headers=headers or {}, timeout=timeout, allow_redirects=True)
        except requests.RequestException as e:
            last = e
            log('  retry', attempt + 1, url, repr(e)[:120])
            time.sleep(delay)
            delay = min(delay * 2, 60)
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            ra = r.headers.get('Retry-After')
            wait = delay
            if ra:
                try:
                    wait = max(float(ra), 1.0)
                except ValueError:
                    wait = delay
            r.close()
            last = RuntimeError('HTTP %d' % r.status_code)
            log('  backoff', r.status_code, 'wait', round(wait, 1), url)
            time.sleep(min(wait, 120))
            delay = min(delay * 2, 60)
            continue
        return r
    raise RuntimeError('failed %s: %r' % (url, last))


def meta_path(source):
    return os.path.join(SOURCES, source, '_fetch.json')


def load_meta(source):
    p = meta_path(source)
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_json(path, obj, indent=1):
    tmp = path + '.tmp.%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=indent, ensure_ascii=False, sort_keys=False)
        f.write('\n')
    os.replace(tmp, path)


def save_meta(source, meta):
    os.makedirs(os.path.join(SOURCES, source), exist_ok=True)
    save_json(meta_path(source), meta)


def wayback_snapshot(url):
    r = http_get('https://archive.org/wayback/available?url=' + urllib.parse.quote(url, safe='') + '&timestamp=' + datetime.date.today().strftime('%Y%m%d'))
    try:
        j = r.json()
    except ValueError:
        j = {}
    c = (j.get('archived_snapshots') or {}).get('closest') or {}
    if c.get('available') and c.get('status') == '200':
        return c['timestamp']
    bare = url.split('://', 1)[1]
    r = http_get('https://web.archive.org/cdx/search/cdx?url=' + urllib.parse.quote(bare, safe='') + '&output=json&fl=timestamp,statuscode&filter=statuscode:200&limit=-1')
    try:
        rows = r.json()
    except ValueError:
        rows = []
    if len(rows) > 1:
        return rows[-1][0]
    return None


def fetch(source, url, name=None, refresh=False, headers=None, via=None, timeout=300, snapshot=None, quiet=False):
    d = os.path.join(SOURCES, source)
    os.makedirs(d, exist_ok=True)
    if name is None:
        name = os.path.basename(urllib.parse.urlsplit(url).path) or 'index'
    path = os.path.join(d, name)
    meta = load_meta(source)
    if os.environ.get('OCC_REFRESH') == '1' and (source, name) not in _fetched:
        refresh = True
    if os.path.exists(path) and not refresh and name in meta:
        return path
    if os.environ.get('OCC_OFFLINE') == '1':
        if os.path.exists(path):
            return path
        raise RuntimeError('offline and not cached: ' + url)
    _fetched.add((source, name))
    host = urllib.parse.urlsplit(url).netloc
    real = url
    hdrs = dict(headers or {})
    info = {'url': url}
    if via is None and host in BLS_HOSTS:
        declared = os.environ.get('JHC_BLS_USER_AGENT', '').strip()
        if not declared and os.path.exists(BLS_UA_FILE):
            with open(BLS_UA_FILE, encoding='utf-8') as f:
                declared = f.read().strip()
        if declared:
            hdrs['User-Agent'] = declared
        else:
            via = 'wayback'
    if via == 'wayback':
        ts = snapshot or wayback_snapshot(url)
        if not ts:
            raise RuntimeError('no wayback snapshot for ' + url)
        real = 'https://web.archive.org/web/%sid_/%s' % (ts, url)
        info['via'] = 'web.archive.org'
        info['snapshot'] = ts
    r = http_get(real, stream=True, headers=hdrs, timeout=timeout)
    if r.status_code != 200:
        code = r.status_code
        r.close()
        raise RuntimeError('HTTP %d for %s' % (code, real))
    tmp = path + '.part'
    h = hashlib.sha256()
    n = 0
    with open(tmp, 'wb') as f:
        for chunk in r.iter_content(1 << 16):
            if chunk:
                f.write(chunk)
                h.update(chunk)
                n += len(chunk)
    r.close()
    os.replace(tmp, path)
    info.update({
        'fetched_at': now_iso(),
        'bytes': n,
        'sha256': h.hexdigest(),
        'last_modified': r.headers.get('Last-Modified') or r.headers.get('X-Archive-Orig-Last-Modified'),
        'etag': r.headers.get('ETag'),
        'final_url': r.url,
    })
    meta = load_meta(source)
    meta[name] = info
    save_meta(source, meta)
    if not quiet:
        log('fetched', source + '/' + name, n, 'bytes')
    return path


def fetch_json(source, url, name=None, refresh=False, headers=None):
    p = fetch(source, url, name=name, refresh=refresh, headers=headers)
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def src_path(source, name):
    return os.path.join(SOURCES, source, name)


def src_meta(source, name):
    return load_meta(source).get(name, {})


def fetched_date(source, name):
    m = src_meta(source, name)
    return (m.get('fetched_at') or '')[:10]


def norm_text(s):
    if s is None:
        return ''
    s = str(s).replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def norm_key(s):
    s = unicodedata.normalize('NFKD', str(s or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace('&', ' and ').replace("'", '').replace('’', '').replace('.', '')
    s = re.sub(r'[^a-z0-9]+', ' ', s).strip()
    return s


SOC_RE = re.compile(r'^(\d{2})-?(\d{4})')


def soc6(code):
    if code is None:
        return ''
    m = SOC_RE.match(str(code).strip())
    if not m:
        return ''
    return m.group(1) + '-' + m.group(2)


def fnum(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        if isinstance(v, float) and v != v:
            return None
        return float(v)
    s = str(v).strip().replace(',', '').replace('$', '').replace('%', '')
    if s == '' or s in ('*', '**', '#', '~', '-', '--', 'NA', 'N/A', 'n/a', 'NaN', 'nan', 'None', 'null', 'PrivacySuppressed', 'PS', 'NULL', '.'):
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    if x != x:
        return None
    return x


def fmt(v, nd=4):
    if v is None:
        return ''
    if isinstance(v, bool):
        return '1' if v else '0'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v or v in (float('inf'), float('-inf')):
            return ''
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        s = ('%.' + str(nd) + 'f') % v
        s = s.rstrip('0').rstrip('.')
        return s if s not in ('-0', '') else '0'
    return norm_text(v)


def xlsx_rows(path, sheet=None, min_row=1):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet is None:
            ws = wb.worksheets[0]
        elif isinstance(sheet, int):
            ws = wb.worksheets[sheet]
        else:
            ws = wb[sheet]
        for row in ws.iter_rows(min_row=min_row, values_only=True):
            yield row
    finally:
        wb.close()


def xlsx_sheets(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def zip_text(zpath, member, encoding='utf-8'):
    z = zipfile.ZipFile(zpath)
    return io.TextIOWrapper(z.open(member), encoding=encoding, newline='')


def zip_names(zpath):
    with zipfile.ZipFile(zpath) as z:
        return z.namelist()


def load_manifest():
    if os.path.exists(MANIFEST):
        with open(MANIFEST, encoding='utf-8') as f:
            return json.load(f)
    return {
        'stage': 'occ',
        'owner': 'occupation agent',
        'formats': {
            'csv': 'RFC 4180, UTF-8, LF line ends, header row, comma separated, fields quoted only when needed, no field contains a line break or a tab, an empty field is null',
            'ndjson': 'one JSON object per line, UTF-8, LF line ends, absent or null key is null',
            'json': 'one JSON document, UTF-8',
        },
        'types': {
            'string': 'UTF-8 text',
            'int': 'base-10 integer',
            'float': 'base-10 decimal, at most 6 fractional digits',
            'bool': '1 or 0',
            'date': 'YYYY-MM-DD, or YYYY-MM or YYYY where the source is coarser',
        },
        'universe': {},
        'tables': {},
    }


def save_manifest(m):
    m['generated_at'] = now_iso()
    m['tables'] = dict(sorted(m['tables'].items()))
    save_json(MANIFEST, m, indent=1)


AUTO = {
    'task_id': ('', 'O*NET task id; join onet_tasks.task_id'),
    'unitid': ('', 'IPEDS UNITID of the institution'),
    'year': ('year', ''),
    'rank': ('rank', 'position on the list, 1 is first'),
    'n': ('row', 'running row number'),
    'credlev': ('', 'College Scorecard credential level code'),
    'score': ('', 'headline score as the source reports it'),
    'agent_score': ('score', 'Agent Arena overall score'),
    'std_error': ('', 'standard error of the estimate, in the unit of the estimate'),
    'n_tasks': ('tasks', ''), 'n_runs': ('runs', ''), 'n_models': ('models', ''), 'n_onet': ('O*NET-SOC codes', ''), 'n_occupations': ('occupations', ''),
    'n_measures': ('measures', ''), 'n_expert': ('raters', ''), 'n_worker': ('respondents', ''), 'nem_members': ('occupations', 'SOC occupations sharing the projections code'),
}


def col(name, typ, unit='', desc='', nullable=True):
    if typ in ('int', 'float') and not unit and not desc:
        if name in AUTO:
            unit, desc = AUTO[name]
        elif name.endswith('_low'):
            desc = 'lower bound of the confidence interval of ' + name[:-4]
        elif name.endswith('_high'):
            desc = 'upper bound of the confidence interval of ' + name[:-5]
        elif name.startswith('n_'):
            unit = 'count'
    c = {'name': name, 'type': typ}
    if unit:
        c['unit'] = unit
    if desc:
        c['desc'] = desc
    c['nullable'] = bool(nullable)
    return c


def soc_universe():
    p = os.path.join(STAGE, 'soc.csv')
    out = set()
    if os.path.exists(p):
        with open(p, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                if r['level'] == 'detailed':
                    out.add(r['soc'])
    return out


def oews_universe():
    p = os.path.join(STAGE, 'occupations.csv')
    out = {}
    if os.path.exists(p):
        with open(p, encoding='utf-8', newline='') as f:
            for r in csv.DictReader(f):
                out[r['soc']] = r.get('oews_code') or ''
    return out


def stage_csv(name, columns, rows, key, source, source_date, desc, soc_col=None, notes=None, extra=None, fmt_nd=4, sort=True):
    os.makedirs(STAGE, exist_ok=True)
    path = os.path.join(STAGE, name + '.csv')
    names = [c['name'] for c in columns]
    out = []
    for r in rows:
        if isinstance(r, dict):
            out.append([fmt(r.get(n), fmt_nd) for n in names])
        else:
            out.append([fmt(v, fmt_nd) for v in r])
    if sort:
        ki = [names.index(k) for k in key]
        out.sort(key=lambda r: tuple(r[i] for i in ki))
    tmp = path + '.tmp.%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(names)
        w.writerows(out)
    os.replace(tmp, path)
    entry = {
        'file': name + '.csv',
        'format': 'csv',
        'desc': desc,
        'key': list(key),
        'columns': columns,
        'source': source,
        'source_date': source_date,
        'rows': len(out),
        'bytes': os.path.getsize(path),
    }
    if soc_col:
        si = names.index(soc_col)
        socs = set(r[si] for r in out if r[si])
        entry['coverage'] = coverage(socs, soc_col)
    if notes:
        entry['notes'] = notes
    if extra:
        entry.update(extra)
    m = load_manifest()
    m['tables'][name] = entry
    save_manifest(m)
    log('staged', name + '.csv', len(out), 'rows', entry.get('coverage', ''))
    return path


def stage_ndjson(name, columns, rows, key, source, source_date, desc, soc_col=None, notes=None, extra=None):
    os.makedirs(STAGE, exist_ok=True)
    path = os.path.join(STAGE, name + '.ndjson')
    names = [c['name'] for c in columns]
    tmp = path + '.tmp.%d' % os.getpid()
    n = 0
    socs = set()
    rows = list(rows)
    rows.sort(key=lambda r: tuple(str(r.get(k, '')) for k in key))
    with open(tmp, 'w', encoding='utf-8') as f:
        for r in rows:
            o = {}
            for k in names:
                v = r.get(k)
                if v is None or v == '':
                    continue
                if isinstance(v, float):
                    if v != v:
                        continue
                    v = round(v, 6)
                    if v == int(v) and abs(v) < 1e15:
                        v = int(v)
                if isinstance(v, str):
                    v = norm_text(v)
                o[k] = v
            f.write(json.dumps(o, ensure_ascii=False, separators=(',', ':')) + '\n')
            n += 1
            if soc_col and o.get(soc_col):
                socs.add(o[soc_col])
    os.replace(tmp, path)
    entry = {
        'file': name + '.ndjson',
        'format': 'ndjson',
        'desc': desc,
        'key': list(key),
        'columns': columns,
        'source': source,
        'source_date': source_date,
        'rows': n,
        'bytes': os.path.getsize(path),
    }
    if soc_col:
        entry['coverage'] = coverage(socs, soc_col)
    if notes:
        entry['notes'] = notes
    if extra:
        entry.update(extra)
    m = load_manifest()
    m['tables'][name] = entry
    save_manifest(m)
    log('staged', name + '.ndjson', n, 'rows', entry.get('coverage', ''))
    return path


def stage_json(name, obj, source, source_date, desc, notes=None, extra=None):
    os.makedirs(STAGE, exist_ok=True)
    path = os.path.join(STAGE, name + '.json')
    save_json(path, obj, indent=1)
    entry = {
        'file': name + '.json',
        'format': 'json',
        'desc': desc,
        'key': [],
        'columns': [],
        'source': source,
        'source_date': source_date,
        'rows': len(obj) if isinstance(obj, (list, dict)) else 1,
        'bytes': os.path.getsize(path),
    }
    if notes:
        entry['notes'] = notes
    if extra:
        entry.update(extra)
    m = load_manifest()
    m['tables'][name] = entry
    save_manifest(m)
    log('staged', name + '.json')
    return path


def coverage(socs, soc_col='soc'):
    uni = soc_universe()
    ow = oews_universe()
    det = set(s for s in socs if s in uni)
    out = {'soc_col': soc_col, 'distinct': len(socs)}
    if uni:
        out['soc2018_detailed'] = len(det)
        out['soc2018_detailed_total'] = len(uni)
    if ow:
        priced = set(s for s, c in ow.items() if c)
        out['of_oews_priced'] = len(det & priced)
        out['oews_priced_total'] = len(priced)
    return out


def read_stage(name):
    p = os.path.join(STAGE, name + '.csv')
    if os.path.exists(p):
        with open(p, encoding='utf-8', newline='') as f:
            return list(csv.DictReader(f))
    p = os.path.join(STAGE, name + '.ndjson')
    out = []
    with open(p, encoding='utf-8') as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out


def register_source(sid, **kw):
    reg = {}
    if os.path.exists(REGISTRY):
        with open(REGISTRY, encoding='utf-8') as f:
            reg = json.load(f)
    cur = reg.get(sid, {})
    cur.update(kw)
    reg[sid] = cur
    save_json(REGISTRY, reg, indent=1)


def dir_bytes(source):
    d = os.path.join(SOURCES, source)
    n = 0
    if os.path.isdir(d):
        for base, _, files in os.walk(d):
            for fn in files:
                if fn == '_fetch.json':
                    continue
                n += os.path.getsize(os.path.join(base, fn))
    return n
