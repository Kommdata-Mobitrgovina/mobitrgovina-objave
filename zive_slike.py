"""Prave fotografije za ozadja videov (namesto risanih prizorov).

Viri brez ključa in brez avtorskih omejitev:
  1. Openverse (api.openverse.org) – samo licenci CC0 in »Public Domain Mark«, samo fotografije, brez »mature«,
  2. Wikimedia Commons – samo CC0 in javna last.
Fotografije se iščejo po temi (prazniki: lučke, smrečica, sneg, darila; sicer: telefoni, mesto, lučke …),
se prenesejo enkrat na zagon in se v videu počasi približujejo (Ken Burns). Če prenos ne uspe, video ostane
v dosedanji podobi. Izklop: ZIVE_SLIKE=0.
"""
from __future__ import annotations

import io
import os
import random
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageOps

UA = {"User-Agent": "mobitrgovina-social/2.1 (+https://mobitrgovina.com)"}
OPENVERSE = "https://api.openverse.org/v1/images/"
COMMONS = "https://commons.wikimedia.org/w/api.php"
MAX_BYTES = 18_000_000

# teme iskanja (angleško, ker so tako opisane fotografije)
TEME = {
    "prazniki": ["christmas lights bokeh", "christmas tree lights", "christmas ornaments", "wrapped gifts",
                 "christmas market night", "snowy street night", "christmas decoration", "winter snow lights",
                 "christmas candles", "christmas wreath", "gingerbread cookies", "snowy forest",
                 "christmas fireplace", "christmas presents tree", "advent candles", "snow covered village"],
    "splosno": ["city lights night", "bokeh lights", "smartphone on table", "modern shop interior",
                "coffee table smartphone", "winter city street"],
    "odkup": ["smartphones on table", "smartphone in hand", "mobile phones", "hand holding phone"],
    "retro": ["old mobile phone", "nokia phone", "vintage cell phone"],
    "phone": ["smartphone in hand", "using smartphone", "smartphone screen"],
    "chat": ["texting on phone", "person texting smartphone", "smartphone messaging"],
    "battery": ["phone charging", "smartphone charger", "charging cable phone"],
}

_cache: dict[str, list[dict]] = {}
viri: list[str] = []  # kaj je bilo uporabljeno (za opombo pri objavi in pregled)


def vklopljeno() -> bool:
    return os.environ.get("ZIVE_SLIKE", "1").strip().lower() not in ("0", "ne", "off", "false")


def _openverse(q: str) -> list[dict]:
    r = requests.get(OPENVERSE, headers=UA, timeout=30, params={
        "q": q, "license": "cc0,pdm", "category": "photograph", "mature": "false", "size": "large",
        "page_size": 20})
    r.raise_for_status()
    out = []
    for x in r.json().get("results", []):
        w, h = x.get("width") or 0, x.get("height") or 0
        if x.get("url") and min(w, h) >= 900 and (x.get("filetype") or "jpg").lower() in ("jpg", "jpeg", "png", "webp"):
            out.append({"url": x["url"], "w": w, "h": h, "naslov": (x.get("title") or "")[:80],
                        "vir": x.get("foreign_landing_url") or x["url"], "licenca": (x.get("license") or "").upper()})
    return out


def _commons(q: str) -> list[dict]:
    r = requests.get(COMMONS, headers=UA, timeout=30, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": 30, "prop": "imageinfo",
        "iiprop": "url|size|extmetadata", "iiurlwidth": 1600})
    r.raise_for_status()
    out = []
    for p in (r.json().get("query", {}).get("pages", {}) or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        lic = ((ii.get("extmetadata") or {}).get("LicenseShortName") or {}).get("value", "")
        if not (lic.lower().startswith("cc0") or "public domain" in lic.lower()):
            continue
        if min(ii.get("width", 0), ii.get("height", 0)) < 900 or not ii.get("thumburl"):
            continue
        out.append({"url": ii["thumburl"], "w": ii["width"], "h": ii["height"], "naslov": p.get("title", "")[:80],
                    "vir": ii.get("descriptionurl", ii["thumburl"]), "licenca": lic})
    return out


def _isci(q: str) -> list[dict]:
    if q in _cache:
        return _cache[q]
    res: list[dict] = []
    for fn in (_openverse, _commons):
        try:
            res = fn(q)
        except Exception as e:  # en vir ne sme ustaviti objave
            print(f"Fotografije ({fn.__name__}, {q}): {e}")
            res = []
        if len(res) >= 3:
            break
    _cache[q] = res
    return res


def _prenesi(url: str) -> Image.Image | None:
    try:
        with requests.get(url, headers=UA, timeout=60, stream=True) as r:
            r.raise_for_status()
            buf = io.BytesIO()
            for chunk in r.iter_content(256 * 1024):
                buf.write(chunk)
                if buf.tell() > MAX_BYTES:
                    return None
        im = Image.open(io.BytesIO(buf.getvalue()))
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((2400, 2400))
        return im
    except Exception as e:
        print(f"Fotografija ni prenesena: {e}")
        return None


def fotografija(tema: str, rnd: random.Random) -> Image.Image | None:
    """Ena naključna prava fotografija na temo (ali None)."""
    if not vklopljeno():
        return None
    poizvedbe = list(TEME.get(tema, [tema]))
    rnd.shuffle(poizvedbe)
    for q in poizvedbe[:3]:
        kandidati = _isci(q)
        rnd.shuffle(kandidati)
        for k in kandidati[:4]:
            im = _prenesi(k["url"])
            if im is not None:
                viri.append(f"{k['naslov'] or 'fotografija'} ({k['licenca']}) – {k['vir']}")
                return im
    return None


# ---------------------------------------------------------------- uporaba v videu
def cover(im: Image.Image, w: int, h: int) -> Image.Image:
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.45))


