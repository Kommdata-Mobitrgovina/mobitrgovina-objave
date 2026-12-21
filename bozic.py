"""Božični oglasi 21.–24. 12. 2026 ob 18:15 (Mark, 21. 12.): vnaprej narejen video namesto običajne objave.

Tik pred objavo se cena in zaloga preverita v trgovini; če se ne ujemata z videom, main.py objavi običajno vsebino.
Po praznikih se lahko izbriše skupaj z bozic-*.mp4 in klicem v main.py.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import obvestila
import social

TRGOVINA = "Na mobitrgovina.com ali v trgovini v BTC Cityju (Hala 9)."
OGLASI = {  # datum: (video, ID izdelka ali None, cena v videu, besedilo)
    "2026-12-21": ("bozic-i17pm.mp4", 198489, "1229.99",
                   "Darilo, ki ga opazi vsak 🎁\n\niPhone 17 Pro Max, 256 GB, Cosmic Orange – nov, z vso originalno opremo in "
                   f"12 meseci garancije.\n\nCena: 1.229,99 € (z DDV)\n\n{TRGOVINA}\n\n"
                   "#mobitrgovina #božič #darila #iPhone17ProMax #Apple"),
    "2026-12-22": ("bozic-odkup.mp4", None, "",
                   "Stari telefon v predalu? Iz njega naredimo denar za darila 💶\n\nPrinesite ga v trgovino v BTC Cityju "
                   "(Hala 9) ali ga pošljite po pošti. Pregledamo ga in vam ponudimo ceno. Ko se strinjate, dobite denar.\n\n"
                   "Odkupujemo nove in rabljene telefone, ki v celoti delujejo. Ceno preverite na mobitrgovina.com.\n\n"
                   "#mobitrgovina #odkuptelefonov #gotovina #Ljubljana"),
    "2026-12-23": ("bozic-i17e.mp4", 216477, "799.99",
                   "Prvi iPhone pod jelko 🎄\n\niPhone 17e, 256 GB, Black – nov (odprta embalaža, neaktiviran), z 12 meseci "
                   f"garancije.\n\nCena: 799,99 € (z DDV)\n\n{TRGOVINA}\n\n#mobitrgovina #božič #darila #iPhone17e #Apple"),
    "2026-12-24": ("bozic-s26.mp4", 199044, "799.99",
                   "Majhen v roki, velik pod jelko 💙\n\nSamsung Galaxy S26, 256 GB, Sky Blue – nov, z vso originalno opremo in "
                   f"24 meseci garancije.\n\nCena: 799,99 € (z DDV)\n\n{TRGOVINA}\n\n"
                   "#mobitrgovina #božič #darila #GalaxyS26 #Samsung"),
}


def objavi(dry: bool, slot: str, fmt: str, st: dict, danes: str | None = None) -> int | None:
    """Vrne izhodno kodo ali None, kadar naj main.py nadaljuje z običajno objavo."""
    if not (fmt == "reel" or slot == "odkup"):  # samo termin ob 18:15
        return None
    danes = danes or datetime.now(ZoneInfo("Europe/Ljubljana")).strftime("%Y-%m-%d")
    kljuc = f"bozic-{danes}"
    if danes not in OGLASI or kljuc in st:
        return None
    datoteka, pid, cena, besedilo = OGLASI[danes]
    mp4 = Path(__file__).parent / datoteka
    if pid:
        try:
            p = social.wc_get(f"products/{pid}")
            v_redu = (p["status"] == "publish" and p["stock_status"] == "instock"
                      and round(float(p["price"]) * 100) == round(float(cena) * 100))
        except Exception as e:  # brez potrjene cene oglasa ne objavimo
            print(f"Božični oglas: cene ni mogoče preveriti ({type(e).__name__}).", file=sys.stderr)
            v_redu = False
        if not v_redu:
            obvestila.send(f"ℹ️ Božični oglas {datoteka} izpuščen: cena ali zaloga se ne ujema z videom. Objavljam običajno vsebino.")
            return None
    if dry:
        print(f"DRY_RUN: božični oglas {datoteka} pripravljen, cena potrjena, nič objavljeno.\n{besedilo}")
        return 0
    uspelo, rez = False, []
    for ime, fn in (("Facebook Reel", social.post_facebook_reel), ("Instagram Reel", social.post_instagram_reel)):
        try:
            print(f"{ime}: objavljeno {fn(mp4, besedilo)}")
            uspelo = True
            rez.append(f"✅ {ime}")
        except Exception as e:  # ena platforma ne sme ustaviti druge
            print(f"{ime}: NAPAKA {e}", file=sys.stderr)
            rez.append(f"❌ {ime}: {str(e)[:150]}")
    obvestila.send(f"{'🎄' if uspelo else '⚠️'} Božični oglas – {datoteka}\n" + "\n".join(rez))
    if uspelo:
        st[kljuc] = datetime.now(timezone.utc).isoformat()
        social.save_state(st)
    return 0 if uspelo else 1
