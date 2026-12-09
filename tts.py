"""Glas (Microsoft Edge nevronski glasovi prek paketa edge-tts).

Moški in ženski glas se izmenjujeta: vsak naslednji video dobi glas drugega spola kot prejšnji
(zapisano v state/glas.json), znotraj spola pa naključen glas, hitrost in rahlo višino, da si videi niso podobni.
"""
from __future__ import annotations

import asyncio
import json
import random
import subprocess
from pathlib import Path

# (glas, spol)
SL_GLASOVI = [("sl-SI-RokNeural", "m"), ("sl-SI-PetraNeural", "z")]
EN_GLASOVI = [
    ("en-US-AndrewNeural", "m"), ("en-US-BrianNeural", "m"), ("en-US-ChristopherNeural", "m"),
    ("en-GB-RyanNeural", "m"), ("en-AU-WilliamNeural", "m"),
    ("en-US-AvaNeural", "z"), ("en-US-EmmaNeural", "z"), ("en-US-JennyNeural", "z"),
    ("en-GB-SoniaNeural", "z"), ("en-AU-NatashaNeural", "z"),
]
# združljivost s staro kodo
VOICES = [g for g, _ in SL_GLASOVI]
EN_VOICES = [g for g, _ in EN_GLASOVI]

STANJE = Path(__file__).parent / "state" / "glas.json"


def _naslednji_spol(jezik: str) -> str:
    try:
        st = json.loads(STANJE.read_text())
    except Exception:
        st = {}
    zadnji = st.get(jezik)
    spol = "z" if zadnji == "m" else "m" if zadnji == "z" else random.choice("mz")
    st[jezik] = spol
    try:
        STANJE.parent.mkdir(exist_ok=True)
        STANJE.write_text(json.dumps(st))
    except Exception as e:
        print(f"Stanje glasu ni zapisano: {e}")
    return spol


def _izberi(en: bool) -> str:
    seznam = EN_GLASOVI if en else SL_GLASOVI
    spol = _naslednji_spol("en" if en else "sl")
    return random.choice([g for g, s in seznam if s == spol])


def speak(text: str, out: Path, voice: str | None = None, en: bool = False) -> tuple[Path, float] | None:
    """Vrne (mp3, trajanje v s) ali None, če glas ni na voljo – video gre potem samo z glasbo."""
    try:
        import edge_tts

        kandidati = [voice] if voice else []
        v = voice or _izberi(en)
        if not voice:  # če izbrani glas odpove, poskusi še drugega istega spola, nato katerega koli
            seznam = EN_GLASOVI if en else SL_GLASOVI
            spol = dict(seznam)[v]
            kandidati = [v] + [g for g, s in seznam if s == spol and g != v] + [g for g, s in seznam if s != spol]
        rate = random.choice(["+6%", "+10%", "+14%"] if en else ["+0%", "+5%", "+8%"])
        pitch = random.choice(["-2Hz", "+0Hz", "+2Hz"])
        napaka = None
        for g in kandidati[:3]:
            try:
                asyncio.run(edge_tts.Communicate(text, g, rate=rate, pitch=pitch).save(str(out)))
                print(f"Glas: {g}")
                break
            except Exception as e:
                napaka = e
        else:
            raise napaka or RuntimeError("ni glasu")
        dur = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)]).strip())
        return out, dur
    except Exception as e:  # brez glasu raje objavimo kot nič
        print(f"Glas ni uspel: {e}")
        return None
