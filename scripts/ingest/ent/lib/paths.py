import os

ROOT = os.environ.get("JHC_ROOT") or os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
SOURCES = os.path.join(ROOT, "data", "sources")
STAGE = os.path.join(ROOT, "data", "engine", "stage", "ent")
FRAGMENTS = os.path.join(STAGE, "_manifest")
SEC_GATE = os.path.join(ROOT, ".sec-user-agent")


def source_dir(name):
    path = os.path.join(SOURCES, name)
    os.makedirs(path, exist_ok=True)
    return path


def stage_path(*parts):
    path = os.path.join(STAGE, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path
