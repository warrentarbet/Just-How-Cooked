import re

from .norm import normalize

LEGAL = {
    "inc", "incorporated", "corp", "corporation", "co", "company", "llc", "llp", "lllp", "lp", "ltd", "limited", "plc", "pllc", "pc", "pa", "na", "sa", "ag",
    "gmbh", "nv", "bv", "sarl", "spa", "srl", "oy", "ab", "as", "kk", "pte", "pty", "ulc", "lc", "psc", "pbc", "se", "chartered", "cooperative", "coop", "trust",
}
LEGAL_PHRASES = [("l", "l", "c"), ("l", "l", "p"), ("l", "p"), ("p", "c"), ("n", "a"), ("s", "a"), ("p", "l", "c")]
LOOSE = {"usa", "us", "america", "americas", "international", "intl", "worldwide", "global", "holdings", "holding", "group", "enterprises", "enterprise"}
LOOSE_PHRASES = [("north", "america"), ("of", "america"), ("u", "s"), ("u", "s", "a"), ("united", "states")]
PAREN = re.compile(r"[\(\[][^\)\]]*[\)\]]")
DBA = re.compile(r"\s+(?:d\s*/?\s*b\s*/?\s*a|doing business as|dba|a/k/a|aka|f/k/a|fka|formerly known as|formerly)\b.*$", re.I)


DOTCOM = re.compile(r"(?<=[A-Za-z0-9]{2})\.(com|net|org|io|ai|co|tv|fm)\b", re.I)


def base_tokens(name):
    text = PAREN.sub(" ", str(name or ""))
    text = DBA.sub("", text)
    text = DOTCOM.sub(r" \1", text)
    tokens = normalize(text).split()
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    return tokens


def _strip_tail(tokens, singles, phrases, keep=1):
    changed = True
    while changed and len(tokens) > keep:
        changed = False
        for phrase in phrases:
            width = len(phrase)
            if len(tokens) - width >= keep and tuple(tokens[-width:]) == phrase:
                tokens = tokens[:-width]
                changed = True
                break
        if not changed and tokens[-1] in singles and len(tokens) - 1 >= keep:
            tokens = tokens[:-1]
            changed = True
        if not changed and len(tokens) > keep + 0 and tokens[-1] == "and":
            tokens = tokens[:-1]
            changed = True
    return tokens


def strict_tokens(name):
    return _strip_tail(base_tokens(name), LEGAL, LEGAL_PHRASES)


def strict_key(name):
    return " ".join(strict_tokens(name))


def loose_key(name):
    tokens = strict_tokens(name)
    previous = None
    while previous != tokens:
        previous = tokens
        tokens = _strip_tail(tokens, LOOSE, LOOSE_PHRASES)
        tokens = _strip_tail(tokens, LEGAL, LEGAL_PHRASES)
    return " ".join(tokens)


def dba_name(name):
    match = re.search(r"\b(?:d\s*/?\s*b\s*/?\s*a|doing business as|dba)\b\s*(.+)$", str(name or ""), re.I)
    return match.group(1).strip() if match else ""


def is_prefix(short_tokens, long_tokens):
    return len(short_tokens) < len(long_tokens) and list(long_tokens[:len(short_tokens)]) == list(short_tokens)
