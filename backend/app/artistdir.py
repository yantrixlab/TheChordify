"""The artists of the whole world, for browsing the home page's Artists grid by region, country and language, and by name.

Two sources, put together here:

* YouTube Music's artist chart of every country it has one for (about 70 charts of 40, some 1,500 different artists). Fetched in the
  background once a day, saved through `save` so a freshly deployed server has them at once;
* artist_picks.json, hand-picked artists for what the charts leave out (mainland China, most Indian languages, older artists...), written by
  scripts/build_artist_picks.py and the only source that says which language somebody sings in.

A visitor's request never fetches anything: it reads what is here, and the grid asks for it a batch at a time.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from .search import _ytmusic

log = logging.getLogger("chordify.artists")

PICKS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "artist_picks.json")
REFRESH_SECONDS = 24 * 3600
RETRY_SECONDS = 600
START_DELAY_SECONDS = 30  # leaves the server's first moments to the visitors
PAGE_MAX = 60

# region id -> (name shown, the chart countries in it, in the order their artists take turns)
REGIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "south-asia": ("South Asia", ("IN",)),
    "east-asia": ("East Asia", ("KR", "JP", "TW", "HK")),
    "southeast-asia": ("Southeast Asia", ("ID", "PH", "VN", "TH", "MY", "SG")),
    "middle-east": ("Middle East and North Africa", ("EG", "SA", "TR", "AE", "IL")),
    "africa": ("Africa", ("NG", "ZA", "KE", "TZ", "UG", "ZW")),
    "europe": (
        "Europe",
        ("GB", "FR", "DE", "ES", "IT", "PL", "NL", "RU", "UA", "RO", "SE", "PT", "CZ", "HU", "RS", "AT", "BE", "CH", "DK", "FI", "NO", "IE", "IS", "EE", "LU"),
    ),
    "latin-america": ("Latin America and the Caribbean", ("MX", "BR", "AR", "CO", "PE", "CL", "DO", "EC", "BO", "GT", "PY", "UY", "CR", "PA", "SV", "HN", "NI")),
    "north-america": ("North America", ("US", "CA")),
    "oceania": ("Australia and New Zealand", ("AU", "NZ")),
}
COUNTRIES = tuple(code for _label, codes in REGIONS.values() for code in codes)

_lock = threading.Lock()
_state: dict = {"at": 0.0, "tried": 0.0, "charts": {}}  # charts: country -> [{name, image, id}] in chart order
_refreshing = threading.Event()
_save: Optional[Callable[[dict], None]] = None
_built: Optional[tuple[float, "Directory"]] = None
_picks: Optional[list[dict]] = None


def picture(thumbnails: list[dict]) -> str:
    """The biggest picture of an artist, asked for at 240 px square (these links take their size from the end of the address)."""
    if not thumbnails:
        return ""
    url = max(thumbnails, key=lambda t: t.get("width", 0)).get("url", "")
    return re.sub(r"=w\d+-h\d+", "=w240-h240", url)


def fold(text: str) -> str:
    """A name as it is compared and searched: no capitals, no accents on Latin, Greek or Cyrillic letters, no punctuation or spaces.
    (Only the accent marks U+0300-036F go: in Indian and Thai scripts the combining marks are vowels and stay.)"""
    plain = "".join(c for c in unicodedata.normalize("NFD", text or "") if not "̀" <= c <= "ͯ")
    plain = plain.casefold().replace("đ", "d").replace("ł", "l").replace("ø", "o").replace("ı", "i")
    return "".join(c for c in unicodedata.normalize("NFC", plain) if unicodedata.category(c)[0] in "LNM")


def slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def picks() -> list[dict]:
    global _picks
    if _picks is None:
        try:
            with open(PICKS_FILE, encoding="utf-8") as f:
                _picks = json.load(f)
        except (OSError, ValueError) as exc:
            log.error("Could not read the picked artists: %s", exc)
            _picks = []
    return _picks


def _turns(lists: list[list]) -> list:
    """The first of every list, then the second of every list, and so on, each item once."""
    out, seen = [], set()
    for i in range(max((len(x) for x in lists), default=0)):
        for items in lists:
            if i < len(items) and items[i] not in seen:
                seen.add(items[i])
                out.append(items[i])
    return out


class Directory:
    """Every artist once, and the order they are listed in for each scope ("all", "region:…", "land:…", "lang:…")."""

    def __init__(self, charts: dict[str, list[dict]], picked: list[dict]):
        self.artists: list[dict] = []
        self.words: list[list[str]] = []  # per artist: every spelling, folded
        by_id: dict[str, int] = {}
        by_name: dict[str, int] = {}

        def add(name: str, image: str, artist_id: str, also: list[str]) -> int:
            spellings = [name, *also, *name.split(" - ")]
            keys = [k for k in (fold(s) for s in spellings) if k]
            at = by_id.get(artist_id) if artist_id else None
            if at is None:
                at = next((by_name[k] for k in keys if k in by_name), None)
            if at is None:
                at = len(self.artists)
                self.artists.append({"name": name, "image": image, "id": artist_id})
                self.words.append([])
            if artist_id:
                by_id.setdefault(artist_id, at)
            for k in keys:
                by_name.setdefault(k, at)
                if k not in self.words[at]:
                    self.words[at].append(k)
            if image and not self.artists[at]["image"]:
                self.artists[at]["image"] = image
            return at

        # the picks go in first, so that their spelling of a name is the one shown
        by_language: dict[str, list[int]] = {}
        picked_in_region: dict[str, dict[str, list[int]]] = {}
        for row in picked:
            at = add(row["name"], row.get("image", ""), row.get("id", ""), row.get("also") or [])
            for language in row.get("languages") or []:
                by_language.setdefault(language, []).append(at)
            for region in row.get("regions") or []:
                picked_in_region.setdefault(region, {}).setdefault((row.get("languages") or [""])[0], []).append(at)
        lands: dict[str, list[int]] = {}
        for code in COUNTRIES:
            ids = [add(a["name"], a["image"], a.get("id", ""), []) for a in charts.get(code) or []]
            if ids:
                lands[code] = list(dict.fromkeys(ids))

        regions: dict[str, list[int]] = {}
        for region, (_label, codes) in REGIONS.items():
            ids = _turns([lands[c] for c in codes if c in lands] + list(picked_in_region.get(region, {}).values()))
            if ids:
                regions[region] = ids

        self.orders: dict[str, list[int]] = {"all": _turns(list(regions.values()))}
        self.orders.update({f"region:{k}": v for k, v in regions.items()})
        self.orders.update({f"land:{k.lower()}": v for k, v in lands.items()})
        self.orders.update({f"lang:{slug(k)}": list(dict.fromkeys(v)) for k, v in by_language.items()})
        self.filters = {
            "regions": [{"id": f"region:{k}", "name": REGIONS[k][0]} for k in regions],
            "languages": [{"id": f"lang:{slug(k)}", "name": k} for k in sorted(by_language)],
            "countries": [{"id": f"land:{k.lower()}", "code": k} for k in lands],
            "total": len(self.orders["all"]),
        }

    def page(self, scope: str, query: str, offset: int, limit: int) -> dict:
        order = self.orders.get(scope or "all", [])
        wanted = fold(query)
        if (query or "").strip() and not wanted:
            order = []  # only punctuation was typed: nothing is called that
        elif wanted:
            starts = [i for i in order if any(w.startswith(wanted) for w in self.words[i])]
            first = set(starts)
            order = starts + [i for i in order if i not in first and any(wanted in w for w in self.words[i])]
        offset = max(0, offset)
        limit = max(1, min(limit, PAGE_MAX))
        end = offset + limit
        return {"artists": [self.artists[i] for i in order[offset:end]], "total": len(order), "next": end if end < len(order) else None}


def directory() -> Directory:
    """The directory as of the last refresh (built once per refresh). Asks for a new refresh in the background when it is old."""
    global _built
    _refresh_if_old()
    with _lock:
        at, charts = _state["at"], _state["charts"]
        if _built and _built[0] == at:
            return _built[1]
    built = Directory(charts, picks())
    with _lock:
        _built = (at, built)
    return built


def complete() -> bool:
    """Whether the country charts have been read (before that only the picks are there)."""
    return bool(_state["charts"])


def _one(code: str) -> tuple[str, list[dict]]:
    try:
        rows = _ytmusic().get_charts(code).get("artists") or []
    except Exception as exc:
        log.warning("Could not read the %s artists: %s", code, exc)
        return code, []
    out = []
    for row in rows:
        name = " ".join((row.get("title") or "").split())
        image = picture(row.get("thumbnails") or [])
        if name and image:
            out.append({"name": name, "image": image, "id": row.get("browseId") or ""})
    return code, out


def refresh() -> bool:
    """Reads every country's artist chart (slow: some 70 calls). A country that fails keeps what it had. True when any worked."""
    with _lock:
        _state["tried"] = time.time()
    with ThreadPoolExecutor(max_workers=4) as pool:
        fresh = {code: rows for code, rows in pool.map(_one, COUNTRIES) if rows}
    if not fresh:
        log.warning("No artist chart could be read; keeping the old ones")
        return False
    with _lock:
        _state["charts"] = {**_state["charts"], **fresh}
        # most countries missing (YouTube Music was struggling): look again in an hour, not tomorrow
        _state["at"] = time.time() if len(fresh) >= len(COUNTRIES) * 0.8 else time.time() - REFRESH_SECONDS + 3600
        data = {"at": _state["at"], "charts": _state["charts"]}
    if _save:
        try:
            _save(data)
        except Exception as exc:
            log.warning("Could not save the artist charts: %s", exc)
    return True


def _refresh_if_old() -> None:
    now = time.time()
    with _lock:
        if now - _state["at"] < REFRESH_SECONDS or now - _state["tried"] < RETRY_SECONDS or _refreshing.is_set():
            return
        _refreshing.set()

    def work() -> None:
        try:
            refresh()
        except Exception as exc:
            log.warning("Artist refresh failed: %s", exc)
        finally:
            _refreshing.clear()

    threading.Thread(target=work, daemon=True, name="artists-refresh").start()


def start(load: Callable[[], Optional[dict]], save: Callable[[dict], None]) -> None:
    """Called once at startup: takes what was saved last time, and fetches anew shortly afterwards if that is old or missing."""
    global _save
    _save = save
    try:
        saved = load()
    except Exception as exc:
        log.warning("Could not read the saved artist charts: %s", exc)
        saved = None
    if saved and saved.get("charts"):
        with _lock:
            _state["charts"], _state["at"] = saved["charts"], float(saved.get("at") or 0)
    timer = threading.Timer(START_DELAY_SECONDS, _refresh_if_old)
    timer.daemon = True
    timer.start()
