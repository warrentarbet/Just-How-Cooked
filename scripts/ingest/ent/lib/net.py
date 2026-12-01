import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from . import paths

MIN_INTERVAL = 0.55
HOST_INTERVAL = {
    "apply.workable.com": 1.2,
    "query.wikidata.org": 1.2,
    "www.wikidata.org": 0.55,
    "api.gleif.org": 1.1,
    "api.bls.gov": 2.0,
    "data.bls.gov": 1.0,
    "web.archive.org": 1.5,
    "www.dol.gov": 1.0,
    "flag.dol.gov": 1.0,
    "api.census.gov": 0.6,
}
CONTACT_REQUIRED = ("www.bls.gov", "download.bls.gov")
LOCK_DIR = os.path.join(paths.SOURCES, ".hosts")


class Gated(Exception):
    pass


class FetchError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class Response:
    def __init__(self, status, url, headers, body):
        self.status = status
        self.url = url
        self.headers = headers
        self.body = body

    def text(self):
        return self.body.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.body.decode("utf-8", "replace"))


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def declared_agent(host):
    if host == "sec.gov" or host.endswith(".sec.gov"):
        try:
            with open(paths.SEC_GATE, "r", encoding="utf-8") as handle:
                declared = handle.read().strip()
        except OSError:
            declared = ""
        if not declared:
            raise Gated("sec.gov needs a declared contact: " + paths.SEC_GATE + " is absent")
        return declared
    if host in CONTACT_REQUIRED:
        declared = os.environ.get("JHC_BLS_USER_AGENT", "").strip()
        if not declared:
            raise Gated(host + " blocks clients without owner contact information; set JHC_BLS_USER_AGENT to enable")
        return declared
    return None


def _interval(host):
    if host == "sec.gov" or host.endswith(".sec.gov"):
        return 0.15
    return HOST_INTERVAL.get(host, MIN_INTERVAL)


