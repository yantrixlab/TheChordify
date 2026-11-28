"""The world's artists behind the home page's Artists grid: the country charts and the picked list put together, then browsed by
region, country, language and name, a batch at a time.

YouTube Music is replaced by canned answers, so this runs offline.

Run from backend/:   python scripts/check_artist_directory.py
"""
import os
import shutil
import sys
import tempfile
import time

tmp = tempfile.mkdtemp(prefix="artistdir-test-")
os.environ["DATA_DIR"] = tmp
os.environ["ADMIN_TOKEN"] = "tok-" + "x" * 30
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app import artistdir, main  # noqa: E402
import _pg_guard  # noqa: E402

_pg_guard.install(main)

client = TestClient(main.app, base_url="http://testserver")
passed = failed = 0


def check(name, cond, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok   {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {extra}")


def row(name, artist_id):
    return {"name": name, "image": f"https://x/{artist_id}.jpg", "id": artist_id}


CHARTS = {
    "IN": [row("Alka Yagnik", "alka"), row("Arijit Singh", "arijit"), row("Shared Star", "star")],
    "KR": [row("IU", "iu"), row("Shared Star", "star")],
    "JP": [row("米津玄師 - Kenshi Yonezu", "kenshi")],
    "FR": [row("Édith Piaf", "piaf"), row("Jul", "jul")],
}
PICKS = [
    {"name": "Jay Chou", "image": "https://x/jay.jpg", "id": "jay", "also": ["周杰倫"], "languages": ["Mandarin"], "regions": ["east-asia"]},
    {"name": "Anupam Roy", "image": "https://x/anupam.jpg", "id": "anupam", "also": [], "languages": ["Bengali"], "regions": ["south-asia"]},
    {"name": "Arijit Singh", "image": "", "id": "arijit-other-page", "also": [], "languages": ["Hindi"], "regions": ["south-asia"]},
    {"name": "Kenshi Yonezu", "image": "https://x/k.jpg", "id": "kenshi", "also": [], "languages": ["Japanese"], "regions": ["east-asia"]},
]
real_picks = artistdir.picks()
artistdir._picks = PICKS


def use(charts, at=None):
    artistdir._state.update(charts=charts, at=time.time() if at is None else at, tried=time.time())
    artistdir._built = None


def get(**params):
    return client.get("/api/artists", params=params).json()


def names(answer):
    return [a["name"] for a in answer["artists"]]


print("before the charts are read")
use({}, at=0)
r = client.get("/api/artists")
check("the picked artists are there already", sorted(names(r.json())) == ["Anupam Roy", "Arijit Singh", "Jay Chou", "Kenshi Yonezu"], r.text)
check("and the answer says the list is not complete, and is not kept", r.json()["complete"] is False and r.headers.get("cache-control") == "no-store")

print("all together")
use(CHARTS)
all_ = get(limit=60)
check("every artist once", sorted(names(all_)) == sorted(set(names(all_))) and all_["total"] == 9, str(names(all_)))
check("a picked artist and the same name on a chart are one, with the chart's picture when the pick has none",
      names(all_).count("Arijit Singh") == 1 and next(a for a in all_["artists"] if a["name"] == "Arijit Singh")["image"] == "https://x/arijit.jpg", str(all_))
check("the same page under two spellings is one, shown as picked", "Kenshi Yonezu" in names(all_) and not any("米津" in n for n in names(all_)), str(names(all_)))
check("the regions take turns at the top", {"Alka Yagnik", "IU", "Édith Piaf"} <= set(names(all_)[:5]), str(names(all_)))
r = client.get("/api/artists")
check("a complete answer may be kept", r.json()["complete"] is True and "max-age" in r.headers.get("cache-control", ""))

print("narrowed")
check("by country, in chart order", names(get(scope="land:fr")) == ["Édith Piaf", "Jul"])
check("by language: the picked ones", names(get(scope="lang:mandarin")) == ["Jay Chou"])
east = names(get(scope="region:east-asia"))
check("by region: its countries and its picks", {"IU", "Jay Chou", "Kenshi Yonezu", "Shared Star"} == set(east), str(east))
check("an unknown scope has nobody, not everybody", get(scope="land:xx")["total"] == 0)

print("by name")
check("accents and capitals do not matter", names(get(q="edith piaf")) == ["Édith Piaf"])
check("the other spelling finds them too", names(get(q="周杰")) == ["Jay Chou"] and names(get(q="米津")) == ["Kenshi Yonezu"])
check("spaces and dots do not matter", names(get(q="jay-chou")) == ["Jay Chou"])
check("names that start with it come first", names(get(q="a"))[0] in ("Alka Yagnik", "Arijit Singh", "Anupam Roy"), str(names(get(q="a"))))
check("inside the chosen scope only", get(scope="land:fr", q="iu")["total"] == 0)
check("nobody: an empty list", get(q="zzzz") == {"artists": [], "total": 0, "next": None, "complete": True})
check("only punctuation matches nobody", get(q="!!!")["total"] == 0)

print("in batches")
first = get(limit=3)
second = get(limit=3, offset=first["next"])
last = get(limit=3, offset=second["next"])
check("each batch follows the one before", len(names(first) + names(second) + names(last)) == 9 == len(set(names(first) + names(second) + names(last))))
check("the last one says there is no more", first["next"] == 3 and last["next"] is None)
check("a batch is never huge or empty by mistake", artistdir.directory().page("all", "", 0, 10_000)["next"] is None and len(get(limit=0)["artists"]) == 1)
check("a negative offset starts at the beginning", names(get(limit=2, offset=-5)) == names(get(limit=2)))

print("filters")
f = client.get("/api/artists/filters").json()
check("only what has artists", sorted(c["code"] for c in f["countries"]) == ["FR", "IN", "JP", "KR"], str(f))
check("languages by name", [x["name"] for x in f["languages"]] == ["Bengali", "Hindi", "Japanese", "Mandarin"], str(f["languages"]))
check("regions, and the total", {x["id"] for x in f["regions"]} == {"region:south-asia", "region:east-asia", "region:europe"} and f["total"] == 9, str(f))

print("refreshing")
saved = []
artistdir._save = saved.append
artistdir._one = lambda code: (code, [row("New " + code, "new" + code)] if code == "IN" else [])
use(CHARTS)
check("a refresh saves what it read", artistdir.refresh() is True and saved and saved[-1]["charts"]["IN"][0]["name"] == "New IN")
check("a country that could not be read keeps what it had", saved[-1]["charts"]["FR"] == CHARTS["FR"])
check("and the grid shows the new list", "New IN" in names(get(limit=60)))
artistdir._one = lambda code: (code, [])
check("nothing readable: the old list stays", artistdir.refresh() is False and "New IN" in names(get(limit=60)))

print("limits")
main._artists_limiter.allow = lambda key: False
r = client.get("/api/artists")
check("too many requests are told so, not shown an empty list", r.status_code == 429, r.text)

print("the picked list that ships")
check("some three hundred artists", len(real_picks) > 250, str(len(real_picks)))
check("each has a name, a page, a language and a region", all(p["name"] and p["id"] and p["languages"] and p["regions"] for p in real_picks))
check("only known regions", {r for p in real_picks for r in p["regions"]} <= set(artistdir.REGIONS))
check("pictures are https addresses (or none: initials are shown)", all(p["image"] == "" or p["image"].startswith("https://") for p in real_picks))
check("no artist twice", len({artistdir.fold(p["name"]) for p in real_picks}) == len(real_picks) == len({p["id"] for p in real_picks}))
real = artistdir.Directory({}, real_picks)
check("each is found by its own name", all(p["name"] in [a["name"] for a in real.page("all", p["name"], 0, 60)["artists"]] for p in real_picks))
check("Indian-script vowels are kept when names are compared", artistdir.fold("की") != artistdir.fold("कू"))

print()
print(f"{passed} passed, {failed} failed")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if failed else 0)
