"""Загрузка источников: URL (с кэшем последней удачной копии) и локальные файлы."""

import hashlib
import os
import ssl
import time
import urllib.request

from .m3u import decode_bytes

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MyIPTV/1.0"


def _cache_path(cache_dir, url):
    h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    name = os.path.basename(url.split("?")[0]) or "source"
    if not name.lower().endswith((".m3u", ".m3u8", ".txt")):
        name += ".m3u"
    return os.path.join(cache_dir, f"{h}_{name}")


def _download(url, timeout, retries):
    last = None
    for attempt in range(retries + 1):
        for verify in (True, False):
            try:
                ctx = None
                if not verify:
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                    return r.read()
            except Exception as e:  # сеть, таймаут, сертификат...
                last = e
                continue
    raise last


def fetch_url(url, cache_dir, timeout=30, retries=1):
    """Возвращает (text, status, note). status: ok | cache | error."""
    os.makedirs(cache_dir, exist_ok=True)
    cp = _cache_path(cache_dir, url)
    try:
        raw = _download(url, timeout, retries)
        if raw and len(raw) > 20:
            with open(cp, "wb") as f:
                f.write(raw)
            return decode_bytes(raw), "ok", f"{len(raw)} байт"
    except Exception as e:
        note = f"{type(e).__name__}: {e}"
        if os.path.exists(cp):
            with open(cp, "rb") as f:
                raw = f.read()
            return decode_bytes(raw), "cache", "источник недоступен, взята прошлая копия: " + note
        return "", "error", note
    note = "пустой ответ"
    if os.path.exists(cp):
        with open(cp, "rb") as f:
            return decode_bytes(f.read()), "cache", "пустой ответ, взята прошлая копия"
    return "", "error", note


def read_local(path):
    with open(path, "rb") as f:
        return decode_bytes(f.read())


def own_playlist_urls(path):
    """Список своих плейлистов из CSV (колонки name,url,enabled)."""
    import csv
    out = []
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            en = str(r.get("enabled", "1")).strip().lower()
            url = (r.get("url") or "").strip()
            if url and en in ("1", "true", "yes", "да"):
                out.append((r.get("name") or url, url))
    return out


def local_sources(local_dir):
    if not local_dir or not os.path.isdir(local_dir):
        return []
    out = []
    for name in sorted(os.listdir(local_dir)):
        p = os.path.join(local_dir, name)
        if os.path.isfile(p) and name.lower().endswith((".m3u", ".m3u8", ".txt")):
            out.append(p)
    return out
