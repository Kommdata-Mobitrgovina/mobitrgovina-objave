"""Izbor izdelkov iz WooCommerce, besedila (opis + govor) in objava na Facebook + Instagram (Reels).

Okoljske spremenljivke (GitHub Secrets):
  WC_URL            https://mobitrgovina.com
  WC_KEY, WC_SECRET WooCommerce REST ključ SAMO ZA BRANJE
  FB_PAGE_ID        ID Facebook strani
  FB_PAGE_TOKEN     dolgotrajni žeton strani
  IG_USER_ID        ID Instagram poslovnega računa, povezanega s stranjo
  DRY_RUN=1         samo naredi video in opis, ničesar ne objavi
"""
from __future__ import annotations

import html
import json
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import praznicno

GRAPH = "https://graph.facebook.com/v24.0"
STATE = Path(__file__).parent / "state" / "posted.json"
REPOST_AFTER_DAYS = 21
NEW_DAYS = 30
ACCESSORIES_FROM = datetime(2026, 11, 19, tzinfo=timezone.utc)  # do takrat samo telefoni
UA = {"User-Agent": "mobitrgovina-social/2.0"}
BUYBACK_URL = "https://mobitrgovina.com/odkup-telefona/"  # kalkulator odkupa (nadomestil je stari obrazec)
SHORT_HOST = "mobitrgovina.com"  # kratke povezave /i/ID (SL) in /e/ID (EN) preusmeri snippet na spletni strani


# ---------------------------------------------------------------- WooCommerce
def wc_get(path: str, **params) -> list | dict:
    base = os.environ["WC_URL"].rstrip("/")
    params.update(consumer_key=os.environ["WC_KEY"], consumer_secret=os.environ["WC_SECRET"])
    for attempt in range(4):
        try:
            r = requests.get(f"{base}/wp-json/wc/v3/{path}", params=params, headers=UA, timeout=90)
        except (requests.ConnectionError, requests.Timeout) as e:  # pocasna trgovina: samo branje, varno ponoviti
            if attempt == 3:
                raise RuntimeError(f"Trgovina ne odgovarja: {type(e).__name__}") from None  # brez naslova s kljucem
            time.sleep(10 * (attempt + 1))
            continue
        if r.ok:
            return r.json()
        time.sleep(10 * (attempt + 1))
    r.raise_for_status()


FIELDS = ("id,name,price,regular_price,sale_price,on_sale,permalink,images,categories,"
          "short_description,date_created,date_modified")


def candidates() -> list[dict]:
    """Objavljeni izdelki na zalogi s sliko: najnovejši + akcije."""
    out, seen = [], set()
    for extra in ({}, {"on_sale": "true"}):
        for page in range(1, 4):
            batch = wc_get("products", status="publish", stock_status="instock", per_page=100,
                           page=page, orderby="date", order="desc", _fields=FIELDS, **extra)
            for p in batch:
                if p["id"] not in seen and p.get("images") and p.get("price"):
                    seen.add(p["id"])
                    out.append(p)
            if len(batch) < 100:
                break
    return out


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(st: dict):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1, sort_keys=True))


def is_phone(p: dict) -> bool:
    return any("APARAT" in c["name"].upper() for c in p.get("categories", []))


# novejši telefoni (zadnjih ~5 let ali novejši) – samo ti se pokažejo v oglasih za odkup
RECENT = re.compile(
    r"(iPhone\s?(1[3-9]|2\d|Air)|Galaxy\s?(S2[1-9]|S3\d|Z\s?(Fold|Flip)\s?[3-9]|A(1[6-9]|2[5-9]|3[4-9]|5[3-9]))"
    r"|Pixel\s?([6-9]|1\d)|Xiaomi\s?(1[3-9]|2\d)|Redmi\s?Note\s?(1[3-9]|2\d)|OnePlus\s?(1[1-9]|Nord\s?[4-9])"
    r"|Honor\s?(Magic|[4-6]00)|Nothing\s?Phone|Motorola\s?Edge)", re.I)


