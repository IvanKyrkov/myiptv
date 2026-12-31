"""Отчёт last_run.md и строка в logs/run.log."""

import os


def _rel(path, root):
    try:
        return os.path.relpath(path, root).replace("\\", "/")
    except Exception:
        return path


def render_report(info):
    lines = ["# MyIPTV: отчёт о сборке", ""]
    lines.append(f"- Время: {info['stamp']}")
    lines.append(f"- Плейлист: `{info['playlist_rel']}`")
    if info.get("status") == "aborted":
        lines.append("- Статус: **плейлист не обновлён** (сработала защита от пустого результата)")
    else:
        lines.append("- Статус: обновлён")
    lines.append(f"- Каналов: {info['channels']}, потоков: {info['streams']}, "
                 f"новых каналов: {info['new_channels']}")
    lines.append(f"- Строк из источников: {info['raw_rows']}, уникальных URL: {info['unique_urls']}")
    lines.append("")

    if info.get("warnings"):
        lines += ["## Предупреждения", ""]
        lines += [f"- {w}" for w in info["warnings"]]
        lines.append("")

    lines += ["## Группы", "", "| Группа | Каналов | Потоков |", "|---|---|---|"]
    for g in info.get("groups", []):
        lines.append(f"| {g['group']} | {g['channels']} | {g['streams']} |")
    lines.append("")

    new = info.get("new_channels_list") or []
    lines += [f"## Новые каналы (группа «{info.get('new_group', 'НОВОЕ')}») — {len(new)}", ""]
    if new:
        for n in new:
            lines.append(f"- {n}")
    else:
        lines.append("- нет")
    lines.append("")

    lines += ["## Источники", "", "| Источник | Статус | Строк | Примечание |", "|---|---|---|---|"]
    for s in info.get("sources", []):
        lines.append(f"| {s['name']} | {s['status']} | {s['rows']} | {s.get('note', '')} |")
    lines.append("")

    if info.get("checker"):
        c = info["checker"]
        lines += ["## Проверка живости (L0)", "",
                  f"Проверено потоков: {c['checked']}, отброшено: {c['dead']}", ""]

    lines.append(f"_Лог: `{info['log_rel']}`; состояние: `{info['state_rel']}`_")
    lines.append("")
    return "\n".join(lines)


def write_report(path, info):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_report(info))


def append_log(path, line):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(line.rstrip("\n") + "\n")
