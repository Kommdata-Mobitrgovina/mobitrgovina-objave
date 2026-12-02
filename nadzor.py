"""Nadzor spletne strani mobitrgovina.com (GitHub Actions, preverjanje vsakih 5 minut v zanki).

Preveri naslovnico, trgovino, stran za odkup in podatke trgovine (Store API, mimo predpomnilnika).
Ob izpadu ali zelo počasnem odzivu pošlje Marku obvestilo na Telegram, ob ponovnem delovanju pa sporoči,
koliko časa je trajal izpad. Samo branje – na strani ničesar ne spreminja.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

STANJE = Path(".nadzor") / "stanje.json"
CHAT = Path("state") / "telegram.json"
UA = "mobitrgovina-nadzor/1.0 (+https://mobitrgovina.com)"
POCASI_S = 8.0            # odziv nad toliko sekund šteje kot počasen
PONOVI_OPOZORILO_MIN = 30  # med izpadom ponovno opozori vsakih 30 minut
NAPAKE = ("There has been a critical error", "kritična napaka", "Error establishing a database connection",
          "Fatal error", "Briefly unavailable for scheduled maintenance", "502 Bad Gateway", "504 Gateway")


def preveri_vse() -> list[dict]:
    ts = int(time.time())
    return [
        preveri("Naslovnica", "https://mobitrgovina.com/", "MobiTrgovina"),
        preveri("Naslovnica brez predpomnilnika", f"https://mobitrgovina.com/?nadzor={ts}", "MobiTrgovina"),
        preveri("Trgovina", "https://mobitrgovina.com/trgovina/", "MobiTrgovina"),
        preveri("Odkup", "https://mobitrgovina.com/odkup-telefona/", "MobiTrgovina"),
        preveri("Podatki trgovine (API)", f"https://mobitrgovina.com/?rest_route=/wc/store/v1/products&per_page=1&nadzor={ts}", '"id"'),
    ]


def preveri(ime: str, url: str, oznaka: str) -> dict:
    t0 = time.monotonic()
    koda, telo, napaka = 0, "", ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            koda = r.status
            telo = r.read(600_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        koda = e.code
        try:
            telo = e.read(200_000).decode("utf-8", "replace")
        except Exception:
            telo = ""
        napaka = f"HTTP {e.code}"
    except Exception as e:  # časovna omejitev, DNS, zavrnjena povezava …
        napaka = type(e).__name__ + ": " + str(e)[:120]
    cas = round(time.monotonic() - t0, 2)
    ok = koda == 200 and oznaka in telo and not any(n in telo for n in NAPAKE)
    if not napaka and not ok:
        najdena = next((n for n in NAPAKE if n in telo), "")
        napaka = f"HTTP {koda}" + (f", na strani: »{najdena}«" if najdena else ", manjka pričakovana vsebina")
    return {"ime": ime, "url": url.split("?")[0], "ok": ok, "koda": koda, "cas": cas, "napaka": napaka}


def telegram(besedilo: str) -> None:
    tok = os.environ.get("TELEGRAM_TOKEN")
    if not tok or not CHAT.exists():
        print("Telegram ni nastavljen.")
        return
    cid = json.loads(CHAT.read_text()).get("chat_id")
    data = urllib.parse.urlencode({"chat_id": cid, "text": besedilo, "disable_web_page_preview": "true"}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", data=data), timeout=30)
    except Exception as e:
        print(f"Telegram ni uspel: {type(e).__name__}")


def main() -> int:
    zdaj = time.time()
    st = json.loads(STANJE.read_text()) if STANJE.exists() else {}
    rez = preveri_vse()
    if not all(r["ok"] for r in rez):          # napaka? počakaj in preveri še enkrat, da ni bil samo trenutni zastoj
        time.sleep(20)
        rez = preveri_vse()
    slabi = [r for r in rez if not r["ok"]]
    pocasni = [r for r in rez if r["ok"] and r["cas"] > POCASI_S]
    ura = datetime.now(timezone.utc).astimezone().strftime("%H:%M")
    for r in rez:
        print(f"{ura} {'OK ' if r['ok'] else 'NAPAKA'} {r['cas']:>6.2f} s  {r['ime']}  {r['napaka']}", flush=True)

    if slabi:
        zacetek = st.get("izpad_od") or zdaj
        zadnje = st.get("zadnje_opozorilo", 0)
        if not st.get("izpad_od") or zdaj - zadnje >= PONOVI_OPOZORILO_MIN * 60:
            vrstice = "\n".join(f"• {r['ime']}: {r['napaka']} ({r['cas']} s)" for r in slabi)
            traja = int((zdaj - zacetek) / 60)
            glava = "🚨 mobitrgovina.com NE DELUJE" if len(slabi) >= 3 else "⚠️ Del strani mobitrgovina.com ne deluje"
            telegram(f"{glava}{f' (že {traja} min)' if traja else ''}\n{vrstice}\nPreverjeno dvakrat v 20 s.")
            st["zadnje_opozorilo"] = zdaj
        st["izpad_od"] = zacetek
    else:
        if st.get("izpad_od"):
            traja = max(1, int((zdaj - st["izpad_od"]) / 60))
            telegram(f"✅ mobitrgovina.com spet deluje (izpad približno {traja} min). Najpočasnejši odziv: "
                     f"{max(r['cas'] for r in rez)} s.")
        st.pop("izpad_od", None)
        st.pop("zadnje_opozorilo", None)

    # počasen odziv: opozori, če je počasen dvakrat zapored, največ enkrat na uro
    if pocasni and not slabi:
        if st.get("pocasno_prej") and zdaj - st.get("pocasno_opozorilo", 0) >= 3600:
            telegram("🐢 mobitrgovina.com se odziva počasi:\n" + "\n".join(f"• {r['ime']}: {r['cas']} s" for r in pocasni))
            st["pocasno_opozorilo"] = zdaj
        st["pocasno_prej"] = True
    else:
        st["pocasno_prej"] = False

    st["zadnji"] = {"ura": ura, "rez": [{k: r[k] for k in ("ime", "ok", "koda", "cas")} for r in rez]}
    STANJE.parent.mkdir(exist_ok=True)
    STANJE.write_text(json.dumps(st, ensure_ascii=False))
    return 0


def zanka(minut: float, presledek_s: int = 300) -> int:
    """Preverja vsakih `presledek_s` sekund, dokler ne mine `minut` minut.

    GitHub urnike na 5 minut pogosto zamika tudi za 1–2 uri, zato en zagon teče dlje in preverja sam.
    """
    konec = time.monotonic() + minut * 60
    while True:
        zacetek = time.monotonic()
        try:
            main()
        except Exception as e:  # en ponesrečen pregled ne sme ustaviti nadzora
            print(f"Pregled ni uspel: {type(e).__name__}: {e}", flush=True)
        print("-" * 40, flush=True)
        pocakaj = presledek_s - (time.monotonic() - zacetek)
        if time.monotonic() + max(pocakaj, 0) >= konec:
            return 0
        time.sleep(max(pocakaj, 5))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2 and sys.argv[1] == "--zanka":
        raise SystemExit(zanka(float(sys.argv[2])))
    raise SystemExit(main())
