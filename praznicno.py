"""Praznična podoba objav (1. 12. – 6. 1., po slovenskem času): barve, sneg, lučke in praznične vrstice v besedilih.

Vklop in izklop sta samodejna po datumu. Ročno: spremenljivka PRAZNICNO=0 (vedno izklopljeno) ali PRAZNICNO=1
(vedno vklopljeno, npr. za preizkus). Popustov ne obljubljamo – samo »darilo«, »prazniki«, »za pod smrečico«.
"""
from __future__ import annotations

import math
import os
import random
from datetime import date, datetime, timezone

from PIL import Image, ImageDraw, ImageFilter

try:
    from zoneinfo import ZoneInfo

    TZ = ZoneInfo("Europe/Ljubljana")
except Exception:  # brez podatkov o časovnih pasovih: UTC je dovolj natančen za datum
    TZ = timezone.utc


def danes() -> date:
    return datetime.now(TZ).date()


def aktivno(dan: date | None = None) -> bool:
    v = os.environ.get("PRAZNICNO", "").strip().lower()
    if v in ("0", "ne", "off", "false", "izklop"):
        return False
    if v in ("1", "da", "on", "true", "vklop"):
        return True
    dan = dan or danes()
    return dan.month == 12 or (dan.month == 1 and dan.day <= 6)


# ---------------------------------------------------------------- barve (dodajo se k video.THEMES)
GOLD = (255, 205, 60)
THEMES = {
    "bozic_rdeca": dict(top=(122, 12, 24), bottom=(58, 6, 14), text=(255, 255, 255), sub=(255, 218, 205),
                        accent=GOLD, head=GOLD, head_text=(110, 10, 22), card=(255, 255, 255),
                        chip=(255, 255, 255, 46), glow=(255, 160, 70), on_accent=(90, 8, 18)),
    "bozic_zelena": dict(top=(10, 60, 36), bottom=(5, 30, 19), text=(255, 255, 255), sub=(212, 236, 218),
                         accent=GOLD, head=GOLD, head_text=(8, 48, 28), card=(255, 255, 255),
                         chip=(255, 255, 255, 42), glow=(255, 214, 120), on_accent=(8, 40, 24)),
    "zimska_noc": dict(top=(14, 22, 50), bottom=(30, 42, 84), text=(255, 255, 255), sub=(204, 214, 238),
                       accent=GOLD, head=(255, 255, 255), head_text=(14, 22, 50), card=(255, 255, 255),
                       chip=(255, 255, 255, 40), glow=(130, 165, 255), on_accent=(14, 22, 50)),
    "zlata_noc": dict(top=(46, 26, 10), bottom=(20, 11, 5), text=(255, 255, 255), sub=(240, 224, 196),
                      accent=GOLD, head=GOLD, head_text=(46, 26, 10), card=(255, 255, 255),
                      chip=(255, 255, 255, 40), glow=(255, 190, 90), on_accent=(46, 26, 10)),
    "snezna_modra": dict(top=(16, 50, 84), bottom=(8, 26, 48), text=(255, 255, 255), sub=(214, 232, 246),
                         accent=(235, 45, 60), head=(255, 255, 255), head_text=(16, 50, 84), card=(255, 255, 255),
                         chip=(255, 255, 255, 40), glow=(170, 215, 255), on_accent=(255, 255, 255)),
}

# Nov videz 2027 (18. 12. 2026): svežejše barve namesto samih rdeče-zelenih božičnih; mešajo se z božičnimi
NOVI_THEMES = {
    "leto2027_neon": dict(top=(12, 10, 34), bottom=(44, 18, 84), text=(255, 255, 255), sub=(214, 208, 244),
                          accent=(190, 255, 70), head=(190, 255, 70), head_text=(12, 10, 34), card=(255, 255, 255),
                          chip=(255, 255, 255, 40), glow=(150, 90, 255), on_accent=(12, 10, 34)),
    "leto2027_koral": dict(top=(255, 122, 92), bottom=(214, 52, 98), text=(255, 255, 255), sub=(255, 232, 224),
                           accent=(255, 240, 150), head=(255, 255, 255), head_text=(190, 40, 84), card=(255, 255, 255),
                           chip=(255, 255, 255, 50), glow=(255, 214, 160), on_accent=(120, 20, 56)),
    "leto2027_mint": dict(top=(8, 52, 58), bottom=(4, 26, 34), text=(255, 255, 255), sub=(200, 236, 232),
                          accent=(255, 112, 84), head=(255, 112, 84), head_text=(255, 255, 255), card=(255, 255, 255),
                          chip=(255, 255, 255, 40), glow=(80, 230, 200), on_accent=(255, 255, 255)),
    "leto2027_srebro": dict(top=(26, 30, 44), bottom=(8, 10, 18), text=(255, 255, 255), sub=(196, 204, 220),
                            accent=(120, 210, 255), head=(230, 236, 246), head_text=(14, 18, 30), card=(255, 255, 255),
                            chip=(255, 255, 255, 36), glow=(120, 210, 255), on_accent=(8, 10, 18)),
}

