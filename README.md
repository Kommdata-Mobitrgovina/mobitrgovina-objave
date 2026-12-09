# Samodejne objave MobiTrgovina → Facebook + Instagram

Trikrat na dan (8:15, 13:15, 18:15) GitHub Actions:
1. iz trgovine (WooCommerce, ključ samo za branje) izbere en objavljen izdelek na zalogi – najprej akcije, isti izdelek največ na 21 dni,
2. naredi 10-sekundni navpični video (slike, ime, cena, popust),
3. ga objavi kot Reel na Facebook stran in Instagram,
4. si v `state/posted.json` zapomni, kaj je že objavil.

## Skrivnosti (Settings → Secrets and variables → Actions)
`WC_URL`, `WC_KEY`, `WC_SECRET`, `FB_PAGE_ID`, `FB_PAGE_TOKEN`, `IG_USER_ID`

## Ročni zagon / preizkus
Actions → »Objave na FB in IG« → Run workflow. Z označenim »Samo preizkus« naredi le video (prenos pod Artifacts) in nič ne objavi.

## Ustavitev
Actions → »Objave na FB in IG« → ⋯ → Disable workflow.

## Praznična podoba in prave fotografije (od decembra 2026)
- **Prazniki (1. 12. – 6. 1., slovenski čas):** praznične barve (rdeča, zelena, zimska noč z zlato), lučke na vrhu in rahel sneg; v opisih na FB/IG praznična vrstica in oznake `#darilo #prazniki #bozic`, na TikToku »Gift idea for the holidays« in `#christmasgift #giftideas`. Popustov ne obljubljamo. Po 6. 1. se vse samo izklopi (`praznicno.py`).
- **Prave fotografije namesto risb (`zive_slike.py`):** ozadja so prave fotografije z rahlim počasnim približevanjem. V prazničnem času so to lučke, smrečica, sneg in darila, sicer mesto, lučke in telefoni. Viri so brez ključa: Openverse (samo CC0 in javna last, samo fotografije, brez neprimernih vsebin) in Wikimedia Commons (CC0 in javna last). Izdelek je na beli kartici, da ostane jasno viden. Pri zabavnih videih je namesto narisanega rekvizita (star telefon, telefon v roki, polnjenje, sporočila) prava fotografija v okvirju. Uporabljeni viri so zapisani v `.txt` ob videu in v obvestilu na Telegramu. Če prenos ne uspe, gre video v dosedanji podobi.
- **Odkup:** prikazani so samo novejši telefoni (približno zadnjih 5 let, npr. iPhone 13 ali novejši, Galaxy S21 ali novejši, Pixel 6 ali novejši). Pri menjavi piše samo »Ob nakupu aparata pri nas se odkupna cena zviša.«, brez odstotkov. Povezava vodi na kalkulator `https://mobitrgovina.com/odkup-telefona/`.

## Pravi video posnetki v ozadju in izmenjujoči se glasovi (od 9. 12. 2026)
- **Video ozadja (`zivi_posnetki.py`, mapa `ozadja/`):** v prazničnem času ima približno 3 od 4 videov (TikTok, FB in IG) v ozadju prave video posnetke namesto fotografije. Vsak video združi 2–3 različne posnetke, vsak prizor svojega: telefon v roki (božična kapa, selfi z Miklavžem, fotografiranje ob smrečici, videoklic) se izmenjuje z božičnimi prizori (smrečica, lučke, darila, sveče, božični sejem). Posnetki so brezplačni s Pexels (dovoljena uporaba v oglasih, navedba vira ni obvezna), obrezani na 1080x1920 in 10 s; seznam z viri je v `ozadja/posnetki.json`, uporabljeni posnetki so zapisani v `.txt` ob videu. Izven praznikov se uporabijo samo posnetki brez prazničnih motivov (zdaj premalo), zato tam ostanejo fotografije.
- **Nov posnetek:** dodajte navpični `.mp4` v `ozadja/` in vrstico v `posnetki.json` (`tema`: `telefon` ali `bozic`; `praznicno`: true/false).
- **Glasovi (`tts.py`):** moški in ženski glas se izmenjujeta od videa do videa (stanje v `state/glas.json`). Angleški glasovi: ameriški, britanski in avstralski (5 moških, 5 ženskih), slovenska Rok in Petra; hitrost in višina glasu se rahlo spreminjata.
- **Nove praznične barve:** `zlata_noc` in `snezna_modra`; več prazničnih tem fotografij (sveče, venček, piškoti, zasnežen gozd, kamin …).

**Izklop:** Settings → Secrets and variables → Actions → zavihek **Variables** → New repository variable. Ime `PRAZNICNO`, vrednost `0` izklopi praznično podobo. Ime `ZIVE_SLIKE`, vrednost `0` izklopi prave fotografije. Ime `ZIVI_POSNETKI`, vrednost `0` izklopi video posnetke v ozadju. Za preizkus praznične podobe izven decembra nastavite `PRAZNICNO` na `1`. Vse spremenljivke morajo biti v delovnem toku (`objave.yml`) naštete pod `env`.
