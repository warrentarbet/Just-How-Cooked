import unicodedata

_DROP = set("'‘’ʼ`´.")
_cache = {}


def normalize(value):
    if value is None:
        return ""
    text = str(value)
    hit = _cache.get(text)
    if hit is not None:
        return hit
    decomposed = unicodedata.normalize("NFKD", text.lower())
    out = []
    for ch in decomposed:
        if ch.isascii():
            if ch.isalnum():
                out.append(ch)
            elif ch == "&":
                out.append(" and ")
            elif ch in _DROP:
                continue
            else:
                out.append(" ")
            continue
        cat = unicodedata.category(ch)
        lead = cat[0]
        if lead == "M":
            continue
        if ch in _DROP:
            continue
        if lead == "L" or lead == "N":
            out.append(ch)
        else:
            out.append(" ")
    result = " ".join("".join(out).split())
    if len(_cache) > 500000:
        _cache.clear()
    _cache[text] = result
    return result
