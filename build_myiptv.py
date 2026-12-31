#!/usr/bin/env python3
"""MyIPTV — самообновляемый парсер личного IPTV-плейлиста.

Запуск вручную:
    python build_myiptv.py
    python build_myiptv.py --config config/settings.json
    python build_myiptv.py --check          # включить проверку живости L0
    python build_myiptv.py --force          # обойти защиту от пустого результата

Наружу ничего не отправляется: только скачиваются источники из settings.json.
"""

import argparse
import json
import os
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from myiptv import checker, fetch, report  # noqa: E402
from myiptv.catalog import load_catalog  # noqa: E402
from myiptv.classify import Classifier, norm_key, quality_of, timeshift_of  # noqa: E402
from myiptv.criteria import load_criteria, load_rejected  # noqa: E402
from myiptv.m3u import format_entry, parse_m3u_text  # noqa: E402
from myiptv.selector import select  # noqa: E402


def safe_console():
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    except Exception:
        pass


def load_settings(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def normalize(rows, catalog, classifier):
    """Записи источников -> нормализованные записи (ключ, таймшифт, качество, мета-класс)."""
    out = []
    seen = set()
    for row in rows:
        url = (row.get("url") or "").strip()
        name = (row.get("name") or "").strip()
        if not url or not name or url in seen:
            continue
        key = norm_key(name)
        if not key:
            continue
        seen.add(url)
        cat = catalog.lookup(key, row.get("tvg_id", ""))
        if cat is not None:
            meta = cat.get("meta") or "other"
            in_catalog = True
        else:
            meta = classifier.classify_name(name, row.get("group", ""))
            in_catalog = False
        out.append({
            "name": name,
            "key": key,
            "ts": timeshift_of(name),
            "quality": quality_of(name),
            "group_src": row.get("group", ""),
            "tvg_id": row.get("tvg_id", ""),
            "tvg_logo": row.get("tvg_logo", ""),
            "opts": row.get("opts") or [],
            "url": url,
            "source": row.get("source", ""),
            "meta": meta,
            "in_catalog": in_catalog,
        })
    return out


def group_stats(entries):
    stats = OrderedDict()
    for e in entries:
        g = stats.setdefault(e["group"], {"group": e["group"], "streams": 0, "_keys": set()})
        g["streams"] += 1
        g["_keys"].add((e["key"], e["ts"]))
    return [{"group": g["group"], "channels": len(g["_keys"]), "streams": g["streams"]}
            for g in stats.values()]


def run(config_path, force_guard=False, check_override=None, quiet=False):
    t0 = time.time()
    config_path = os.path.abspath(config_path)
    root = os.path.dirname(os.path.dirname(config_path))
    cfg = load_settings(config_path)

    def P(p):
        p = str(p or "")
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(root, p))

    out_cfg = cfg.get("output") or {}
    playlist_path = P(out_cfg.get("playlist", "out/MyIPTV.m3u"))
    report_path = P(out_cfg.get("report", "out/last_run.md"))
    state_path = P(out_cfg.get("state", "state/last_run.json"))
    log_path = P(out_cfg.get("log", "logs/run.log"))
    cache_dir = P(cfg.get("cache_dir", "cache"))
    min_keep_ratio = float(out_cfg.get("min_keep_ratio", 0.5))

    stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    warnings = []

    # 1. Каталог, критерии, отклонённые, классификатор
    catalog = load_catalog(P(cfg.get("catalog", "data/catalog.csv")))
    criteria = load_criteria(P(cfg.get("criteria", "config/criteria.csv")))
    rejected = load_rejected(P(cfg.get("rejected", "config/rejected.txt")))
    cl_cfg = cfg.get("classify") or {}
    classifier = Classifier(cl_cfg.get("rules"), cl_cfg.get("group_map"))
    if not catalog.by_key:
        warnings.append("каталог не найден или пуст — все каналы будут считаться новыми")

    # 2. Источники
    src_cfg = cfg.get("sources") or {}
    timeout = int(src_cfg.get("timeout", 30))
    retries = int(src_cfg.get("retries", 1))
    rows, src_stats = [], []
    urls = list(src_cfg.get("urls") or [])
    own = fetch.own_playlist_urls(P(src_cfg.get("own_playlists", "config/own_playlists.csv")))
    urls += [u for _, u in own]
    workers = max(1, int(src_cfg.get("workers", 8)))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        fetched = list(ex.map(lambda u: fetch.fetch_url(u, cache_dir, timeout, retries), urls))
    for u, (text, status, note) in zip(urls, fetched):
        parsed = parse_m3u_text(text, u) if text else []
        rows += parsed
        src_stats.append({"name": u, "status": status, "rows": len(parsed), "note": note})
        if status == "error":
            warnings.append(f"источник недоступен: {u} ({note})")
    for p in fetch.local_sources(P(src_cfg.get("local_dir", "sources"))):
        text = fetch.read_local(p)
        parsed = parse_m3u_text(text, os.path.basename(p))
        rows += parsed
        src_stats.append({"name": os.path.basename(p), "status": "local", "rows": len(parsed), "note": ""})

    # 3. Нормализация и отбор
    records = normalize(rows, catalog, classifier)
    entries = select(records, criteria, cfg, rejected, classifier)

    # 4. Опциональная проверка живости L0
    chk_cfg = cfg.get("checker") or {}
    do_check = bool(chk_cfg.get("enabled", False)) if check_override is None else bool(check_override)
    checker_info = None
    if do_check and entries:
        only_new = bool(chk_cfg.get("only_new", True))
        targets = sorted({e["url"] for e in entries if (not only_new) or e["is_new"]})
        if targets:
            res = checker.run_l0(targets,
                                 timeout=float(chk_cfg.get("timeout", 8)),
                                 workers=int(chk_cfg.get("workers", 32)),
                                 cache_path=P(out_cfg.get("health", "state/health.csv")),
                                 cache_days=float(chk_cfg.get("cache_days", 3)))
            dead = [e for e in entries if e["url"] in res and not res[e["url"]]]
            entries = [e for e in entries if e["url"] not in res or res[e["url"]]]
            checker_info = {"checked": len(targets), "dead": len(dead)}

    if not entries:
        warnings.append("ни один канал не прошёл критерии (или источники пусты)")

    groups = group_stats(entries)
    new_entries = [e for e in entries if e["is_new"]]
    new_names = list(OrderedDict.fromkeys(e["name"] for e in new_entries))
    n_channels = len({(e["key"], e["ts"]) for e in entries})
    n_new_channels = len(new_names)
    new_group = (cfg.get("groups") or {}).get((cfg.get("new_channel") or {}).get("group", "new"), "НОВОЕ")

    # 5. Защита от пустого результата
    prev = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                prev = json.load(f)
        except Exception:
            prev = {}
    prev_streams = int(prev.get("streams") or 0)
    aborted = False
    if not entries:
        aborted = True
    elif prev_streams and prev.get("status") == "ok" and len(entries) < prev_streams * min_keep_ratio \
            and not force_guard:
        aborted = True
        warnings.append(
            f"новый плейлист меньше прошлого более чем в {1 / max(min_keep_ratio, 1e-9):.1f} раза "
            f"({len(entries)} против {prev_streams}) — старый файл оставлен, "
            f"для принудительного обновления запустите с --force")

    # 6. Запись плейлиста
    if not aborted:
        os.makedirs(os.path.dirname(playlist_path), exist_ok=True)
        epg = out_cfg.get("epg_url", "")
        first = "#EXTM3U" + (f' url-tvg="{epg}"' if epg else "") + f' update="{stamp}"'
        second = (f"# MyIPTV: обновлено {stamp} | каналов: {n_channels} | "
                  f"потоков: {len(entries)} | новых: {n_new_channels}")
        lines = [first, second]
        for e in entries:
            lines += format_entry(e["name"], e["group"], e["url"],
                                  e["tvg_id"], e["tvg_logo"], e["opts"])
        tmp = playlist_path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, playlist_path)

    # 7. Состояние, отчёт, лог
    state = {
        "updated": stamp,
        "status": "aborted" if aborted else "ok",
        "streams": len(entries) if not aborted else prev_streams,
        "channels": n_channels if not aborted else prev.get("channels", 0),
        "new": n_new_channels,
        "groups": {g["group"]: g["streams"] for g in groups},
        "playlist": playlist_path,
    }
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    info = {
        "stamp": stamp,
        "status": "aborted" if aborted else "ok",
        "playlist_rel": os.path.relpath(playlist_path, root).replace("\\", "/"),
        "log_rel": os.path.relpath(log_path, root).replace("\\", "/"),
        "state_rel": os.path.relpath(state_path, root).replace("\\", "/"),
        "channels": n_channels,
        "streams": len(entries),
        "new_channels": n_new_channels,
        "new_group": new_group,
        "new_channels_list": new_names,
        "raw_rows": len(rows),
        "unique_urls": len(records),
        "groups": groups,
        "sources": src_stats,
        "warnings": warnings,
        "checker": checker_info,
    }
    report.write_report(report_path, info)
    elapsed = time.time() - t0
    log_line = (f"{stamp} | {'ОТМЕНЕНО' if aborted else 'OK'} | каналов: {n_channels} | "
                f"потоков: {len(entries)} | новых: {n_new_channels} | "
                f"строк: {len(rows)} | {elapsed:.1f}с")
    report.append_log(log_path, log_line)

    if not quiet:
        print(f"[MyIPTV] {stamp}: {log_line.split('|', 1)[1].strip()}")
        for w in warnings:
            print(f"[MyIPTV] ВНИМАНИЕ: {w}")
        if not aborted:
            print(f"[MyIPTV] Плейлист: {playlist_path}")
        print(f"[MyIPTV] Отчёт: {report_path}")
        for g in groups:
            print(f"    {g['group']}: каналов {g['channels']}, потоков {g['streams']}")
    return 0 if not aborted else 3


def main(argv=None):
    safe_console()
    ap = argparse.ArgumentParser(description="MyIPTV: сборка личного плейлиста по критериям")
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "settings.json"),
                    help="путь к settings.json (по умолчанию config/settings.json)")
    ap.add_argument("--check", action="store_true", help="включить проверку живости L0")
    ap.add_argument("--no-check", action="store_true", help="выключить проверку живости L0")
    ap.add_argument("--force", action="store_true", help="обойти защиту от пустого результата")
    ap.add_argument("--quiet", action="store_true", help="меньше вывода в консоль")
    args = ap.parse_args(argv)
    check_override = True if args.check else (False if args.no_check else None)
    return run(args.config, force_guard=args.force, check_override=check_override, quiet=args.quiet)


if __name__ == "__main__":
    sys.exit(main())
