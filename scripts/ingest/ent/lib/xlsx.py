import html
import re
import zipfile
from datetime import datetime, timedelta

_SI = re.compile(rb"<si\s*/>|<si>(.*?)</si>", re.S)
_T = re.compile(rb"<t(?:\s[^>]*)?>(.*?)</t>", re.S)
_RPH = re.compile(rb"<rPh.*?</rPh>", re.S)
_ROW = re.compile(rb"<row(?:\s[^>]*?)?(?:/>|>(.*?)</row>)", re.S)
_CELL = re.compile(rb"<c\s([^>]*?)(?:/>|>(.*?)</c>)", re.S)
_REF = re.compile(rb'\br="([A-Z]+)\d+"')
_TYPE = re.compile(rb'\bt="(\w+)"')
_STYLE = re.compile(rb'\bs="(\d+)"')
_V = re.compile(rb"<v(?:\s[^>]*)?>(.*?)</v>", re.S)
_ESC = re.compile(r"_x([0-9A-Fa-f]{4})_")
_BUILTIN_DATES = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))
CHUNK = 8 << 20


def _text(raw):
    value = raw.decode("utf-8", "replace")
    if "&" in value:
        value = html.unescape(value)
    if "_x" in value:
        value = _ESC.sub(lambda m: chr(int(m.group(1), 16)), value)
    return value


def _column_index(letters, cache={}):
    hit = cache.get(letters)
    if hit is None:
        hit = 0
        for byte in letters:
            hit = hit * 26 + (byte - 64)
        hit -= 1
        cache[letters] = hit
    return hit


def _shared_strings(archive):
    names = {n.lower(): n for n in archive.namelist()}
    name = names.get("xl/sharedstrings.xml")
    out = []
    if not name:
        return out
    with archive.open(name) as handle:
        buffer = b""
        while True:
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            buffer += chunk
            end = max(buffer.rfind(b"</si>"), buffer.rfind(b"<si/>"))
            if end < 0:
                continue
            cut = end + 5
            block, buffer = buffer[:cut], buffer[cut:]
            for match in _SI.finditer(block):
                body = match.group(1)
                if not body:
                    out.append("")
                    continue
                if b"<rPh" in body:
                    body = _RPH.sub(b"", body)
                parts = _T.findall(body)
                out.append(_text(parts[0]) if len(parts) == 1 else "".join(_text(p) for p in parts))
    return out


def _date_styles(archive):
    names = {n.lower(): n for n in archive.namelist()}
    name = names.get("xl/styles.xml")
    if not name:
        return set()
    data = archive.read(name).decode("utf-8", "replace")
    custom = {}
    for match in re.finditer(r'<numFmt\s[^>]*?numFmtId="(\d+)"[^>]*?formatCode="([^"]*)"', data):
        custom[int(match.group(1))] = html.unescape(match.group(2))
    for match in re.finditer(r'<numFmt\s[^>]*?formatCode="([^"]*)"[^>]*?numFmtId="(\d+)"', data):
        custom[int(match.group(2))] = html.unescape(match.group(1))
    block = re.search(r"<cellXfs[^>]*>(.*?)</cellXfs>", data, re.S)
    styles = set()
    if not block:
        return styles
    for index, match in enumerate(re.finditer(r"<xf\s([^>]*?)/?>", block.group(1))):
        fmt = re.search(r'numFmtId="(\d+)"', match.group(1))
        if not fmt:
            continue
        fmt_id = int(fmt.group(1))
        if fmt_id in _BUILTIN_DATES:
            styles.add(index)
        elif fmt_id in custom:
            code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", custom[fmt_id]).lower()
            if re.search(r"[dmyhs]", code) and "general" not in code:
                styles.add(index)
    return styles


def sheet_names(path):
    with zipfile.ZipFile(path) as archive:
        return [name for name, _ in _sheets(archive)]


def _sheets(archive):
    workbook = archive.read("xl/workbook.xml").decode("utf-8", "replace")
    rels = archive.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")
    targets = {}
    for match in re.finditer(r"<Relationship\s([^>]*?)/?>", rels):
        attrs = match.group(1)
        rid = re.search(r'Id="([^"]+)"', attrs)
        target = re.search(r'Target="([^"]+)"', attrs)
        if rid and target:
            path = target.group(1)
            path = path.lstrip("/") if path.startswith("/") else "xl/" + path
            targets[rid.group(1)] = path
    out = []
    for match in re.finditer(r"<sheet\s([^>]*?)/?>", workbook):
        attrs = match.group(1)
        name = re.search(r'name="([^"]*)"', attrs)
        rid = re.search(r'r:id="([^"]+)"', attrs)
        if name and rid and rid.group(1) in targets:
            out.append((html.unescape(name.group(1)), targets[rid.group(1)]))
    return out


def excel_date(serial, date1904=False):
    base = datetime(1904, 1, 1) if date1904 else datetime(1899, 12, 30)
    moment = base + timedelta(days=serial)
    if abs(serial - round(serial)) < 1e-9:
        return moment.strftime("%Y-%m-%d")
    return moment.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%S")


def rows(path, sheet=None):
    with zipfile.ZipFile(path) as archive:
        sheets = _sheets(archive)
        if not sheets:
            return
        target = sheets[0][1]
        if isinstance(sheet, int):
            target = sheets[sheet][1]
        elif isinstance(sheet, str):
            target = dict(sheets)[sheet]
        strings = _shared_strings(archive)
        date_styles = _date_styles(archive)
        date1904 = b'date1904="1"' in archive.read("xl/workbook.xml")
        with archive.open(target) as handle:
            buffer = b""
            while True:
                chunk = handle.read(CHUNK)
                if not chunk:
                    break
                buffer += chunk
                end = buffer.rfind(b"</row>")
                if end < 0:
                    continue
                cut = end + 6
                block, buffer = buffer[:cut], buffer[cut:]
                for row_match in _ROW.finditer(block):
                    body = row_match.group(1)
                    if not body:
                        yield []
                        continue
                    values = []
                    position = 0
                    for cell in _CELL.finditer(body):
                        attrs, inner = cell.group(1), cell.group(2)
                        ref = _REF.search(attrs)
                        if ref:
                            position = _column_index(ref.group(1))
                        while len(values) < position:
                            values.append(None)
                        value = None
                        if inner:
                            kind = _TYPE.search(attrs)
                            kind = kind.group(1) if kind else b"n"
                            if kind == b"s":
                                found = _V.search(inner)
                                if found:
                                    value = strings[int(found.group(1))]
                            elif kind == b"inlineStr":
                                parts = _T.findall(inner)
                                value = "".join(_text(p) for p in parts)
                            else:
                                found = _V.search(inner)
                                if found:
                                    value = _text(found.group(1))
                                    if kind == b"n" and date_styles:
                                        style = _STYLE.search(attrs)
                                        if style and int(style.group(1)) in date_styles:
                                            try:
                                                value = excel_date(float(value), date1904)
                                            except (ValueError, OverflowError):
                                                pass
                                    elif kind == b"b":
                                        value = "TRUE" if value == "1" else "FALSE"
                        if len(values) == position:
                            values.append(value)
                        else:
                            values[position] = value
                        position += 1
                    yield values


def dict_rows(path, sheet=None, header_row=0):
    header = None
    for index, row in enumerate(rows(path, sheet)):
        if index < header_row:
            continue
        if header is None:
            header = [str(c).strip() if c is not None else "" for c in row]
            continue
        if len(row) < len(header):
            row = row + [None] * (len(header) - len(row))
        yield dict(zip(header, row))
