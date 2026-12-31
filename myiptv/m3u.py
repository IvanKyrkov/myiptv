"""Разбор и запись M3U: кодировки, склеенные строки, #EXTVLCOPT/#KODIPROP/#EXTHTTP."""

import re

NOHASH = re.compile(
    r"^(EXTINF|EXTGRP|EXTVLCOPT|EXTHTTP|KODIPROP|EXTM3U|EXT-X-|EXTIMG|PLAYLIST)", re.I)
ATTR = re.compile(r'([\w-]+)\s*=\s*"([^"]*)"')
URL_RE = re.compile(r"^(?:https?|rtmp|rtmps|rtsp|rtsps|udp|mms|mmsh|rtp)://", re.I)
OPTS_PREFIX = ("#EXTVLCOPT", "#KODIPROP", "#EXTHTTP")


def clean(s):
    return str(s or "").replace("\ufeff", "").strip()


def decode_bytes(raw):
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def logical_lines(text):
    """Поток строк: склеенные строки (URL без перевода строки перед #EXTINF) разлепляются."""
    out = []
    for raw in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        s = clean(raw)
        if not s:
            continue
        if s.startswith("#"):
            out.append(s)
            continue
        if NOHASH.match(s):
            if out and out[-1].endswith("#"):
                out[-1] = out[-1][:-1].rstrip()
            out.append("#" + s)
            continue
        if URL_RE.match(s):
            idx = s.upper().find("#EXTINF", 1)
            if idx > 0:
                out.append(s[:idx])
                out.append(s[idx:])
            else:
                out.append(s)
            continue
        # обычный текст: либо продолжение склеенной строки, либо мусор
        if out and not URL_RE.match(out[-1]) and not out[-1].startswith("#EXTINF"):
            out[-1] += " " + s
        elif out and out[-1].startswith("#EXTINF") and not _extinf_has_name(out[-1]):
            out[-1] += " " + s
    return out


def _extinf_has_name(line):
    q = False
    for ch in line:
        if ch == '"':
            q = not q
        elif ch == "," and not q:
            return True
    return False


def split_name(payload):
    q = False
    for i, ch in enumerate(payload):
        if ch == '"':
            q = not q
        elif ch == "," and not q:
            return payload[:i], payload[i + 1:].strip()
    return payload, ""


def parse_m3u_text(text, source=""):
    """Возвращает список каналов-словарей: name, group, tvg_id, tvg_logo, opts(list), url, source.

    Ссылка без #EXTINF получает имя предыдущего канала (обычно это резервный поток того же канала).
    """
    rows = []
    cur = None
    opts = []
    grp = ""
    last_name = ""
    last_group = "Без группы"
    for line in logical_lines(text):
        up = line.upper()
        if up.startswith("#EXTINF"):
            m = re.match(r"^#EXTINF\s*:\s*(-?\d+(?:\.\d+)?)?(.*)$", line, re.I | re.S)
            payload = m.group(2) if m else ""
            attr_part, name = split_name(payload)
            attrs = {k.lower(): v for k, v in ATTR.findall(attr_part)}
            cur = {
                "name": clean(name) or clean(attrs.get("tvg-name", "")),
                "group": clean(attrs.get("group-title") or attrs.get("tvg-group") or ""),
                "tvg_id": clean(attrs.get("tvg-id", "")),
                "tvg_logo": clean(attrs.get("tvg-logo", "")),
                "opts": [],
                "url": "",
                "source": source,
            }
            opts = []
        elif up.startswith("#EXTGRP"):
            grp = clean(line.split(":", 1)[-1])
            if cur is not None and not cur["group"]:
                cur["group"] = grp
        elif up.startswith(OPTS_PREFIX):
            opts.append(line)
        elif line.startswith("#"):
            continue
        elif URL_RE.match(line):
            if cur is None:
                cur = {
                    "name": last_name,
                    "group": grp or last_group,
                    "tvg_id": "",
                    "tvg_logo": "",
                    "opts": [],
                    "url": "",
                    "source": source,
                }
            cur["url"] = line
            cur["opts"] = list(opts)
            if not cur["name"]:
                cur["name"] = last_name
            if cur["name"]:
                last_name = cur["name"]
                last_group = cur["group"] or last_group
            rows.append(cur)
            cur = None
            opts = []
    return rows


def _esc(v):
    return re.sub(r'[\r\n"]', " ", str(v or "")).strip()


def format_extinf(name, group, tvg_id="", tvg_logo=""):
    attrs = ""
    if tvg_id:
        attrs += f' tvg-id="{_esc(tvg_id)}"'
    if tvg_logo:
        attrs += f' tvg-logo="{_esc(tvg_logo)}"'
    attrs += f' group-title="{_esc(group)}"'
    return f"#EXTINF:-1{attrs},{_esc(name)}"


def format_entry(name, group, url, tvg_id="", tvg_logo="", opts=None):
    lines = [format_extinf(name, group, tvg_id, tvg_logo)]
    for o in (opts or []):
        o = clean(o)
        if o:
            lines.append(o)
    lines.append(url)
    return lines
