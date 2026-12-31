"""Нормализация имён, таймшифты, качество и определение мета-категории канала."""

import re
import unicodedata

NOISE = re.compile(
    r"\b(fhd|uhd|hd|sd|4k|1080p?|720p?|h\.?26[45]|50\s*fps|backup|opt\d?)\b", re.I)
TS = re.compile(r"\(?\s*[+±]\s*\d{1,2}\s*\)?")
TAGS = re.compile(r"[\[\(\|](ru|rus|рус|ru\d?)[\]\)\|]", re.I)
FOREIGN_SCRIPT = re.compile(
    "[" 
    "\u0530-\u058F"   # армянский
    "\u0600-\u06FF"   # арабский
    "\u0E00-\u0E7F"   # тайский
    "\u3040-\u30FF"   # японский
    "\u3400-\u9FFF"   # китайский
    "\uAC00-\uD7AF"   # корейский
    "]"
)

META_CLASSES = (
    "federal", "news", "movies", "kinozal", "kids", "entertain",
    "edu", "sport", "music", "radio", "region", "foreign", "adult", "other",
)


def norm_text(s):
    """Нижний регистр без эмодзи и лишних пробелов."""
    s = str(s or "").lower()
    s = re.sub(r"[^\w\s+\-]", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def norm_key(s):
    """Ключ канала: имя без качества, таймшифта и языковых меток."""
    s = unicodedata.normalize("NFKD", str(s or "")).lower()
    s = TAGS.sub(" ", s)
    s = TS.sub(" ", s)
    s = NOISE.sub(" ", s)
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def timeshift_of(name):
    """Таймшифт из имени: «Звезда (+4)» -> 4, без сдвига -> 0."""
    m = re.search(r"[+±]\s*(\d{1,2})", str(name or ""))
    return int(m.group(1)) if m else 0


def quality_of(name):
    n = str(name or "").upper()
    if any(k in n for k in ("UHD", "4K")):
        return "UHD"
    if "FHD" in n or "1080" in n:
        return "FHD"
    if "HD" in n or "720" in n:
        return "HD"
    return "SD"


class Classifier:
    """Цепочка: каталог (ключ и tvg-id) -> группа источника -> ключевые слова -> алфавит -> other."""

    def __init__(self, rules=None, group_map=None):
        self.rules = []
        for meta, keywords in (rules or []):
            for kw in keywords:
                kw = str(kw).strip().lower()
                if kw:
                    rx = re.compile(r"(?<!\w)" + re.escape(kw), re.IGNORECASE)
                    self.rules.append((meta, rx))
        self.group_map = []
        for kw, meta in (group_map or {}).items():
            self.group_map.append((norm_text(kw), meta))

    def by_group(self, group):
        g = norm_text(group)
        if not g:
            return None
        for kw, meta in self.group_map:
            if kw and kw in g:
                return meta
        return None

    def by_name(self, name):
        s = str(name or "").lower()
        for meta, rx in self.rules:
            if rx.search(s):
                return meta
        return None

    @staticmethod
    def by_script(name):
        if FOREIGN_SCRIPT.search(str(name or "")):
            return "foreign"
        return None

    def classify_name(self, name, group=""):
        """Мета-класс по имени и группе источника (для каналов вне каталога)."""
        return (
            self.by_group(group)
            or self.by_name(name)
            or self.by_script(name)
            or "other"
        )
