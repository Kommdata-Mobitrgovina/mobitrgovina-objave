"""Pravi video posnetki za ozadja (namesto ali poleg fotografij).

Posnetki so v mapi `ozadja/` (seznam in viri v `ozadja/posnetki.json`). Gre za brezplačne posnetke s Pexels
(licenca Pexels: brezplačna uporaba, tudi v oglasih, navedba vira ni obvezna), obrezane na 1080x1920 in 10 s.
Vsak video združi 2–3 različne posnetke – vsak prizor dobi svojega (npr. telefon v roki → smrečica z lučkami →
darila), čez pa gre zatemnitev, da je besedilo berljivo.

V prazničnem času ima približno 3 od 4 videov pravi posnetek v ozadju, ostali pravo fotografijo (zive_slike.py).
Izven praznikov se uporabijo samo posnetki brez prazničnih motivov (če jih je dovolj), sicer fotografije.
Izklop: spremenljivka ZIVI_POSNETKI=0. Nov posnetek: dodajte .mp4 (1080x1920) v `ozadja/` in vrstico v posnetki.json.
"""
from __future__ import annotations

import json
import os
import random
import subprocess
from pathlib import Path

from PIL import Image

MAPA = Path(__file__).parent / "ozadja"
FPS = 30
DELEZ = 0.75  # delež videov s pravim posnetkom v ozadju

viri: list[str] = []  # uporabljeni posnetki (za .txt ob videu)


def vklopljeno() -> bool:
    return os.environ.get("ZIVI_POSNETKI", "1").strip().lower() not in ("0", "ne", "off", "false")


def _seznam() -> list[dict]:
    try:
        vsi = json.loads((MAPA / "posnetki.json").read_text())
    except Exception as e:
        print(f"Posnetki: seznam ni berljiv: {e}")
        return []
    return [p for p in vsi if (MAPA / p["datoteka"]).is_file()]


def _trajanje(pot: Path) -> float:
    try:
        return float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(pot)]).strip())
    except Exception:
        return 0.0


def izberi(rnd: random.Random, praznicno: bool, n: int = 3) -> list[dict]:
    """Do n različnih posnetkov, izmenično »telefon« in »bozic«, da se pravi telefoni in praznično vzdušje
    prepletata. Prazen seznam = brez posnetka (video gre s fotografijo)."""
    if not vklopljeno():
        return []
    vsi = _seznam()
    if not praznicno:
        vsi = [p for p in vsi if not p.get("praznicno")]
    if len(vsi) < 2 or rnd.random() > DELEZ:
        return []
    tel = [p for p in vsi if p.get("tema") == "telefon"]
    boz = [p for p in vsi if p.get("tema") != "telefon"]
    rnd.shuffle(tel)
    rnd.shuffle(boz)
    vrste = [tel, boz] if rnd.random() < 0.5 else [boz, tel]
    out: list[dict] = []
    i = 0
    while len(out) < n and (tel or boz):
        vir = vrste[i % 2] or vrste[(i + 1) % 2]
        out.append(vir.pop())
        i += 1
    return out


def _zatemnitev(w: int, h: int, tint, moc: float) -> Image.Image:
    """Enaka zatemnitev kot pri fotografijah: zgoraj (glava) in spodaj (besedilo) temneje, sredina svetlejša."""
    col = Image.new("L", (1, h))
    for y in range(h):
        k = y / (h - 1)
        a = 150 - 80 * (1 - abs(k - 0.42) / 0.42) if k < 0.42 else 70 + 150 * (k - 0.42) / 0.58
        col.putpixel((0, y), max(0, min(255, int(a * moc))))
    t = Image.new("RGBA", (w, h), tuple(tint) + (0,))
    t.putalpha(col.resize((w, h)))
    return t


class VideoOzadje:
    """Ozadje iz pravih posnetkov. Vmesnik je enak kot pri zive_slike.KenBurns: frame(s, T) → RGBA slika.
    Sličice se berejo zaporedno iz ffmpeg (brez nalaganja celega videa v pomnilnik)."""

    def __init__(self, posnetki: list[dict], w: int, h: int, rnd: random.Random, tint=(10, 12, 18), moc=1.0,
                 blur=0.0):
        self.w, self.h = w, h
        self.rnd = rnd
        self.posnetki = posnetki
        self.blur = blur
        self.tint = _zatemnitev(w, h, tint, moc)
        self.cuts_fn = None  # nastavi Base: meje prizorov, da se posnetek zamenja ob menjavi prizora
        self.proc = None
        self.idx = -1
        self.cur: Image.Image | None = None
        for p in posnetki:
            viri.append(f"{p.get('opis', p['datoteka'])} (Pexels) – {p.get('vir', '')}")

    def _start(self, T: float):
        cuts = [c for c in (self.cuts_fn(T) if self.cuts_fn else [T / 3, 2 * T / 3]) if 0.5 < c < T - 0.5]
        meje = [0.0] + cuts + [T + 0.5]
        # zadnji kratek prizor (npr. zaključna kartica) obdrži prejšnji posnetek
        segs = []
        for a, b in zip(meje, meje[1:]):
            if segs and b - a < 2.6:
                segs[-1] = (segs[-1][0], b)
            else:
                segs.append((a, b))
        cmd = ["ffmpeg", "-v", "error"]
        filt = []
        for i, (a, b) in enumerate(segs):
            p = self.posnetki[i % len(self.posnetki)]
            pot = MAPA / p["datoteka"]
            dur = b - a
            D = _trajanje(pot)
            ss = self.rnd.uniform(0, max(0.0, D - dur - 0.1)) if D > dur else 0.0
            cmd += ["-stream_loop", "-1", "-ss", f"{ss:.2f}", "-i", str(pot)]
            g = f",gblur=sigma={self.blur:.1f}" if self.blur > 0 else ""
            filt.append(f"[{i}:v]scale={self.w}:{self.h}:force_original_aspect_ratio=increase,"
                        f"crop={self.w}:{self.h},fps={FPS},setsar=1{g},trim=duration={dur:.3f},"
                        f"setpts=PTS-STARTPTS[v{i}]")
        filt.append("".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0[o]")
        cmd += ["-filter_complex", ";".join(filt), "-map", "[o]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)

    def _beri(self) -> bool:
        n = self.w * self.h * 3
        buf = self.proc.stdout.read(n) if self.proc else b""
        if len(buf) < n:
            return False
        self.cur = Image.frombuffer("RGB", (self.w, self.h), buf, "raw", "RGB", 0, 1).convert("RGBA")
        self.cur.alpha_composite(self.tint)
        self.idx += 1
        return True

    def frame(self, s: float, T: float) -> Image.Image:
        if self.proc is None:
            self._start(T)
        want = int(round(s * FPS))
        while self.idx < want:
            if not self._beri():
                break
        if self.cur is None:  # posnetek se ni odprl: temno ozadje, da video vseeno nastane
            self.cur = Image.new("RGBA", (self.w, self.h), (12, 14, 20, 255))
            self.cur.alpha_composite(self.tint)
        return self.cur.copy()

    def __del__(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
        except Exception:
            pass
