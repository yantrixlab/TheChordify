"""Builds app/artist_picks.json: the hand-picked artists that fill what YouTube Music's country charts leave out (languages with no or
little chart: mainland China, most Indian languages, Persian, Amharic...; and the older artists charts no longer show).

Add a name to PICKS below, run this, read what it printed under "please check", and commit the file it wrote. Each name is looked up on
YouTube Music for its picture and id; the name shown on the site is the one written here. A name can carry other spellings after "|"
(searched by the artist box, and accepted as the same artist), "?words" to search for when the name alone finds somebody else, or
"@id" (the UC... id of their YouTube Music page) when no search finds the right one.

A name already in the file keeps the page it has (searches answer differently from one day to the next, and those pages were checked),
so only new names are looked up. To look one up again, delete its line from the file first; "--all" looks every name up again.

Run from backend/ (needs the network):   python scripts/build_artist_picks.py
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from app.artistdir import PICKS_FILE, fold, picture  # noqa: E402
from app.search import _ytmusic  # noqa: E402

# (language, region) -> names, separated by ";"
PICKS = {
    ("Hindi", "south-asia"): "Mohammed Rafi; Kishore Kumar; Lata Mangeshkar; Asha Bhosle; Mukesh ?Mukesh old hindi singer; Manna Dey; Geeta Dutt; "
    "R. D. Burman; Jagjit Singh; Arijit Singh; Shreya Ghoshal; Neha Kakkar; Jubin Nautiyal; Armaan Malik; Amit Trivedi; Mohit Chauhan; Shaan",
    ("Bengali", "south-asia"): "Anupam Roy; Rupankar Bagchi|Rupankar; Anjan Dutt; Nachiketa Chakraborty|Nachiketa; Kabir Suman; Shyamal Mitra; "
    "Sandhya Mukherjee|Sandhya Mukhopadhyay; Fossils ?Fossils bangla band; Chandrabindoo; James|Nagar Baul ?Nagar Baul James; Ayub Bachchu; Habib Wahid; "
    "Imran Mahmudul; Shayan Chowdhury Arnob|Arnob; Warfaze; Shironamhin",
    ("Tamil", "south-asia"): "Ilaiyaraaja; A. R. Rahman; Anirudh Ravichander; Sid Sriram; Harris Jayaraj; Yuvan Shankar Raja; Santhosh Narayanan; "
    "Hariharan; Chinmayi Sripada|Chinmayi; T. M. Soundararajan; P. Susheela; D. Imman",
    ("Telugu", "south-asia"): "Devi Sri Prasad; S. Thaman|Thaman S; M. M. Keeravani|M.M. Keeravaani; Ghantasala; S. Janaki; S. P. Balasubrahmanyam; Mangli; Anurag Kulkarni; Ram Miriyala",
    ("Malayalam", "south-asia"): "K. J. Yesudas; K. S. Chithra; M. G. Sreekumar; Sujatha Mohan|Sujatha; Vineeth Sreenivasan; Sushin Shyam; Job Kurian; Thaikkudam Bridge; Gopi Sundar",
    ("Kannada", "south-asia"): "Dr. Rajkumar|Rajkumar; Vijay Prakash; Rajesh Krishnan|Rajesh Krishnan; Arjun Janya; Raghu Dixit; Sanjith Hegde; B. Ajaneesh Loknath|Ajaneesh Loknath",
    ("Marathi", "south-asia"): "Ajay Gogavale|Ajay-Atul; Avadhoot Gupte; Swapnil Bandodkar; Suresh Wadkar; Bela Shende",
    ("Gujarati", "south-asia"): "Aditya Gadhvi; Geeta Rabari; Kinjal Dave; Kirtidan Gadhvi; Jignesh Kaviraj|Jignesh Barot",
    ("Punjabi", "south-asia"): "Diljit Dosanjh; AP Dhillon; Sidhu Moose Wala; Gurdas Maan; Karan Aujla; Ammy Virk; B Praak; Harrdy Sandhu|Hardy Sandhu; Shubh",
    ("Bhojpuri", "south-asia"): "Pawan Singh; Khesari Lal Yadav; Shilpi Raj; Manoj Tiwari; Sharda Sinha",
    ("Odia", "south-asia"): "Humane Sagar; Aseema Panda; Akshaya Mohanty",
    ("Assamese", "south-asia"): "Bhupen Hazarika; Zubeen Garg; Papon",
    ("Urdu", "south-asia"): "Nusrat Fateh Ali Khan; Rahat Fateh Ali Khan; Mehdi Hassan; Abida Parveen; Ali Zafar; Atif Aslam; Ali Sethi; Junoon; Strings ?Strings pakistani band",
    ("Nepali", "south-asia"): "Narayan Gopal; Nepathya; 1974 AD; Sajjan Raj Vaidya; Bipul Chettri; Sushant KC",
    ("Sinhala", "south-asia"): "W. D. Amaradeva|Amaradeva; Bathiya and Santhush|Bathiya & Santhush; Kasun Kalhara; Yohani",

    ("Mandarin", "east-asia"): "Teresa Teng|鄧麗君; Jay Chou|周杰倫; Faye Wong|王菲; JJ Lin|林俊傑; G.E.M.|鄧紫棋; Mayday|五月天 @UCQyweuVOAh3NHGKDDadRSbg; Li Ronghao|李榮浩; "
    "Joker Xue|薛之謙|Xue Zhiqian; Mao Buyi|毛不易; Zhou Shen|周深; Cui Jian|崔健; Stefanie Sun|孫燕姿; Jolin Tsai|蔡依林",
    ("Cantonese", "east-asia"): "Beyond ?Beyond 黃家駒 band; Leslie Cheung|張國榮; Anita Mui|梅艷芳; Jacky Cheung|張學友; Eason Chan|陳奕迅; Hins Cheung|張敬軒",
    ("Korean", "east-asia"): "BTS; BLACKPINK; IU; NewJeans; AKMU; DAY6; Lee Moon-sae|이문세; Kim Kwang-seok|김광석; BIGBANG",
    ("Japanese", "east-asia"): "YOASOBI; Kenshi Yonezu|米津玄師; Official HIGE DANdism|Official髭男dism; RADWIMPS; Hikaru Utada|宇多田ヒカル; Southern All Stars|サザンオールスターズ; "
    "Aimyon|あいみょん; Ado; X JAPAN",
    ("Mongolian", "east-asia"): "The HU",
    ("Kazakh", "east-asia"): "Dimash Qudaibergen|Dimash",

    ("Vietnamese", "southeast-asia"): "Khánh Ly @UCtJXUnCZtiRjfR8OIoPyIvg; Mỹ Tâm; Sơn Tùng M-TP; Đen|Đen Vâu ?Đen Vâu; Hoàng Thùy Linh",
    ("Thai", "southeast-asia"): "Bird Thongchai|เบิร์ด ธงไชย|Thongchai McIntyre; Bodyslam; POTATO; STAMP|แสตมป์ ?STAMP Apiwat; Palmy",
    ("Indonesian", "southeast-asia"): "Iwan Fals; Dewa 19; Sheila On 7; Tulus; Raisa; NOAH",
    ("Malay", "southeast-asia"): "P. Ramlee; Sudirman|Sudirman Haji Arshad; Siti Nurhaliza",
    ("Filipino", "southeast-asia"): "Eraserheads; Regine Velasquez|Regine Velasquez-Alcasid; Ben&Ben; Moira Dela Torre; SB19",
    ("Khmer", "southeast-asia"): "Sinn Sisamouth",

    ("Arabic", "middle-east"): "Fairuz|فيروز; Umm Kulthum|أم كلثوم|Oum Kalthoum; Abdel Halim Hafez|عبد الحليم حافظ; Amr Diab|عمرو دياب; Mohamed Mounir|محمد منير; "
    "Kadim Al Sahir|كاظم الساهر|Kazem Al Saher; Nancy Ajram|نانسي عجرم; Elissa|إليسا; Marwan Khoury|مروان خوري; Khaled|Cheb Khaled ?Cheb Khaled; Mashrou' Leila",
    ("Persian", "middle-east"): "Googoosh; Dariush; Ebi; Mohammad-Reza Shajarian|Shajarian|محمدرضا شجریان; Mohsen Yeganeh",
    ("Turkish", "middle-east"): "Barış Manço; Sezen Aksu; Tarkan; Müslüm Gürses; Duman; mor ve ötesi",
    ("Hebrew", "middle-east"): "Arik Einstein|אריק איינשטיין; Shlomo Artzi|שלמה ארצי; Idan Raichel|עידן רייכל",

    ("English", "north-america"): "Taylor Swift; Bob Dylan; Elvis Presley; Michael Jackson; Billie Eilish; Johnny Cash; Eagles; Nirvana; Metallica",
    ("English", "europe"): "The Beatles; Queen; Pink Floyd; Coldplay; Ed Sheeran; Adele; Elton John; ABBA; Oasis; U2",
    ("English", "oceania"): "AC/DC; Crowded House; Tame Impala",
    ("Spanish", "latin-america"): "Mercedes Sosa; Soda Stereo; Juan Gabriel; Luis Miguel; Maná; Silvio Rodríguez; Carlos Vives; Natalia Lafourcade",
    ("Spanish", "europe"): "Julio Iglesias; Joaquín Sabina; Alejandro Sanz; ROSALÍA",
    ("Portuguese", "latin-america"): "Tom Jobim|Antônio Carlos Jobim; Caetano Veloso; Gilberto Gil; Roberto Carlos; Legião Urbana; Marília Mendonça; Anitta",
    ("Portuguese", "europe"): "Amália Rodrigues; Mariza",
    ("French", "europe"): "Édith Piaf; Charles Aznavour; Jacques Brel; Francis Cabrel; Stromae; Indila; Angèle; Aya Nakamura",
    ("German", "europe"): "Nena; Herbert Grönemeyer; Rammstein; Helene Fischer; AnnenMayKantereit; Mark Forster",
    ("Italian", "europe"): "Lucio Battisti; Fabrizio De André; Andrea Bocelli; Laura Pausini; Eros Ramazzotti; Måneskin",
    ("Dutch", "europe"): "André Hazes; Marco Borsato",
    ("Greek", "europe"): "Mikis Theodorakis; George Dalaras|Giorgos Dalaras|Γιώργος Νταλάρας; Haris Alexiou|Χάρις Αλεξίου; Anna Vissi|Άννα Βίσση",
    ("Polish", "europe"): "Czesław Niemen; Dawid Podsiadło; sanah",
    ("Russian", "europe"): "Kino|Кино ?Кино Виктор Цой; Alla Pugacheva|Алла Пугачёва; DDT|ДДТ; Zemfira|Земфира",
    ("Ukrainian", "europe"): "Okean Elzy|Океан Ельзи; Jamala",

    ("Yoruba and Nigerian Pidgin", "africa"): "Fela Kuti; King Sunny Adé; Burna Boy; Wizkid; Davido",
    ("Swahili", "africa"): "Diamond Platnumz; Sauti Sol; Zuchu",
    ("Amharic", "africa"): "Mahmoud Ahmed; Aster Aweke; Teddy Afro",
    ("Zulu and Xhosa", "africa"): "Miriam Makeba; Ladysmith Black Mambazo; Brenda Fassie",
    ("Lingala", "africa"): "TPOK Jazz|Franco Luambo|Franco @UCcbajb5s6MD4IjUDi_IRrjQ; Koffi Olomide; Fally Ipupa",
    ("Wolof", "africa"): "Youssou N'Dour",
    ("Bambara and Songhai", "africa"): "Salif Keita; Ali Farka Touré; Amadou & Mariam",
    ("Twi", "africa"): "Daddy Lumba; Sarkodie",
    ("Shona", "africa"): "Oliver Mtukudzi; Jah Prayzah",
    ("Cape Verdean Creole", "africa"): "Cesária Évora|Cesaria Evora",
    ("Tamasheq", "africa"): "Tinariwen",
    ("English", "latin-america"): "Bob Marley|Bob Marley & The Wailers",
}


# their page's picture is not one of them (a plain letter, a stock graphic, a studio's logo): the site shows their initials instead
NO_PICTURE = {"Amit Trivedi", "Bhupen Hazarika", "Rahat Fateh Ali Khan"}


def parse(entry: str):
    entry, _, pinned = entry.partition("@")
    entry, _, query = entry.partition("?")
    names = [n.strip() for n in entry.split("|") if n.strip()]
    return names[0], names[1:], query.strip() or names[0], pinned.strip()


def kept() -> dict[str, dict]:
    """The rows of the file as it is, by folded name (nothing with --all, or the first time)."""
    if "--all" in sys.argv or not os.path.exists(PICKS_FILE):
        return {}
    with open(PICKS_FILE, encoding="utf-8") as f:
        return {fold(row["name"]): row for row in json.load(f)}


KEPT = kept()


def look_up(job):
    language, region, name, also, query, pinned = job
    if pinned:
        page = _ytmusic().get_artist(pinned)
        return job, {"browseId": pinned, "artist": page.get("name"), "thumbnails": page.get("thumbnails")}, True
    old = KEPT.get(fold(name))
    if old and old.get("id"):
        return job, {"browseId": old["id"], "kept": old.get("image", "")}, True
    wanted = {fold(n) for n in [name, *also]}
    results = _ytmusic().search(query, filter="artists", limit=5)

    def matches(found: str) -> bool:
        parts = [found, *found.split(" - ")]
        return any(fold(p) in wanted for p in parts)

    hit = next((r for r in results if matches(r.get("artist") or "")), None)
    sure = hit is not None
    hit = hit or (results[0] if results else None)
    return job, hit, sure


def main() -> None:
    jobs = []
    for (language, region), block in PICKS.items():
        for entry in block.split(";"):
            jobs.append((language, region, *parse(entry.strip())))
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(look_up, jobs))
    out: dict[str, dict] = {}
    doubts, missing = [], []
    for (language, region, name, also, query, _pinned), hit, sure in answers:
        if hit and "kept" in hit:
            image, artist_id = hit["kept"], hit["browseId"]
        elif not hit or not hit.get("thumbnails"):
            missing.append(f"{language}: {name}")
            image, artist_id = "", ""
        else:
            image, artist_id = picture(hit["thumbnails"]), hit.get("browseId") or ""
            if not sure:
                doubts.append(f"{language}: {name!r} -> {hit.get('artist')!r} (searched {query!r}) {artist_id}")
        if name in NO_PICTURE:
            image = ""
        row = out.setdefault(fold(name), {"name": name, "image": image, "id": artist_id, "also": [], "languages": [], "regions": []})
        for key, values in (("also", also), ("languages", [language]), ("regions", [region])):
            row[key] += [v for v in values if v not in row[key]]
    with open(PICKS_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(row, ensure_ascii=False) for row in out.values()) + "\n]\n")
    print(f"{len(out)} artists written to {PICKS_FILE}")
    print(f"no picture ({len(missing)}):", *missing, sep="\n  ")
    print(f"please check, the first result was taken ({len(doubts)}):", *doubts, sep="\n  ")
    ids: dict[str, list[str]] = {}
    for row in out.values():
        if row["id"]:
            ids.setdefault(row["id"], []).append(row["name"])
    print("one id for two names:", [v for v in ids.values() if len(v) > 1])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