def _parse_headers(raw):
    blocks = [b for b in re.split(r"\r?\n\r?\n", raw.strip()) if b.strip()]
    headers = {}
    if not blocks:
        return headers
    for line in blocks[-1].splitlines()[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return headers


def _curl(url, out_path, agent, headers, method, data, timeout):
    header_path = out_path + ".hdr"
    command = [
        "curl", "-sS", "-L", "--max-redirs", "6", "--compressed",
        "--connect-timeout", "30", "--max-time", str(int(timeout)),
        "-o", out_path, "-D", header_path,
        "-w", "%{http_code}\t%{url_effective}",
    ]
    agent_file = None
    if agent:
        agent_file = out_path + ".agent"
        handle = os.open(agent_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as config:
            config.write('user-agent = "' + agent.replace("\\", "\\\\").replace('"', '\\"') + '"\n')
        command += ["-K", agent_file]
    for key, value in (headers or {}).items():
        command += ["-H", f"{key}: {value}"]
    if method != "GET":
        command += ["-X", method]
    if data is not None:
        command += ["--data-binary", "@-"]
    command.append(url)
    try:
        done = subprocess.run(command, input=data, capture_output=True)
    finally:
        if agent_file and os.path.exists(agent_file):
            os.remove(agent_file)
    try:
        with open(header_path, "r", encoding="latin-1") as handle:
            parsed = _parse_headers(handle.read())
    except OSError:
        parsed = {}
    if os.path.exists(header_path):
        os.remove(header_path)
    if done.returncode != 0:
        return None, url, parsed, done.stderr.decode("utf-8", "replace").strip()
    fields = done.stdout.decode("utf-8", "replace").split("\t")
    status = int(fields[0]) if fields and fields[0].isdigit() else 0
    final = fields[1] if len(fields) > 1 else url
    return status, final, parsed, ""


def _throttled(host, action):
    os.makedirs(LOCK_DIR, exist_ok=True)
    lock_path = os.path.join(LOCK_DIR, re.sub(r"[^a-z0-9.-]", "_", host))
    with open(lock_path, "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            lock.seek(0)
            stamp = lock.read().strip()
            last = float(stamp) if stamp else 0.0
            gap = _interval(host) - (time.time() - last)
            if 0 < gap < 60:
                time.sleep(gap)
            result = action()
            lock.seek(0)
            lock.truncate()
            lock.write(repr(time.time()))
            lock.flush()
            return result
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def download(url, out_path, headers=None, method="GET", data=None, timeout=180, tries=4, ok=(200,)):
    host = urlsplit(url).netloc.lower()
    agent = declared_agent(host)
    wait = 2.0
    failure = None
    for _ in range(tries):
        status, final, parsed, problem = _throttled(host, lambda: _curl(url, out_path, agent, headers, method, data, timeout))
        if status is None:
            failure = FetchError(f"{method} {url}: {problem}")
            time.sleep(wait)
            wait = min(wait * 2, 60)
            continue
        if status in ok:
            return status, final, parsed
        if status in (429, 500, 502, 503, 504):
            retry_after = parsed.get("retry-after", "")
            delay = wait
            if retry_after.isdigit():
                delay = max(delay, min(int(retry_after), 300))
            failure = FetchError(f"{method} {url}: HTTP {status}", status)
            time.sleep(delay)
            wait = min(wait * 2, 120)
            continue
        if os.path.exists(out_path):
            os.remove(out_path)
        raise FetchError(f"{method} {url}: HTTP {status}", status)
    if os.path.exists(out_path):
        os.remove(out_path)
    raise failure or FetchError(f"{method} {url}: failed")


def with_params(url, params):
    if not params:
        return url
    return url + ("&" if "?" in url else "?") + urlencode(params)


def request(url, params=None, headers=None, method="GET", data=None, timeout=90, tries=4, ok=(200,)):
    url = with_params(url, params)
    os.makedirs(LOCK_DIR, exist_ok=True)
    tmp = os.path.join(LOCK_DIR, f"req.{os.getpid()}.{time.monotonic_ns()}.tmp")
    try:
        status, final, parsed = download(url, tmp, headers=headers, method=method, data=data, timeout=timeout, tries=tries, ok=ok)
        with open(tmp, "rb") as handle:
            body = handle.read()
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return Response(status, final, parsed, body)


def meta_path(dest):
    return dest + ".meta.json"


def read_meta(dest):
    try:
        with open(meta_path(dest), "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def is_fresh(dest, max_age_days):
    if not os.path.exists(dest):
        return False
    if max_age_days is None:
        return True
    return (time.time() - os.path.getmtime(dest)) < max_age_days * 86400


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url, dest, max_age_days=None, headers=None, params=None, timeout=600, ok=(200,), quiet=False, method="GET", data=None, tries=4):
    if is_fresh(dest, max_age_days):
        return dest
    url = with_params(url, params)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = f"{dest}.{os.getpid()}.tmp"
    try:
        status, final, parsed = download(url, tmp, headers=headers, method=method, data=data, timeout=timeout, ok=ok, tries=tries)
        size = os.path.getsize(tmp)
        digest = _sha256(tmp)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    meta = {
        "url": final,
        "requested": url,
        "fetched_at": now_iso(),
        "status": status,
        "bytes": size,
        "sha256": digest,
        "last_modified": parsed.get("last-modified"),
        "etag": parsed.get("etag"),
        "content_type": parsed.get("content-type"),
    }
    with open(meta_path(dest), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=1)
    if not quiet:
        sys.stderr.write(f"fetched {size:>12,d}  {url}\n")
    return dest


def fetch_text(url, dest, **kwargs):
    fetch(url, dest, **kwargs)
    with open(dest, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def fetch_json(url, dest, **kwargs):
    fetch(url, dest, **kwargs)
    with open(dest, "r", encoding="utf-8") as handle:
        return json.load(handle)