# vsi ostali (svetla) slogi imajo temno besedilo; ko je ozadje fotografija, potrebujemo svetlo besedilo
FOTO_THEMES = {
    "foto_temna": dict(top=(10, 12, 18), bottom=(10, 12, 18), text=(255, 255, 255), sub=(222, 226, 234),
                       accent=(230, 40, 55), head=(255, 255, 255), head_text=(16, 32, 64), card=(255, 255, 255),
                       chip=(255, 255, 255, 44), glow=None, on_accent=(255, 255, 255)),
    "foto_modra": dict(top=(10, 22, 52), bottom=(10, 22, 52), text=(255, 255, 255), sub=(214, 222, 240),
                       accent=(255, 196, 0), head=(255, 196, 0), head_text=(12, 15, 22), card=(255, 255, 255),
                       chip=(255, 255, 255, 44), glow=None, on_accent=(12, 15, 22)),
}


# ---------------------------------------------------------------- sneg in lučke
class Sneg:
    """Rahlo sneženje čez cel video (enakomerno, brez »risanega« videza)."""

    def __init__(self, rnd: random.Random, w: int, h: int, n: int = 70):
        self.w, self.h = w, h
        self.flakes = [(rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(1.6, 5.2), rnd.uniform(40, 120),
                        rnd.uniform(0, 6.28), rnd.uniform(110, 215)) for _ in range(n)]

    def draw(self, frame: Image.Image, s: float):
        layer = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for x, y, r, v, ph, a in self.flakes:
            cy = (y + v * s) % (self.h + 20) - 10
            cx = (x + 26 * math.sin(s * 0.9 + ph)) % self.w
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, int(a)))
        frame.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.7)))


class Lucke:
    """Niz lučk pod glavo, lučke rahlo utripajo."""

    COLORS = [(255, 70, 70), (255, 205, 60), (90, 210, 120), (90, 170, 255), (255, 255, 255)]

    def __init__(self, rnd: random.Random, w: int, y: int = 222, n: int = 15):
        self.w, self.y, self.n = w, y, n
        self.ph = [rnd.uniform(0, 6.28) for _ in range(n)]
        self.col = [self.COLORS[i % len(self.COLORS)] for i in range(n)]

    def draw(self, frame: Image.Image, s: float):
        layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        seg = self.w / (self.n - 1)
        pts = []
        for i in range(81):  # žica z rahlimi loki
            x = i * self.w / 80
            k = (x % seg) / seg
            pts.append((x, self.y + 22 * math.sin(math.pi * k)))
        d.line(pts, fill=(40, 40, 40, 220), width=3)
        glow = Image.new("RGBA", frame.size, (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        for i in range(self.n):
            x = 30 + i * (self.w - 60) / (self.n - 1)
            k = (x % seg) / seg
            y = self.y + 22 * math.sin(math.pi * k) + 16
            on = 0.55 + 0.45 * math.sin(s * 3.1 + self.ph[i])
            c = self.col[i]
            g.ellipse([x - 22, y - 18, x + 22, y + 30], fill=c + (int(110 * on),))
            d.rounded_rectangle([x - 5, y - 12, x + 5, y - 2], radius=2, fill=(70, 70, 70, 255))
            d.ellipse([x - 9, y - 4, x + 9, y + 20], fill=c + (int(150 + 105 * on),))
        frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
        frame.alpha_composite(layer)


# ---------------------------------------------------------------- besedila (SL za FB/IG, EN za TikTok)
SL_VRSTICE = ["🎄 Ideja za praznično darilo", "🎁 Darilo, ki res pride prav", "✨ Za pod smrečico",
              "🎄 Praznično darilo za vaše najbližje"]
SL_TAGS = "#darilo #prazniki #bozic"
SL_UVODI_TELEFON = ["Iščete darilo za praznike?", "Darilo, ki res pride prav.", "Za pod smrečico!",
                    "Praznično darilo za vaše najbližje."]
SL_UVODI_DODATKI = ["Majhno darilo, ki pride prav.", "Za pod smrečico imamo tudi dodatke."]
EN_HOOKS = [("CHRISTMAS GIFT IDEA", "Looking for a Christmas gift?"),
            ("THE GIFT THEY'LL ACTUALLY USE", "Here's a gift they'll actually use.")]
EN_LINE = "🎄 Gift idea for the holidays"
EN_TAGS = ["#christmasgift", "#giftideas"]


def sl_vrstica(rnd: random.Random) -> str:
    return rnd.choice(SL_VRSTICE)
