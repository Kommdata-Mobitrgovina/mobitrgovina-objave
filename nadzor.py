"""Nadzor spletne strani mobitrgovina.com (GitHub Actions, preverjanje vsakih 5 minut v zanki).

Preveri naslovnico, trgovino, stran za odkup in podatke trgovine (Store API, mimo predpomnilnika).
Ob izpadu ali zelo počasnem odzivu pošlje Marku obvestilo na Telegram, ob ponovnem delovanju pa sporoči,
koliko časa je trajal izpad. Ob potrjeni napaki trgovina počisti predpomnjene strani (snippet MT Samopopravilo); drugega na strani ne spreminja.
Ob terminih sproži objave (objave.yml), ker GitHub svoje urnike zamika za več ur.
Vsakih 30 minut kot gost na telefonu preveri tudi nakup do blagajne (košarica gosta, brez oddaje naročila).
Vsako uro preveri, ali ima kak objavljen izdelek prazno sliko, in nove javi na Telegram.

Ob napaki stran preveri še z zunanjih točk (check-host.net). Če ta GitHubov stroj ne doseže NOBENE strani
(samo napake povezave), zunanje točke pa stran dosežejo (13. 12. 2026: blokiran IP stroja, stran je ves čas
delala), alarma ni – zanka se konča, naslednji zagon teče na novem stroju. Vse ostale napake (HTTP 5xx, delni
izpad, napaka potrdila, zunanje preverjanje ne uspe) javi kot prej.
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
from zoneinfo import ZoneInfo

STANJE = Path(".nadzor") / "stanje.json"
CHAT = Path("state") / "telegram.json"
UA = "mobitrgovina-nadzor/1.0 (+https://mobitrgovina.com)"
POCASI_S = 8.0            # odziv nad toliko sekund šteje kot počasen
PONOVI_OPOZORILO_MIN = 30  # med izpadom ponovno opozori vsakih 30 minut
NAPAKE = ("There has been a critical error", "kritična napaka", "Error establishing a database connection",
          "Fatal error", "Briefly unavailable for scheduled maintenance", "502 Bad Gateway", "504 Gateway")


ZUNANJI_API = "https://check-host.net"
ZUNANJE_TOCKE = 6          # koliko zunanjih točk vprašamo
ZUNANJE_POTRDI = 2         # vsaj toliko točk mora stran doseči, da štejemo, da dela


def zunanji_pregled(url: str = "https://mobitrgovina.com/") -> dict:
    """Vpraša check-host.net, ali stran odgovarja z več točk. Vrne {'ok': n, 'slabo': n, 'vse': n, 'napaka': str}."""
    rez = {"ok": 0, "slabo": 0, "vse": 0, "napaka": "", "tocke": []}
    try:
        q = urllib.parse.urlencode({"host": url, "max_nodes": ZUNANJE_TOCKE})
        req = urllib.request.Request(f"{ZUNANJI_API}/check-http?{q}", headers={"Accept": "application/json", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            zah = json.loads(r.read().decode())
        rid = zah.get("request_id")
        if not rid:
            rez["napaka"] = "brez request_id"
            return rez
        tocke = zah.get("nodes") or {}
        rez["vse"] = len(tocke)
        for _ in range(8):  # rezultati prihajajo postopoma, največ ~40 s
            time.sleep(5)
            req = urllib.request.Request(f"{ZUNANJI_API}/check-result/{rid}", headers={"Accept": "application/json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                res = json.loads(r.read().decode())
            ok = slabo = 0
            opis = []
            for tocka, vnos in (res or {}).items():
                if not vnos or not isinstance(vnos, list) or not vnos[0]:
                    continue  # še preverja
                v = vnos[0]
                koda = str(v[3]) if len(v) > 3 and v[3] is not None else ""
                dela = v[0] == 1 and koda.startswith(("2", "3"))
                ok += dela
                slabo += not dela
                drzava = (tocke.get(tocka) or ["?"])[0]
                opis.append(f"{drzava}:{koda or 'x'}")
            rez.update(ok=ok, slabo=slabo, tocke=opis)
            if ok + slabo >= rez["vse"] or ok >= ZUNANJE_POTRDI + 1:
                break
    except Exception as e:  # zunanji servis ni dosegljiv – raje javimo izpad kot nič
        rez["napaka"] = type(e).__name__ + ": " + str(e)[:80]
    return rez


def preveri_vse() -> list[dict]:
    ts = int(time.time())
    return [
        preveri("Naslovnica", "https://mobitrgovina.com/", "MobiTrgovina"),
        preveri("Naslovnica brez predpomnilnika", f"https://mobitrgovina.com/?nadzor={ts}", "MobiTrgovina"),
        preveri("Trgovina", "https://mobitrgovina.com/trgovina/", "MobiTrgovina"),
        preveri("Odkup", "https://mobitrgovina.com/odkup-telefona/", "MobiTrgovina"),
        preveri("Podatki trgovine (API)", f"https://mobitrgovina.com/?rest_route=/wc/store/v1/products&per_page=1&nadzor={ts}", '"id"'),
    ]


NAKUP_VSAKIH_S = 30 * 60   # nakupno pot preveri vsakih 30 minut (med napako pa ob vsakem pregledu)
UA_TELEFON = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/18.0 Mobile/15E148 Safari/604.1 mobitrgovina-nadzor/1.0")
API = "https://mobitrgovina.com/?rest_route=/wc/store/v1"


def _klic(url: str, telo: dict | None = None, glave: dict | None = None):
    """En zahtevek kot gost na telefonu. Vrne (koda, glave, besedilo)."""
    req = urllib.request.Request(url, data=json.dumps(telo).encode() if telo is not None else None,
                                 headers={"User-Agent": UA_TELEFON, "Accept": "application/json,text/html",
                                          **({"Content-Type": "application/json"} if telo is not None else {}),
                                          **(glave or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.headers, r.read(3_000_000).decode("utf-8", "replace")


def preveri_nakup() -> list[dict]:
    """Pot kupca do blagajne: izdelek, košarica, dodaj v košarico, plačilni načini, blagajna. Naročila NE odda."""
    rez: list[dict] = []
    ts = int(time.time())

    def korak(ime: str, url: str, delo):
        """Izvede korak in ga zapiše; vrne rezultat ali None ob napaki."""
        t0, koda, napaka, izid = time.monotonic(), 0, "", None
        try:
            koda, izid = delo()
        except urllib.error.HTTPError as e:
            koda, napaka = e.code, f"HTTP {e.code}"
        except ValueError as e:  # nepravilen JSON ali manjkajoča vsebina
            koda, napaka = 200, str(e)[:120] or "nepričakovan odgovor"
        except Exception as e:
            napaka = type(e).__name__ + ": " + str(e)[:120]
        rez.append({"ime": ime, "url": url.split("?")[0], "ok": not napaka, "koda": koda,
                    "cas": round(time.monotonic() - t0, 2), "napaka": napaka})
        return None if napaka else izid

    def stran(url: str, oznaka: str):
        koda, _, t = _klic(url)
        najdena = next((n for n in NAPAKE if n in t), "")
        if najdena or oznaka not in t:
            raise ValueError(f"na strani: »{najdena}«" if najdena else "manjka pričakovana vsebina")
        return koda, True

    def seznam():
        koda, _, t = _klic(f"{API}/products&stock_status=instock&type=simple&per_page=10&nadzor={ts}")
        izd = [p for p in json.loads(t) if p.get("is_purchasable") and p.get("is_in_stock")]
        if not izd:
            raise ValueError("noben izdelek ni na voljo za nakup")
        return koda, izd

    izdelki = korak("Nakup: izdelki na zalogi", API, seznam)
    if izdelki is None:
        return rez
    korak("Nakup: stran izdelka (telefon)", izdelki[0]["permalink"],
          lambda: stran(izdelki[0]["permalink"], "single_add_to_cart_button"))
    korak("Nakup: stran košarice (telefon)", "https://mobitrgovina.com/kosarica/",
          lambda: stran(f"https://mobitrgovina.com/kosarica/?nadzor={ts}", "woocommerce-cart"))

    def kosarica():
        koda, g, _ = _klic(f"{API}/cart&nadzor={ts}")
        if not g.get("Cart-Token") or not g.get("Nonce"):
            raise ValueError("košarica ne vrne ključa gosta")
        return koda, {"Cart-Token": g["Cart-Token"], "Nonce": g["Nonce"]}

    glave = korak("Nakup: košarica gosta", API, kosarica)
    if glave is None:
        return rez

    def dodaj():
        zadnja: Exception | None = None
        for p in izdelki[:3]:  # en izdelek je lahko pravkar razprodan; napaka šele, če ne gre noben od treh
            try:
                koda, _, t = _klic(f"{API}/cart/add-item", {"id": p["id"], "quantity": 1}, glave)
                k = json.loads(t)
                if k.get("items_count", 0) < 1:
                    raise ValueError("košarica je po dodajanju prazna")
                return koda, k
            except (urllib.error.HTTPError, ValueError) as e:
                zadnja = e
        raise zadnja

    kos = korak("Nakup: dodaj v košarico", API, dodaj)
    if kos is None:
        return rez

    def placila():
        if not kos.get("payment_methods"):
            raise ValueError("na blagajni ni nobenega plačilnega načina")
        if int((kos.get("totals") or {}).get("total_price") or 0) <= 0:
            raise ValueError("znesek košarice je 0")
        return 200, True

    korak("Nakup: plačilni načini", API, placila)

    def blagajna():  # samo branje blagajne, brez oddaje
        koda, _, t = _klic(f"{API}/checkout&nadzor={ts}", None, glave)
        if "order_id" not in json.loads(t):
            raise ValueError("blagajna ne vrne naročila")
        return koda, True

    korak("Nakup: blagajna", API, blagajna)
    return rez


SLIKE_VSAKIH_S = 60 * 60   # vsako uro preveri, ali ima kak objavljen izdelek prazno sliko


def brez_slik() -> list[dict] | None:
    """Objavljeni, kupcem vidni izdelki brez slike (Store API, kot gost). None, če pregled ni uspel.

    29. 12. 2026: Apple Watch Ultra 3 Trail Loop S/M in M/L (220844, 220845) sta bila od 23. 12. v trgovini brez slike.
    """
    ts, najdeni = int(time.time()), []
    for stran in range(1, 101):
        try:
            _, _, t = _klic(f"{API}/products&per_page=100&page={stran}&_fields=id,name,permalink,images&nadzor={ts}")
            izd = json.loads(t)
        except Exception as e:
            print(f"Pregled slik ni uspel: {type(e).__name__}: {str(e)[:120]}", flush=True)
            return None
        if not isinstance(izd, list):
            return None
        najdeni += [{"id": p["id"], "ime": p.get("name", ""), "url": p.get("permalink", "")}
                    for p in izd if not p.get("images")]
        if len(izd) < 100:
            return najdeni
    return najdeni


def caka_sliko() -> list[dict]:
    """Izdelki iz uvoza Yukatel, ki jih snippet #143 brez slike ni pustil v trgovino (ključ samo za branje)."""
    k, s = os.environ.get("WC_KEY"), os.environ.get("WC_SECRET")
    if not k or not s:
        return []
    try:
        q = urllib.parse.urlencode({"consumer_key": k, "consumer_secret": s, "t": int(time.time())})
        req = urllib.request.Request(f"https://mobitrgovina.com/wp-json/wc-mt/v1/brez-slik?{q}",
                                     headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return [{"id": p["id"], "ime": p["ime"] + " (ni v trgovini, čaka sliko)", "url": p["url"]}
                    for p in json.loads(r.read().decode())]
    except Exception as e:  # brez podrobnosti: naslov vsebuje ključ
        print(f"Seznam čakajočih na sliko ni uspel: {type(e).__name__}", flush=True)
        return []


def preveri_slike(st: dict, zdaj: float) -> None:
    """Javi na Telegram nove izdelke brez slike (vsak izdelek enkrat) in ko so vsi spet s sliko."""
    if zdaj - st.get("slike_cas", 0) < SLIKE_VSAKIH_S:
        return
    najdeni = brez_slik()
    if najdeni is None:  # pregled ni uspel: poskusi ob naslednjem pregledu, brez alarma
        return
    st["slike_cas"] = zdaj
    najdeni += caka_sliko()
    prej = set(st.get("brez_slik", []))
    novi = [p for p in najdeni if p["id"] not in prej]
    print(f"Izdelki brez slike: {len(najdeni)}", flush=True)
    if novi:
        vrstice = "\n".join(f"• {p['id']} {p['ime']}\n  {p['url']}" for p in novi[:15])
        vec = f"\n… in še {len(novi) - 15}" if len(novi) > 15 else ""
        telegram(f"🖼️ mobitrgovina.com: {len(novi)} izdelek(ov) nima slike:\n{vrstice}{vec}")
    elif prej and not najdeni:
        telegram("✅ mobitrgovina.com: vsi objavljeni izdelki imajo spet sliko.")
    st["brez_slik"] = [p["id"] for p in najdeni]


POPRAVILO_VSAKIH_S = 30 * 60


def popravilo() -> dict | None:
    """Trgovina počisti predpomnjene strani in vrne zadnje spremenjene snippete. None, če klic ne uspe."""
    k, s = os.environ.get("WC_KEY"), os.environ.get("WC_SECRET")
    if not k or not s:
        return None
    try:
        q = urllib.parse.urlencode({"consumer_key": k, "consumer_secret": s, "t": int(time.time())})
        req = urllib.request.Request(f"https://mobitrgovina.com/wp-json/wc-mt/v1/popravilo?{q}",
                                     headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except Exception as e:  # brez podrobnosti: naslov vsebuje ključ
        print(f"Samopopravilo ni uspelo: {type(e).__name__}", flush=True)
        return None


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
    nakup = zdaj - st.get("nakup_cas", 0) >= NAKUP_VSAKIH_S or bool(st.get("nakup_napaka"))
    pregled = (lambda: preveri_vse() + preveri_nakup()) if nakup else preveri_vse
    rez = pregled()
    if not all(r["ok"] for r in rez):          # napaka? počakaj in preveri še enkrat, da ni bil samo trenutni zastoj
        time.sleep(20)
        rez = pregled()
    popr = None
    # Potrjena napaka in stran odgovarja (ni le nedosegljiv stroj): počisti predpomnilnik in preveri še enkrat.
    if any(not r["ok"] and r["koda"] for r in rez) and zdaj - st.get("popravilo_cas", 0) >= POPRAVILO_VSAKIH_S:
        st["popravilo_cas"] = zdaj
        prej = [r["ime"] for r in rez if not r["ok"]]
        popr = popravilo()
        if popr and popr.get("pocisceno"):
            time.sleep(15)
            rez = pregled()
            if all(r["ok"] for r in rez) and not st.get("izpad_od"):
                telegram("🔧 mobitrgovina.com: napaka odpravljena samodejno (počiščen predpomnilnik).\nPrej ni delovalo: "
                         + ", ".join(prej))
    if nakup:
        st["nakup_cas"] = zdaj
        st["nakup_napaka"] = any(not r["ok"] and r["ime"].startswith("Nakup") for r in rez)
    slabi = [r for r in rez if not r["ok"]]
    pocasni = [r for r in rez if r["ok"] and r["cas"] > POCASI_S]
    ura = datetime.now(timezone.utc).astimezone().strftime("%H:%M")
    for r in rez:
        print(f"{ura} {'OK ' if r['ok'] else 'NAPAKA'} {r['cas']:>6.2f} s  {r['ime']}  {r['napaka']}", flush=True)

    zunaj = None
    if slabi:  # preden javimo izpad: ali stran dosežejo tudi drugi?
        zunaj = zunanji_pregled()
        print(f"{ura} Zunanje točke: dela {zunaj['ok']}/{zunaj['vse']} {' '.join(zunaj['tocke'])} {zunaj['napaka']}", flush=True)
        samo_mi = len(slabi) == len(rez) and all(  # blokiran stroj ne doseže NOBENE strani
            r["napaka"].startswith(("URLError", "TimeoutError", "ConnectionRefused", "ConnectionReset",
                                    "RemoteDisconnected", "OSError")) and "[SSL" not in r["napaka"] for r in slabi)
        if not zunaj["napaka"] and zunaj["ok"] >= ZUNANJE_POTRDI + 1 and zunaj["slabo"] <= 1 and samo_mi:
            print(f"{ura} Stran dela, tega GitHubovega stroja pa ne spusti do nje (blokiran IP ali omrežje). "
                  "Brez alarma – zagon se konča, naslednji teče na novem stroju.", flush=True)
            st["zadnji"] = {"ura": ura, "blokiran_stroj": True}
            st["blokirani_zapored"] = st.get("blokirani_zapored", 0) + 1
            if st["blokirani_zapored"] == 3:  # enkratno obvestilo: več strojev zapored ne doseže strani
                telegram("ℹ️ Nadzor: mobitrgovina.com zunanjim točkam dela, a že 3 GitHubovi stroji zapored strani ne "
                         "dosežejo (verjetno požarni zid gostitelja blokira njihove IP). Stran je dosegljiva; "
                         "nadzor jo ta čas preverja le prek zunanjih točk.")
            STANJE.parent.mkdir(exist_ok=True)
            STANJE.write_text(json.dumps(st, ensure_ascii=False))
            return 3

    if not slabi:
        st.pop("blokirani_zapored", None)
    # 19. 12. 2026: ta stroj ne doseže NOBENE strani, zunanje preverjanje pa ne odgovori (check-host napaka ali 0 odgovorov).
    # Prvič brez alarma zamenjaj stroj (nov zagon = nov IP); alarm šele, če tudi naslednji stroj ne doseže strani.
    if slabi and zunaj is not None and samo_mi and (zunaj["napaka"] or zunaj["ok"] + zunaj["slabo"] == 0):
        st["nepotrjeni_zapored"] = st.get("nepotrjeni_zapored", 0) + 1
        if st["nepotrjeni_zapored"] < 2:
            print(f"{ura} Ta stroj ne doseže strani, zunanje preverjanje ni odgovorilo. Brez alarma – menjam stroj.", flush=True)
            st["zadnji"] = {"ura": ura, "nepotrjen_stroj": True}
            STANJE.parent.mkdir(exist_ok=True)
            STANJE.write_text(json.dumps(st, ensure_ascii=False))
            return 3
    elif not slabi:
        st.pop("nepotrjeni_zapored", None)
    if slabi:
        zacetek = st.get("izpad_od") or zdaj
        zadnje = st.get("zadnje_opozorilo", 0)
        if not st.get("izpad_od") or zdaj - zadnje >= PONOVI_OPOZORILO_MIN * 60:
            vrstice = "\n".join(f"• {r['ime']}: {r['napaka']} ({r['cas']} s)" for r in slabi)
            traja = int((zdaj - zacetek) / 60)
            dodatek = ""
            if popr:
                dodatek = ("\nPočistil sem predpomnilnik, ni pomagalo." if popr.get("pocisceno") else "") \
                    + "\nZadnje spremembe kode: " + "; ".join(popr.get("snippeti") or ["ni podatka"])
            samo_nakup = all(r["ime"].startswith("Nakup") for r in slabi)
            glava = "🛒 mobitrgovina.com: NAKUP NE DELUJE, stran sicer dela" if samo_nakup else \
                "🚨 mobitrgovina.com NE DELUJE" if len(slabi) >= 3 else "⚠️ Del strani mobitrgovina.com ne deluje"
            odg = (zunaj["ok"] + zunaj["slabo"]) if zunaj else 0
            if not zunaj or zunaj["napaka"] or odg == 0:
                potrditev = "Zunanje preverjanje ni uspelo, zato javljam po lastnem preverjanju."
            elif zunaj["ok"] == 0:
                potrditev = f"Potrjeno z zunanjih točk: naslovnica ne odgovarja nobeni od {odg}."
            elif zunaj["ok"] < odg:
                potrditev = f"Zunanje točke: naslovnica dela le na {zunaj['ok']} od {odg}."
            else:
                potrditev = f"Zunanje točke naslovnico dosežejo ({zunaj['ok']}/{odg})."
            telegram(f"{glava}{f' (že {traja} min)' if traja else ''}\n{vrstice}\nPreverjeno dvakrat v 20 s. {potrditev}{dodatek}")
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

    try:
        preveri_slike(st, zdaj)
    except Exception as e:  # pregled slik ne sme ustaviti nadzora
        print(f"Pregled slik: {type(e).__name__}: {e}", flush=True)
    st["zadnji"] = {"ura": ura, "rez": [{k: r[k] for k in ("ime", "ok", "koda", "cas")} for r in rez]}
    STANJE.parent.mkdir(exist_ok=True)
    STANJE.write_text(json.dumps(st, ensure_ascii=False))
    return 0


GH_API = "https://api.github.com/repos/{repo}/actions"
# (ura po slovenskem času, dnevi 0=pon, vsebina, oblika); prej urnik v objave.yml, ki ga je GitHub zamikal za 3-6 ur
TERMINI = [
    ("10:15", range(7), "izdelek", "story"),
    ("12:05", range(7), "izdelek", "tiktok"),
    ("18:05", range(7), "izdelek", "tiktok"),
    ("18:15", (0, 2, 4), "izdelek", "reel"),
    ("18:15", (1, 3, 5, 6), "odkup", "story"),
]
OBJAVA_OKNO_MIN = 240   # zamujen termin nadoknadi največ 4 ure pozneje
OBJAVA_POSKUSOV = 3     # ponovi le, če stroj ni dosegel trgovine (takrat še ni bilo nič objavljeno)
KORAK_DOSEG = "Doseg trgovine"


def _github(pot: str, telo: dict | None = None):
    req = urllib.request.Request(
        GH_API.format(repo=os.environ["GITHUB_REPOSITORY"]) + pot,
        data=json.dumps(telo).encode() if telo is not None else None,
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json",
                 "User-Agent": UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = r.read().decode()
    return json.loads(t) if t else {}


def _varno_ponoviti(zagon: dict) -> bool:
    """Res samo, če se je zagon ustavil pri preverbi dosega, torej pred objavljanjem."""
    if zagon.get("status") != "completed" or zagon.get("conclusion") != "failure":
        return False
    posli = _github(f"/runs/{zagon['id']}/jobs")["jobs"]
    return any(k["name"] == KORAK_DOSEG and k["conclusion"] == "failure" for p in posli for k in p.get("steps") or [])


def objave(zdaj: datetime | None = None) -> str:
    """Ob terminu sproži objavo. Že sproženi termini se vidijo po imenu zagona, zato dvojne objave ni."""
    if not os.environ.get("GH_TOKEN") or not os.environ.get("GITHUB_REPOSITORY"):
        return ""
    zdaj = zdaj or datetime.now(ZoneInfo("Europe/Ljubljana"))
    zapadli = []
    for ura, dnevi, slot, oblika in TERMINI:
        h, m = map(int, ura.split(":"))
        minut = (zdaj - zdaj.replace(hour=h, minute=m, second=0, microsecond=0)).total_seconds() / 60
        if zdaj.weekday() in dnevi and 0 <= minut < OBJAVA_OKNO_MIN:
            zapadli.append((f"Objava {zdaj:%Y-%m-%d} {ura} {slot}/{oblika}", slot, oblika))
    if not zapadli:
        return ""
    zagoni = _github("/workflows/objave.yml/runs?per_page=50")["workflow_runs"]
    for ime, slot, oblika in zapadli:
        prej = [z for z in zagoni if z.get("display_title") == ime]
        if len(prej) >= OBJAVA_POSKUSOV or not all(_varno_ponoviti(z) for z in prej):
            continue
        _github("/workflows/objave.yml/dispatches", {"ref": "main", "inputs": {
            "dry_run": "false", "slot": slot, "format": oblika, "termin": ime}})
        print(f"Sprožena: {ime} (poskus {len(prej) + 1})", flush=True)
        return ime  # največ ena na pregled: v vrsti GitHub obdrži le en čakajoči zagon
    return ""


def zanka(minut: float, presledek_s: int = 300) -> int:
    """Preverja vsakih `presledek_s` sekund, dokler ne mine `minut` minut.

    GitHub urnike na 5 minut pogosto zamika tudi za 1–2 uri, zato en zagon teče dlje in preverja sam.
    """
    konec = time.monotonic() + minut * 60
    while True:
        zacetek = time.monotonic()
        try:
            if main() == 3:  # ta stroj ne doseže strani, drugi jo: zamenjaj stroj (nov zagon = nov IP)
                return 0
        except Exception as e:  # en ponesrečen pregled ne sme ustaviti nadzora
            print(f"Pregled ni uspel: {type(e).__name__}: {e}", flush=True)
        try:
            objave()
        except Exception as e:  # GitHub API ne odgovori: poskusi ob naslednjem pregledu
            print(f"Objave: {type(e).__name__}: {e}", flush=True)
        print("-" * 40, flush=True)
        pocakaj = presledek_s - (time.monotonic() - zacetek)
        if time.monotonic() + max(pocakaj, 0) >= konec:
            return 0
        time.sleep(max(pocakaj, 5))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--preizkus":  # samo preizkus zunanjega preverjanja, brez alarmov
        print("Samopopravilo:", json.dumps(popravilo(), ensure_ascii=False), flush=True)
        print(json.dumps(zunanji_pregled(), ensure_ascii=False))
        time.sleep(90)  # check-host omejuje zaporedne zahtevke z istega IP (429)
        print(json.dumps(zunanji_pregled("https://httpstat.us/503"), ensure_ascii=False))
        raise SystemExit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--zanka":
        raise SystemExit(zanka(float(sys.argv[2])))
    raise SystemExit(main())