def is_recent_phone(p: dict) -> bool:
    return is_phone(p) and bool(RECENT.search(p.get("name", "")))


def _age_days(p: dict) -> float:
    try:
        d = datetime.fromisoformat(p["date_created"]).replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - d).days
    except Exception:
        return 9999


def pick(products: list[dict], st: dict, rnd: random.Random) -> dict | None:
    """Novi izdelki imajo prednost; občasno starejši telefon ali dodatna oprema."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=REPOST_AFTER_DAYS)
    fresh = [p for p in products
             if str(p["id"]) not in st or datetime.fromisoformat(st[str(p["id"])]) < cutoff]
    if not fresh:
        return None
    phones = [p for p in fresh if is_phone(p)]
    new = sorted([p for p in phones if _age_days(p) <= NEW_DAYS and str(p["id"]) not in st],
                 key=lambda p: p["date_created"], reverse=True)
    older = [p for p in phones if p not in new]
    acc = [p for p in fresh if not is_phone(p)] if datetime.now(timezone.utc) >= ACCESSORIES_FROM else []
    roll = rnd.random()
    if new and roll < 0.65:
        return new[0]
    if acc and roll > 0.85:
        sale = [p for p in acc if p.get("on_sale")]
        return rnd.choice(sale or acc)
    if older:
        sale = [p for p in older if p.get("on_sale")]
        return rnd.choice((sale or older)[:60])
    return (new or acc or phones or [None])[0]


# ---------------------------------------------------------------- vsebina
def clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip(" ,.…")


def to_float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def describe(p: dict) -> dict:
    price = to_float(p.get("price"))
    reg = to_float(p.get("regular_price"))
    disc = round((1 - price / reg) * 100) if reg and price and reg > price else 0
    cats = " ".join(c["name"] for c in p.get("categories", [])).lower()
    used = "rablj" in cats
    phone = is_phone(p)
    sd = clean(p.get("short_description", ""))
    parts = [x.strip() for x in sd.split(",") if x.strip()]
    keep = [x for x in parts if re.search(r"garancij|baterij|ohranjen|nov|embala|neaktiv|omrežj", x, re.I)]
    info = []
    if keep:
        info.append(" · ".join(k[:1].upper() + k[1:] for k in keep[:2]))
    warranty = next((k for k in parts if "garancij" in k.lower()), "")
    if warranty and not (info and warranty.lower() in info[0].lower()):
        info.append(warranty[:1].upper() + warranty[1:])
    chips = []
    for rx, label in ((r"\bnov\b", "Nov aparat"), (r"ohranjen", "Lepo ohranjen"), (r"garancij", None),
                      (r"baterij", None), (r"vsa omrežja", "Deluje na vsa omrežja"), (r"opreme|oprema", "Vsa oprema")):
        k = next((x for x in parts if re.search(rx, x, re.I)), None)
        if k:
            chips.append(label or (k[:1].upper() + k[1:]))
    if not used and "Nov aparat" not in chips and phone:
        chips.insert(0, "Nov aparat")
    if disc:
        tag = "AKCIJA"
    elif _age_days(p) <= NEW_DAYS:
        tag = "NOVO V PONUDBI"
    else:
        tag = "RABLJENO" if used else ("NOVO" if phone else "DODATKI")
    return {"name": clean(p["name"]), "price": price, "regular": reg, "discount": disc, "tag": tag,
            "info": info[:2], "chips": list(dict.fromkeys(chips))[:4], "url": p["permalink"], "used": used,
            "id": p["id"], "link": f"{SHORT_HOST}/i/{p['id']}", "link_en": f"{SHORT_HOST}/e/{p['id']}",
            "short": sd, "phone": phone, "warranty": warranty}


def _eur(v: float) -> str:
    return f"{v:.2f}".replace(".", ",") + " €"


COLORS = {"black": "črni", "white": "beli", "blue": "modri", "green": "zeleni", "red": "rdeči", "pink": "roza",
          "purple": "vijolični", "silver": "srebrni", "gold": "zlati", "gray": "sivi", "grey": "sivi",
          "yellow": "rumeni", "orange": "oranžni", "charcoal": "temno sivi", "graphite": "grafitni"}
EN_WORDS = {"usb", "power", "charger", "case", "cover", "cable", "original", "oem", "dual", "sim",
            "with", "for", "and", "the", "fast", "charging", "wall", "travel", "type", "white", "black", "blue",
            "green", "red", "pink", "purple", "silver", "gold", "gray", "grey", "yellow", "orange", "charcoal",
            "graphite", "space", "air", "titanium", "midnight", "starlight", "edition", "tempered", "glass",
            "screen", "protector", "silicone", "magnetic", "wireless", "earphones", "headphones"}


def _plural(n: int, one: str, two: str, few: str, many: str) -> str:
    r = n % 100
    return one if r == 1 else two if r == 2 else few if r in (3, 4) else many


def eur_words(v: float) -> str:
    """349.99 -> '349 evrov in 99 centov' (pravilni sklon za slovenski govor)."""
    e, c = int(v), round((v - int(v)) * 100)
    out = f"{e} {_plural(e, 'evro', 'evra', 'evri', 'evrov')}"
    if c:
        out += f" in {c} {_plural(c, 'cent', 'centa', 'centi', 'centov')}"
    return out


def spoken_name(name: str, phone: bool = True) -> str:
    """Ime, ki se lepo sliši v slovenščini: brez kod, pomnilnika in angleških dodatkov."""
    s = re.sub(r"\(.*?\)", " ", name)
    s = re.sub(r"\b\d+\s?GB(\s?/\s?\d+\s?GB)?\b", " ", s, flags=re.I)
    s = re.sub(r"\b(\d+)\s?W\b", lambda m: f"{m.group(1)} vatni", s)
    s = re.sub(r"\b5G\b", " 5 G ", s)
    words = []
    for w in s.split():
        lw = w.lower().strip(",.")
        if lw in EN_WORDS or re.fullmatch(r"[A-Z0-9]{2,}[-/][A-Z0-9/-]+", w) or re.fullmatch(r"[A-Z]{1,3}\d{3,}\w*", w):
            if not phone or lw not in ("air",):
                continue
        if lw not in (x.lower() for x in words):
            words.append(w)
    return _loci_stevilke(" ".join(words))


def _loci_stevilke(s: str) -> str:
    """»A17« -> »A 17«, »15C« -> »15 C«: glas potem prebere »A sedemnajst« namesto »A ena sedem«."""
    s = re.sub(r"(?<=[A-Za-zČŠŽčšž])(?=\d)", " ", s)
    s = re.sub(r"(?<=\d)(?=[A-Za-zČŠŽčšž])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def caption(d: dict, rnd: random.Random) -> str:
    brands = ("apple", "samsung", "xiaomi", "redmi", "poco", "huawei", "honor", "realme", "nokia", "motorola",
              "oneplus", "google", "oppo", "vivo", "sony", "lg", "nothing", "zte", "tcl", "doro", "cat")
    first = next((w for w in re.findall(r"[a-z]+", d["name"].lower()) if w in brands), "")
    brand = f" #{first}" if first else ""
    kind = ("rabljenitelefoni" if d["used"] else "novitelefoni") if d["phone"] else "dodatkizatelefone"
    if d["discount"]:
        head = rnd.choice([
            f"🔥 AKCIJA −{d['discount']} %: {d['name']}",
            f"💥 Znižano za {d['discount']} %! {d['name']}",
            f"⚡ Ugodna ponudba: {d['name']}",
        ])
        price = f"💶 Zdaj {_eur(d['price'])} namesto {_eur(d['regular'])}"
    else:
        icon = "♻️" if d["used"] else ("📱" if d["phone"] else "🔌")
        head = rnd.choice([f"{icon} {d['name']}", f"{icon} Novo v ponudbi: {d['name']}",
                           f"{icon} Iščete {d['name']}? Imamo ga!"])
        price = f"💶 Cena: {_eur(d['price'])}"
    body = [head, price]
    if praznicno.aktivno():
        body.insert(1, praznicno.sl_vrstica(rnd))
    if d["chips"]:
        body += [""] + [f"✅ {c}" for c in d["chips"]]
    outro = rnd.choice(["📦 Dostava po vsej Sloveniji", "🚚 Hitra dostava po vsej Sloveniji",
                        "🏪 Ogled možen tudi v naši prodajalni"])
    tags = f"#mobitrgovina #telefoni #mobitel{brand} #{kind} #slovenija"
    if praznicno.aktivno():
        tags += " " + praznicno.SL_TAGS
    body += ["", f"🛒 Naroči: https://{d['link']}", "🔗 Povezava je tudi v profilu", outro, "", tags]
    return "\n".join(body)


def voice_script(d: dict, rnd: random.Random) -> str:
    name = spoken_name(d["name"], d["phone"])
    price = eur_words(d["price"])
    if d["phone"]:
        intro = rnd.choice(["Novo v Mobitrgovini!", "Poglejte to ponudbo!", "Iščete nov telefon?",
                            "Pravkar prispelo!" if "NOVO" in d["tag"] else "Odlična priložnost!"])
        if praznicno.aktivno() and rnd.random() < 0.6:
            intro = rnd.choice(praznicno.SL_UVODI_TELEFON)
        cond = "Rabljen, lepo ohranjen in z garancijo." if d["used"] else "Nov aparat, z garancijo."
    else:
        intro = rnd.choice(["Potrebujete novo dodatno opremo?", "Za vaš telefon imamo tudi dodatke.",
                            "Odlična dodatna oprema po ugodni ceni!"])
        if praznicno.aktivno() and rnd.random() < 0.6:
            intro = rnd.choice(praznicno.SL_UVODI_DODATKI)
        cond = "Originalna kakovost, takoj na zalogi." if "original" in d["name"].lower() else "Takoj na zalogi."
    if d["discount"]:
        deal = rnd.choice([f"{name}. Zdaj samo {price}.",
                           f"{name} je znižan za {d['discount']} {_plural(d['discount'], 'odstotek', 'odstotka', 'odstotke', 'odstotkov')}. "
                           f"Cena je le še {price}."]) if d["discount"] >= 5 else f"{name}. Zdaj po znižani ceni {price}."
    else:
        deal = f"{name}. Cena je {price}."
    cta = rnd.choice(["Naročite na mobitrgovina pika com.",
                      "Več na mobitrgovina pika com, dostavimo po vsej Sloveniji.",
                      "Pohitite, dokler traja zaloga. Mobitrgovina pika com."])
    return " ".join(x for x in (intro, deal, cond, cta) if x)


BUYBACK_SCRIPTS = [
    "Imate doma star telefon, ki ga ne uporabljate več? V Mobitrgovini ga odkupimo za gotovino. "
    "Prinesite ga v našo prodajalno, strokovno ga pregledamo in vam takoj ponudimo odkupno ceno. "
    "Če ob tem pri nas kupite nov aparat, se odkupna cena zviša. Več na mobitrgovina pika com.",
    "Gotovinski odkup mobilnih telefonov in tablic! Pridite v Mobitrgovino, vaš aparat hitro ocenimo, "
    "denar dobite takoj. Ob nakupu aparata pri nas se odkupna cena zviša. Mobitrgovina pika com.",
    "Vaš stari telefon je vreden več, kot mislite. Odkupimo delujoče in nepoškodovane telefone in tablice. "
    "Gotovina takoj, ob nakupu novega aparata pri nas pa se odkupna cena zviša. Obiščite Mobitrgovino.",
    "Bi radi prodali svoj telefon? Na mobitrgovina pika com v nekaj korakih izračunate okvirno odkupno ceno "
    "in nam pošljete povpraševanje. Gotovina ali menjava za nov aparat, ob nakupu pri nas se cena še zviša.",
]

BUYBACK_SCRIPTS_PRAZNIKI = [
    "Pred prazniki je pravi čas, da star telefon spremenite v denar za darila. V Mobitrgovini odkupimo delujoče "
    "telefone in tablice, gotovina takoj. Ob nakupu aparata pri nas se odkupna cena zviša. Mobitrgovina pika com.",
    "Vam pod smrečico prihaja nov telefon? Starega prinesite k nam. Hitro ga ocenimo in plačamo v gotovini, "
    "če pri nas kupite nov aparat, pa se odkupna cena zviša. Mobitrgovina pika com.",
]

BUYBACK_CAPTIONS = [
    "💰 GOTOVINSKI ODKUP mobilnih telefonov in tablic!\n\nImate doma star telefon? Prinesite ga k nam – "
    "strokovno ga pregledamo in vam takoj ponudimo odkupno ceno.\n\n✅ Gotovina takoj\n✅ Ali menjava "
    "»staro za novo«\n✅ Ob nakupu aparata pri nas se odkupna cena zviša\n✅ Hitra in poštena ocena",
    "📱➡️💶 Star telefon = gotovina!\n\nV Mobitrgovini odkupimo vaš telefon ali tablico. Izberete lahko "
    "gotovinsko izplačilo ali menjavo za aparat iz naše ponudbe. Ob nakupu aparata pri nas se odkupna cena "
    "zviša.\n\n✅ Strokovna ocena\n✅ Izplačilo takoj",
    "🔄 Menjajte star telefon za novega – ali za gotovino!\n\nOdkupujemo delujoče in nepoškodovane "
    "telefone in tablice.\n\n✅ Staro za novo – ob nakupu pri nas se odkupna cena zviša\n✅ Gotovinsko izplačilo",
]


def buyback_script(rnd: random.Random) -> str:
    if praznicno.aktivno() and rnd.random() < 0.6:
        return rnd.choice(BUYBACK_SCRIPTS_PRAZNIKI)
    return rnd.choice(BUYBACK_SCRIPTS)


def buyback_caption(rnd: random.Random) -> str:
    head = "🎄 Praznični odkup – star telefon spremenite v denar za darila.\n\n" if praznicno.aktivno() else ""
    tags = "#odkuptelefonov #gotovina #mobitrgovina #rabljenitelefoni #staroZaNovo #slovenija"
    if praznicno.aktivno():
        tags += " #prazniki"
    return (head + rnd.choice(BUYBACK_CAPTIONS) + "\n\nℹ️ Pogoji: aparat mora biti delujoč, nepoškodovan in ne sme "
            f"biti zaklenjen (iCloud).\n🧮 Okvirno odkupno ceno izračunate na: {BUYBACK_URL}\n🔗 Povezava je v profilu\n\n"
            + tags)


def download_images(p: dict, n: int = 3) -> list[bytes]:
    out = []
    for im in p["images"][:n]:
        try:
            r = requests.get(im["src"], headers=UA, timeout=60)
            if r.ok:
                out.append(r.content)
        except requests.RequestException:
            pass
    return out


# ---------------------------------------------------------------- Meta Graph API
def _check(r: requests.Response) -> dict:
    data = r.json() if r.content else {}
    if not r.ok or "error" in data:
        raise RuntimeError(f"Meta API napaka {r.status_code}: {data}")
    return data


def post_facebook_reel(video: Path, text: str) -> str:
    page, tok = os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"]
    start = _check(requests.post(f"{GRAPH}/{page}/video_reels",
                                 data={"upload_phase": "start", "access_token": tok}, timeout=60))
    vid = start["video_id"]
    size = video.stat().st_size
    with video.open("rb") as fh:
        _check(requests.post(start["upload_url"], data=fh, timeout=600,
                             headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}))
    _check(requests.post(f"{GRAPH}/{page}/video_reels", timeout=60, data={
        "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
        "description": text, "access_token": tok}))
    return vid


def post_instagram_reel(video: Path, text: str) -> str:
    ig, tok = os.environ["IG_USER_ID"], os.environ["FB_PAGE_TOKEN"]
    c = _check(requests.post(f"{GRAPH}/{ig}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": text,
        "share_to_feed": "true", "access_token": tok}))
    cid, size = c["id"], video.stat().st_size
    with video.open("rb") as fh:
        _check(requests.post(c["uri"], data=fh, timeout=600,
                             headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}))
    for _ in range(40):  # Instagram video obdeluje nekaj časa
        st = _check(requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code", "access_token": tok}, timeout=60))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram ni sprejel videa: {st}")
        time.sleep(15)
    pub = _check(requests.post(f"{GRAPH}/{ig}/media_publish", timeout=60,
                               data={"creation_id": cid, "access_token": tok}))
    return pub["id"]


# ---------------------------------------------------------------- zgodbe (stories)
def post_facebook_story(video: Path, text: str = "") -> str:
    page, tok = os.environ["FB_PAGE_ID"], os.environ["FB_PAGE_TOKEN"]
    start = _check(requests.post(f"{GRAPH}/{page}/video_stories",
                                 data={"upload_phase": "start", "access_token": tok}, timeout=60))
    vid = start["video_id"]
    size = video.stat().st_size
    with video.open("rb") as fh:
        _check(requests.post(start["upload_url"], data=fh, timeout=600,
                             headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}))
    res = _check(requests.post(f"{GRAPH}/{page}/video_stories", timeout=60, data={
        "upload_phase": "finish", "video_id": vid, "access_token": tok}))
    return res.get("post_id", vid)


def post_instagram_story(video: Path, text: str = "") -> str:
    ig, tok = os.environ["IG_USER_ID"], os.environ["FB_PAGE_TOKEN"]
    c = _check(requests.post(f"{GRAPH}/{ig}/media", timeout=60, data={
        "media_type": "STORIES", "upload_type": "resumable", "access_token": tok}))
    cid, size = c["id"], video.stat().st_size
    with video.open("rb") as fh:
        _check(requests.post(c["uri"], data=fh, timeout=600,
                             headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)}))
    for _ in range(40):
        st = _check(requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code", "access_token": tok}, timeout=60))
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram ni sprejel zgodbe: {st}")
        time.sleep(15)
    pub = _check(requests.post(f"{GRAPH}/{ig}/media_publish", timeout=60,
                               data={"creation_id": cid, "access_token": tok}))
    return pub["id"]


# ---------------------------------------------------------------- TikTok (angleško, za EU)
EU_SHIPPING = "~€15"
TAGS_EN = {"AKCIJA": "SALE", "NOVO V PONUDBI": "JUST IN", "RABLJENO": "PRE-OWNED", "NOVO": "BRAND NEW",
           "DODATKI": "ACCESSORIES"}


def describe_en(d: dict) -> dict:
    """Angleška različica opisa za napise v videu."""
    chips = []
    for c in d["chips"]:
        lc = c.lower()
        num = re.search(r"\d+", c)
        if lc == "nov aparat":
            chips.append("Brand new")
        elif "ohranjen" in lc:
            chips.append("Great condition")
        elif "omrežj" in lc:
            chips.append("Unlocked")
        elif "oprem" in lc:
            chips.append("Full box")
        elif "garancij" in lc:
            chips.append(f"{num.group()}-month warranty" if num and "mesec" in lc else "Warranty")
        elif "baterij" in lc:
            chips.append(f"Battery {num.group()}%" if num else "Battery tested")
    if not any("warranty" in c.lower() for c in chips):
        chips.append("Warranty")
    chips = list(dict.fromkeys(chips))[:3] + [f"EU shipping {EU_SHIPPING}"]
    name = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", d["name"])).strip()
    return {**d, "name": name, "tag": TAGS_EN.get(d["tag"], d["tag"]), "chips": chips, "link": d["link_en"],
            "info": ["Pre-owned · tested" if d["used"] else "Brand new · sealed", "Ships across the EU"]}


def _eur_en(v: float) -> str:
    e, c = int(v), round((v - int(v)) * 100)
    return f"{e} euros" + (f" {c:02d}" if c else "")


def spoken_name_en(name: str) -> str:
    s = re.sub(r"\(.*?\)", " ", name)
    s = re.sub(r"\b(\d+)\s?GB\s?/\s?\d+\s?GB\b", r"\1 gigs", s, flags=re.I)
    s = re.sub(r"\b(\d+)\s?GB\b", r"\1 gigs", s, flags=re.I)
    s = re.sub(r"\bDual\s?SIM\b", " ", s, flags=re.I)
    s = re.sub(r"\b5G\b", "5 G", s)
    return _loci_stevilke(s)


def tiktok_hook(d: dict, rnd: random.Random) -> tuple[str, str]:
    """(napis na zaslonu, izgovorjen uvod)"""
    p = int(d["price"])
    opts = [("PRICE CHECK", "Price check!"),
            (f"WOULD YOU PAY €{p} FOR THIS?", f"Would you pay {p} euros for this?"),
            ("DON'T OVERPAY FOR YOUR NEXT PHONE", "Don't overpay for your next phone."),
            ("JUST LANDED", "This one just landed in our shop.")]
    if d["discount"] >= 5:
        opts.append((f"-{d['discount']}% RIGHT NOW", f"{d['discount']} percent off, right now."))
    if d["used"]:
        opts.append(("FLAGSHIP FOR LESS", "Want a flagship without the flagship price?"))
    if praznicno.aktivno():
        opts += praznicno.EN_HOOKS * 2
    return rnd.choice(opts)


def tiktok_script(d: dict, spoken_hook: str, rnd: random.Random) -> str:
    name = spoken_name_en(d["name"])
    cond = "Pre-owned, tested, with warranty." if d["used"] else "Brand new, with warranty."
    if d["discount"] and d["regular"]:
        price = f"Was {_eur_en(d['regular'])}, now only {_eur_en(d['price'])}."
    else:
        price = f"Only {_eur_en(d['price'])}."
    cta = rnd.choice(["We ship anywhere in the EU for about 15 euros. Link in bio!",
                      "Shipping across the EU for around 15 euros. Grab it before it's gone. Link in bio!",
                      "EU-wide delivery, about 15 euros. Check the link in our bio!"])
    return f"{spoken_hook} The {name}. {cond} {price} {cta}"


def tiktok_caption(d: dict, screen_hook: str, rnd: random.Random) -> str:
    brands = ("apple", "iphone", "samsung", "xiaomi", "redmi", "poco", "huawei", "honor", "realme", "nokia",
              "motorola", "oneplus", "google", "pixel", "oppo", "vivo", "sony", "nothing")
    found = [w for w in re.findall(r"[a-z]+", d["name"].lower()) if w in brands][:2]
    price = f"€{d['price']:,.2f}" + (f" (was €{d['regular']:,.2f})" if d["discount"] and d["regular"] else "")
    first = rnd.choice(["📱", "🔥", "👀", "💸"]) + " " + screen_hook.capitalize()
    tags = ["#phonedeals", "#smartphone", *[f"#{b}" for b in found], "#techtok",
            "#refurbished" if d["used"] else "#newphone", "#europe", "#fyp", "#mobitrgovina"]
    name = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", " ", d["name"])).strip()
    lines = [first, f"{name} – {price}", ""]
    if praznicno.aktivno():
        lines.append(praznicno.EN_LINE)
        tags[1:1] = praznicno.EN_TAGS
    return "\n".join(lines + [f"🚚 EU shipping {EU_SHIPPING}", "✅ Warranty included", f"🛒 {d['link_en']} (link in bio)",
                              "", " ".join(dict.fromkeys(tags))])
