"""Опциональная проверка живости L0 (отвечает ли поток) с кэшем результатов."""

import concurrent.futures
import csv
import os
import time
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) MyIPTV/1.0"


def l0_check(url, timeout=8):
    """ok, если поток ответил 200 и отдаёт HLS/DASH/видео."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            head = r.read(4096)
            ctype = (r.headers.get("Content-Type") or "").lower()
            status = r.status
        ok = status == 200 and (
            b"#EXTM3U" in head[:512]
            or b"#EXT-X-" in head[:2048]
            or b"<MPD" in head[:512]
            or "video/" in ctype
            or "mpegurl" in ctype
            or "octet-stream" in ctype
        )
        return bool(ok), status
    except Exception as e:
        return False, type(e).__name__


def load_health(path):
    health = {}
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    url = (r.get("url") or "").strip()
                    if not url:
                        continue
                    try:
                        ts = float(r.get("checked_at") or 0)
                    except ValueError:
                        ts = 0
                    health[url] = (ts, str(r.get("ok", "")).lower() == "true", r.get("status", ""))
        except Exception:
            health = {}
    return health


def save_health(path, health):
    if not path:
        return
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["url", "checked_at", "ok", "status"])
        for url, (ts, ok, status) in sorted(health.items()):
            w.writerow([url, int(ts), "true" if ok else "false", status])


def run_l0(urls, timeout=8, workers=32, cache_path=None, cache_days=3, progress=None):
    """Проверяет URL (параллельно). Возвращает dict url -> ok."""
    health = load_health(cache_path)
    now = time.time()
    ttl = cache_days * 86400
    result = {}
    todo = []
    for u in urls:
        rec = health.get(u)
        if rec and ttl > 0 and now - rec[0] < ttl:
            result[u] = rec[1]
        else:
            todo.append(u)
    if todo:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
            futures = {ex.submit(l0_check, u, timeout): u for u in todo}
            done = 0
            for fut in concurrent.futures.as_completed(futures):
                u = futures[fut]
                ok, status = fut.result()
                result[u] = ok
                health[u] = (now, ok, str(status))
                done += 1
                if progress and done % 100 == 0:
                    progress(done, len(todo))
    if cache_path:
        save_health(cache_path, health)
    return result
