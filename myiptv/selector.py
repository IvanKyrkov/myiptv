"""Отбор каналов по критериям: категории, отдельные каналы, исключения, НОВОЕ."""

from collections import Counter, defaultdict


def _allowed(value, allow):
    return (not allow) or (value in allow)


def _group_label(settings, key):
    groups = settings.get("groups") or {}
    return groups.get(key, key)


def _order_map(settings):
    order = settings.get("groups_order")
    if not order:
        order = list((settings.get("groups") or {}).keys())
    return {k: i for i, k in enumerate(order)}


def _resolve_group(rule_group, meta_key, settings, order_idx):
    """Возвращает (group-title, порядковый номер группы) для явного правила channel."""
    groups = settings.get("groups") or {}
    if not rule_group:
        return groups.get(meta_key, meta_key), order_idx.get(meta_key, 900)
    g = str(rule_group).strip()
    low = g.lower()
    if low in groups:
        return groups[low], order_idx.get(low, 900)
    for k, v in groups.items():
        if str(v).lower() == low:
            return v, order_idx.get(k, 900)
    return g, 800


def select(records, criteria, settings, rejected, classifier=None):
    """records — нормализованные записи источников (см. build_myiptv.normalize).

    Возвращает список словарей-записей плейлиста, отсортированных по группам:
      name, group, order, key, ts, meta, is_new, tvg_id, tvg_logo, opts, url, source
    """
    flt = settings.get("filters") or {}
    ts_allow = set(flt.get("timeshift_allow") or [])
    q_allow = set((flt.get("quality_allow") or []))
    q_allow = {str(q).upper() for q in q_allow} if q_allow else set()
    max_streams = int(flt.get("max_streams_per_channel", 2))

    newcfg = settings.get("new_channel") or {}
    new_enabled = bool(newcfg.get("enabled", True))
    new_key = newcfg.get("group", "new")
    new_max_per_run = int(newcfg.get("max_per_run", 50))
    new_max_streams = int(newcfg.get("max_streams_per_channel", 1))
    new_prefix = newcfg.get("name_prefix", "🆕 ")

    inc = set(criteria.categories)
    exc_meta = set(criteria.excludes_meta)
    exc_sub = [s.lower() for s in criteria.excludes_sub]
    order_idx = _order_map(settings)

    # частота имени и число источников по ключу (для canonical и отбора НОВОГО)
    name_counter = defaultdict(Counter)
    src_by_key = defaultdict(set)
    for r in records:
        name_counter[(r["key"], r["ts"])][r["name"]] += 1
        src_by_key[r["key"]].add(r.get("source", ""))

    entries = []
    stream_counts = Counter()   # (key, ts) -> сколько потоков уже взято

    for r in records:
        key = r["key"]
        rule = criteria.channels.get(key)
        is_new = False
        if rule is not None:
            ts_ok = (r["ts"] in rule.timeshifts) if rule.timeshifts is not None \
                else _allowed(r["ts"], ts_allow)
            if not ts_ok:
                continue
            group, order = _resolve_group(rule.group, r["meta"], settings, order_idx)
            cap = max_streams
        else:
            if key in rejected:
                continue
            low_name = r["name"].lower()
            if any(s in low_name for s in exc_sub):
                continue
            if r["meta"] in exc_meta:
                continue
            if not r["in_catalog"]:
                if not new_enabled:
                    continue
                if r["meta"] not in inc and r["meta"] != "other":
                    continue
                if not _allowed(r["ts"], ts_allow):
                    continue
                if not _allowed(r["quality"], q_allow):
                    continue
                group, order = _group_label(settings, new_key), order_idx.get(new_key, 0)
                cap = new_max_streams
                is_new = True
            else:
                if r["meta"] not in inc:
                    continue
                if not _allowed(r["ts"], ts_allow):
                    continue
                if not _allowed(r["quality"], q_allow):
                    continue
                group, order = _group_label(settings, r["meta"]), order_idx.get(r["meta"], 900)
                cap = max_streams

        sk = (key, r["ts"])
        if stream_counts[sk] >= cap:
            continue
        stream_counts[sk] += 1

        canonical = name_counter[(key, r["ts"])].most_common(1)[0][0]
        name = (new_prefix + canonical) if is_new else canonical
        entries.append({
            "name": name,
            "group": group,
            "order": order,
            "key": key,
            "ts": r["ts"],
            "meta": r["meta"],
            "is_new": is_new,
            "tvg_id": r.get("tvg_id", ""),
            "tvg_logo": r.get("tvg_logo", ""),
            "opts": list(r.get("opts") or []),
            "url": r["url"],
            "source": r.get("source", ""),
        })

    # ограничение «не больше N новых каналов за запуск»
    new_keys = {e["key"] for e in entries if e["is_new"]}
    if new_max_per_run > 0 and len(new_keys) > new_max_per_run:
        ranked = sorted(new_keys, key=lambda k: (-len(src_by_key.get(k, ())), k))
        keep = set(ranked[:new_max_per_run])
        entries = [e for e in entries if not e["is_new"] or e["key"] in keep]

    entries.sort(key=lambda e: (e["order"], e["group"], e["name"].lower(), e["key"],
                                e["ts"], e["url"]))
    return entries
