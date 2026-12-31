"""Критерии отбора: config/criteria.csv (категории, отдельные каналы, исключения) и rejected.txt."""

import csv
import os

from .classify import META_CLASSES, norm_key

RULE_TYPES = ("category", "channel", "exclude")


class ChannelRule:
    def __init__(self, key, name, group="", timeshifts=None, pin=False, note=""):
        self.key = key
        self.name = name
        self.group = group
        self.timeshifts = timeshifts
        self.pin = pin
        self.note = note


class Criteria:
    def __init__(self):
        self.categories = []          # мета-классы, которые берём целиком
        self.channels = {}            # norm_key -> ChannelRule
        self.excludes_meta = set()    # исключённые мета-классы
        self.excludes_sub = []        # подстроки в имени канала

    def add_category(self, meta):
        meta = meta.strip().lower()
        if meta not in self.categories:
            self.categories.append(meta)

    def add_exclude(self, value):
        v = value.strip().lower()
        if not v:
            return
        if v in META_CLASSES:
            self.excludes_meta.add(v)
        else:
            self.excludes_sub.append(v)

    def add_channel(self, name, group="", timeshifts=None, pin=False, note=""):
        name = name.strip()
        key = norm_key(name)
        if not key:
            return
        self.channels[key] = ChannelRule(key, name, group.strip(), timeshifts, pin, note)


def parse_timeshifts(s):
    s = str(s or "").strip()
    if not s:
        return None
    out = []
    for part in s.replace(",", ";").replace(" ", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))
        except ValueError:
            pass
    return tuple(out) if out else None


def load_criteria(path):
    cr = Criteria()
    if not path or not os.path.exists(path):
        return cr
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            typ = row.get("type", "").lower()
            value = row.get("value", "")
            if not typ or typ.startswith("#") or not value:
                continue
            if typ == "category":
                cr.add_category(value)
            elif typ == "channel":
                pin = row.get("pin", "").lower() in ("1", "true", "yes", "да")
                cr.add_channel(value, row.get("group", ""),
                               parse_timeshifts(row.get("timeshift", "")), pin,
                               row.get("note", ""))
            elif typ == "exclude":
                cr.add_exclude(value)
    return cr


def load_rejected(path):
    out = set()
    if not path or not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            k = norm_key(line)
            if k:
                out.add(k)
    return out
