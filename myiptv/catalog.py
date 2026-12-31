"""Каталог известных каналов: ключ/алиасы/tvg-id -> мета-класс."""

import csv
import os


class Catalog:
    def __init__(self, by_key=None, by_tvgid=None):
        self.by_key = by_key or {}
        self.by_tvgid = by_tvgid or {}

    def __len__(self):
        return len(self.by_key)

    def lookup(self, key, tvg_id=""):
        """Возвращает запись каталога (dict: canonical, meta, tvg_id) или None."""
        row = self.by_key.get(key)
        if row is not None:
            return row
        if tvg_id:
            meta = self.by_tvgid.get(tvg_id.lower())
            if meta:
                return {"canonical": "", "meta": meta, "tvg_id": tvg_id}
        return None


def load_catalog(path):
    cat = Catalog()
    if not path or not os.path.exists(path):
        return cat
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = (r.get("key") or "").strip()
            if not key:
                continue
            meta = (r.get("meta") or "other").strip() or "other"
            cat.by_key[key] = {
                "canonical": (r.get("canonical") or "").strip(),
                "meta": meta,
                "tvg_id": (r.get("tvg_id") or "").strip(),
            }
            tid = (r.get("tvg_id") or "").strip().lower()
            if tid:
                cat.by_tvgid.setdefault(tid, meta)
            for alias in (r.get("aliases") or "").split(";"):
                alias = alias.strip()
                if alias:
                    from .classify import norm_key
                    ak = norm_key(alias)
                    if ak and ak not in cat.by_key:
                        cat.by_key[ak] = cat.by_key[key]
    return cat
