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

**Izklop:** Settings → Secrets and variables → Actions → zavihek **Variables** → New repository variable. Ime `PRAZNICNO`, vrednost `0` izklopi praznično podobo. Ime `ZIVE_SLIKE`, vrednost `0` izklopi prave fotografije. Za preizkus praznične podobe izven decembra nastavite `PRAZNICNO` na `1`. Obe spremenljivki morata biti v delovnem toku (`objave.yml`) naštete pod `env`.