class KenBurns:
    """Fotografija čez cel zaslon, ki se počasi približa ali oddalji in rahlo premakne; čez njo zatemnitev,
    da je besedilo berljivo."""

    def __init__(self, im: Image.Image, w: int, h: int, rnd: random.Random, tint=(10, 12, 18), moc=1.0, blur=0.0):
        self.w, self.h = w, h
        m = 1.16
        src = cover(im, int(w * m), int(h * m))
        if blur:
            src = src.filter(ImageFilter.GaussianBlur(blur))
        self.src = src
        self.z0, self.z1 = rnd.choice([(1.0, m), (m, 1.02)])
        self.p0 = (rnd.uniform(0.2, 0.8), rnd.uniform(0.2, 0.8))
        self.p1 = (rnd.uniform(0.2, 0.8), rnd.uniform(0.2, 0.8))
        # zatemnitev: zgoraj (glava), sredina svetlejša, spodaj (besedilo) temnejša
        col = Image.new("L", (1, h))
        for y in range(h):
            k = y / (h - 1)
            a = 150 - 80 * (1 - abs(k - 0.42) / 0.42) if k < 0.42 else 70 + 150 * (k - 0.42) / 0.58
            col.putpixel((0, y), max(0, min(255, int(a * moc))))
        alpha = col.resize((w, h))
        self.tint = Image.new("RGBA", (w, h), tuple(tint) + (0,))
        self.tint.putalpha(alpha)

    def frame(self, s: float, T: float) -> Image.Image:
        u = max(0.0, min(1.0, s / max(T, 0.1)))
        u = u * u * (3 - 2 * u)
        z = self.z0 + (self.z1 - self.z0) * u
        cw, ch = self.src.width / z, self.src.height / z
        px = self.p0[0] + (self.p1[0] - self.p0[0]) * u
        py = self.p0[1] + (self.p1[1] - self.p0[1]) * u
        x, y = (self.src.width - cw) * px, (self.src.height - ch) * py
        f = self.src.resize((self.w, self.h), Image.BILINEAR, box=(x, y, x + cw, y + ch)).convert("RGBA")
        f.alpha_composite(self.tint)
        return f


def kartica(im: Image.Image, pad: int = 46, border=None, radius: int = 46) -> Image.Image:
    """Izdelek (izrez) na beli kartici z zaobljenimi robovi – kot fotografija na mizi."""
    w, h = im.width + 2 * pad, im.height + 2 * pad
    k = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(k)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=(255, 255, 255, 250),
                        outline=border, width=7 if border else 0)
    k.alpha_composite(im, (pad, pad))
    return k


def okvir(foto: Image.Image, w: int, h: int, border: int = 22) -> Image.Image:
    """Prava fotografija v belem okvirju (kot natisnjena fotografija) – namesto risanega rekvizita."""
    k = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(k)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=26, fill=(255, 255, 255, 255))
    inner = cover(foto, w - 2 * border, h - 2 * border).convert("RGBA")
    mask = Image.new("L", inner.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, inner.width - 1, inner.height - 1], radius=14, fill=255)
    k.paste(inner, (border, border), mask)
    return k


def senca(frame: Image.Image, box, radius: int = 46, alpha: int = 110, blur: int = 26, dy: int = 22):
    sh = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    ImageDraw.Draw(sh).rounded_rectangle([x0 + 10, y0 + dy, x1 - 10, y1 + dy], radius=radius, fill=(0, 0, 0, alpha))
    frame.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))


def zapisi_vire(pot: Path):
    if viri:
        pot.write_text("\n".join(viri) + "\n")
