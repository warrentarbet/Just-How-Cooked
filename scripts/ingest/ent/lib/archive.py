import json
import os

from . import net


def closest_capture(original_url, before=None):
    query = {"url": original_url}
    if before:
        query["timestamp"] = before
    response = net.request("https://archive.org/wayback/available", params=query)
    snapshot = (response.json().get("archived_snapshots") or {}).get("closest")
    if not snapshot or snapshot.get("status") != "200":
        return None
    return snapshot["timestamp"]


def fetch_capture(original_url, dest, max_age_days=None, before=None):
    if net.is_fresh(dest, max_age_days):
        return dest
    stamp = closest_capture(original_url, before)
    if not stamp:
        raise net.FetchError("no Internet Archive capture of " + original_url)
    net.fetch(f"https://web.archive.org/web/{stamp}id_/{original_url}", dest, max_age_days=max_age_days)
    meta = net.read_meta(dest) or {}
    meta["original_url"] = original_url
    meta["capture"] = stamp
    meta["via"] = "Internet Archive Wayback Machine"
    with open(net.meta_path(dest), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=1)
    return dest


def fetch_official_or_capture(original_url, dest, max_age_days=None):
    if net.is_fresh(dest, max_age_days):
        return dest
    try:
        return net.fetch(original_url, dest, max_age_days=max_age_days)
    except net.Gated:
        return fetch_capture(original_url, dest, max_age_days=max_age_days)
