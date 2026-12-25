![CI](https://github.com/Wanrun96/muses-vzfu/actions/workflows/ci.yml/badge.svg)
# Automatizované spracovanie MÚSES a VZFU v QGIS – ukážka pre k. ú. Modra

## Doplnok pre QGIS

**[Stiahnuť doplnok MÚSES a VZFU 0.3.0 pre QGIS (ZIP)](https://github.com/Wanrun96/muses-vzfu/raw/refs/heads/main/downloads/muses_vzfu.zip)** · [Návod](downloads/navod.txt)

1. V QGIS otvorte **Doplnky → Spravovať a inštalovať doplnky → Inštalovať zo ZIP** a vyberte stiahnutý súbor bez rozbalenia.
2. V menu **Doplnky → MÚSES a VZFU** vyberte **Nové územie…**, zadajte údaje a zvoľte priečinok výsledkov. Súbor YAML vytvorí doplnok.
3. Vyberte **Celý výpočet** a kliknite na **Spustiť výpočet**. Na celý výpočet potrebujete QGIS s GRASS GIS a internetové pripojenie.

Pri výpadku VÚPOP môže doplnok pripraviť 29 z 39 máp. Po obnovení služby automaticky doplní zvyšných 10. Dostupnosť služieb kontroluje každých 10 minút, kým je QGIS spustený.

## O projekte

English summary. Automated processing of MÚSES (local territorial system of ecological stability) and VZFU (general principles of functional land arrangement) for land consolidation projects in Slovakia. Python scripts for QGIS download public data (ÚGKK, VÚPOP, ŠGÚDŠ, LPIS, OpenStreetMap) and produce 39 A3 map sheets, spatial layers and balance tables for any cadastral area in about an hour. The example covers the cadastral area of Modra. Outputs are a working draft that requires field survey and expert review.

Slovenčina | [English](README.en.md)

[![Spustiť výpočet máp](https://img.shields.io/badge/Spusti%C5%A5%20v%C3%BDpo%C4%8Det%20m%C3%A1p-pre%20va%C5%A1e%20k.%20%C3%BA.-2ea44f?style=for-the-badge)](https://github.com/Wanrun96/muses-vzfu/issues/new?template=vypocet-map.yml)

Repozitár `muses-vzfu` obsahuje skripty v prostredí QGIS na prípravu podkladov k zadaniu z krajinného plánovania. Ukážkové spracovanie sa vzťahuje na katastrálne územie Modra v okrese Pezinok. Nastavenia v súboroch YAML umožňujú použiť postup aj pre ďalšie katastrálne územia na Slovensku. Mapy pre ľubovoľné katastrálne územie možno vypočítať aj priamo na serveroch GitHub bez inštalácie QGIS (pozri časť [Spustenie na GitHub](#spustenie-na-github-bez-inštalácie)).

Spracovanie zahŕňa miestny územný systém ekologickej stability (MÚSES) a všeobecné zásady funkčného usporiadania územia (VZFU) v obvode projektu pozemkových úprav. Pre MÚSES sa zostavujú účelové mapy B_UM-1 až B_UM-7, výsledné mapy VM 1 až VM 3, výpočet koeficientu ekologickej stability (KES) a evidenčné listy prvkov. Časť VZFU zahŕňa prieskumy a rozbory, návrh poľných ciest, vymedzenie honov a ich funkčného využitia, spoločné a verejné zariadenia a bilančné tabuľky.

Postup vychádza z verejne dostupných údajov ÚGKK SR, NPPC–VÚPOP, ŠGÚDŠ, LPIS a OpenStreetMap. Základnými vstupmi sú kód katastrálneho územia a hranica obvodu. Výstup tvorí 39 mapových listov vo formáte A3 v súboroch PDF s náhľadmi PNG, priestorové vrstvy a tabuľky CSV.

Výpočty poskytujú podklady a pracovný návrh na ďalšie odborné spracovanie. Zahŕňajú výmery, priestorové prekrytia, charakteristiky reliéfu, hodnotenie erózneho ohrozenia, bilancie a predbežný návrh prvkov MÚSES a cestnej siete. Interpretácia výsledkov vyžaduje terénny prieskum a porovnanie s RÚSES, územným plánom a údajmi ŠOP SR. Rozsah týchto overení je uvedený v časti [Obmedzenia a odborné overenie](#obmedzenia-a-odborné-overenie).

## Spracované územie

Ukážka pre k. ú. Modra slúži na dokumentáciu výpočtového postupu. Obvod bol odvodený z hranice katastrálneho územia odpočítaním zastavaných plôch; nepochádza zo zadania projektu pozemkových úprav. Výstupy preto nemajú charakter odovzdaného projektu ani oficiálne vymedzeného obvodu PPÚ.

| Ukazovateľ pre k. ú. Modra | Hodnota |
|---|---|
| Výmera obvodu netto po odpočítaní 6 zastavaných plôch z k. ú. s výmerou 4 963,5 ha | 4 534,9 ha |
| Podiel lesov / ornej pôdy / sadov a viníc (VM 1) | 52,5 % / 15,0 % / 11,0 % |
| KES súčasného stavu / po realizácii návrhu MÚSES | 2,89 / 2,92; stredná ekologická stabilita |
| Prvky MÚSES a opatrenia | Lesný komplex Malých Karpát, 4 MBc, 8 MBk, 23 alejí, OP 1, 2, 5, 6 |
| Dĺžka hlavných / vedľajších / prístupových poľných ciest | 1,5 / 9,8 / 15,7 km; z vedľajších ciest je 5,6 km nových |
| Navrhované hony | 58 honov, najväčší 58,8 ha; 12 zvyškových plôch na zatrávnenie |
| Spoločné a verejné zariadenia bez viacnásobného započítania prekryvov | 636,2 ha; 14,0 % obvodu |
| Čas spracovania na notebooku vrátane sťahovania údajov | Približne 45 min |
| Čas spracovania na serveroch GitHub vrátane sťahovania údajov | Približne 45 min |

| | |
|---|---|
| ![VM 1](docs/img/VM_1_sucasne_vyuzitie_SKS.png) | ![VM 3](docs/img/VM_3_navrh_MUSES.png) |
| VM 1 – súčasná krajinná štruktúra | VM 3 – návrh MÚSES |
| ![B_UM-3a](docs/img/B_UM_3a_sklon_reliefu.png) | ![B_UM-4b](docs/img/B_UM_4b_vodna_erozia.png) |
| B_UM-3a – sklon reliéfu | B_UM-4b – vodná erózia podľa BPEJ |
| ![C_UM-1](docs/img/C_UM_1_navrh_komunikacnych_zariadeni.png) | ![VZFU](docs/img/VZFU_vysledna_mapa_1_funkcne_usporiadanie.png) |
| C_UM-1 – návrh poľných ciest | VZFU – výsledná mapa funkčného usporiadania územia |

## Mapové výstupy

Kompletný súbor máp pre k. ú. Modra je uložený v [mapy/modra/](mapy/modra/). Obsahuje 13 listov MÚSES a 26 listov VZFU, spolu 39 súborov PDF a 39 náhľadov PNG. Obrázky uvedené vyššie zobrazujú výber z tohto súboru.

| Časť spracovania | Mapové listy PDF | Náhľady PNG |
|---|---|---|
| MÚSES, 13 listov | [PDF](mapy/modra/) | [PNG](mapy/modra/nahlad/) |
| VZFU, 26 listov | [PDF](mapy/modra/VZFU/) | [PNG](mapy/modra/nahlad/VZFU/) |

## Technické požiadavky

- Na spracovanie na vlastnom počítači: QGIS 4.x s GRASS. Postup bol testovaný vo verzii 4.2.3 v systéme Windows a v Linuxe (Docker obraz `qgis/qgis:4.2.3`). Vo Windows skripty používajú Python dodávaný s QGIS prostredníctvom `python-qgis.bat`; ďalšia inštalácia knižníc sa nevyžaduje. V Linuxe sa GRASS spúšťa príkazom `grass` a treba doinštalovať balíky `python3-yaml`, `python3-numpy`, `python3-scipy` a `python3-pil`.
- Na spracovanie na serveroch GitHub nie je potrebná žiadna inštalácia (pozri časť [Spustenie na GitHub](#spustenie-na-github-bez-inštalácie)).
- Pri spracovaní na vlastnom počítači: pripojenie na internet na sťahovanie údajov z verejných služieb (objem vstupov dosahuje niekoľko stoviek MB na jedno katastrálne územie) a približne 1 GB voľného miesta na jedno spracované územie.

## Spustenie

Ukážkové spracovanie Modry sa spúšťa z priečinka repozitára príkazom:

```
run.bat --site modra
```

Anglické rozhranie sa spúšťa príkazom `run_en.bat --site modra` alebo voľbou `run.bat --lang en --site modra`. Zahŕňa anglickú pomoc, opisy krokov, stavové hlásenia a základné chyby konfigurácie. Oba spôsoby používajú spoločné výpočtové skripty. Názvy vrstiev, hlavičky tabuliek a texty mapových listov zostávajú v slovenčine. Anglický návod a šablóna nastavení sú v [README.en.md](README.en.md) a [sites/sablona.en.yaml](sites/sablona.en.yaml).

Pre ďalšie územie sa vytvorí samostatný konfiguračný súbor:

1. Súbor `sites/sablona.yaml` sa skopíruje ako `sites/moje_ku.yaml`. Vyplnia sa identifikačné údaje územia a cesta k hranici obvodu:

   ```yaml
   ku:
     nazov: Moje k. ú.        # presne ako v katastri
     kod: "123456"            # kód k. ú.
     obec: Moja obec
     okres: Okres
     kraj: Kraj
   obvod_shp: ../../zadanie/obvod.shp   # hranica obvodu zo zadania (polygóny alebo línie)
   autor: Meno Priezvisko
   ```

   Ak hranica obvodu nie je k dispozícii, položka `obvod_shp` sa vynechá. Skript potom odvodí približný obvod z hranice katastrálneho územia po odpočítaní zastavaných plôch.

2. Spracovanie sa spustí príkazom:

   ```
   run.bat --site moje_ku
   ```

   Priame spustenie je možné aj cez `"C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" run.py --site moje_ku`. Pri odlišnej inštalačnej ceste sa pred spustením nastaví `set QGIS_ROOT=C:\cesta\k\QGIS`.

3. Výstupy sa ukladajú do `work/moje_ku/`:

   | Priečinok alebo súbor | Obsah |
   |---|---|
   | `mapy/` | Mapové listy MÚSES v PDF |
   | `mapy/VZFU/` | Mapové listy VZFU v PDF |
   | `mapy/nahlad/` | Náhľady PNG |
   | `tabulky/` | Bilancie a výmery v CSV s oddeľovačom `;`, vhodné na otvorenie v Exceli |
   | `data/<k_u>.gpkg` | Priestorové vrstvy na ďalšie spracovanie v QGIS |
   | `log/` | Záznam priebehu spracovania a chybové hlásenia |

Celý výpočet trvá približne 15 až 60 minút podľa rozsahu územia a odozvy dátových služieb. Jednotlivé kroky možno spúšťať samostatne:

```
run.bat --list                          # zoznam krokov
run.bat --site moje_ku --steps mapy     # len prekreslí mapy (napr. po úprave textov v sites/*.yaml)
run.bat --site moje_ku --from muses     # od návrhu MÚSES ďalej (po ručnej úprave vrstiev v gpkg)
```

Stiahnuté vstupy sa pri opakovanom spustení používajú z lokálneho priečinka `work/<k_u>/data/raw/`. Opätovné stiahnutie konkrétneho súboru sa vyvolá jeho odstránením z tohto priečinka.

Údaje OpenStreetMap sa sťahujú cez Overpass API. Ak hlavný server neodpovedá, skripty automaticky skúsia záložné zrkadlá. Vlastný server Overpass sa nastaví premennou prostredia `OVERPASS_URL`.

### Spustenie na GitHub (bez inštalácie)

Mapy možno vypočítať aj na serveroch GitHub. Výpočet prebieha v Docker kontajneri `qgis/qgis:4.2.3` s GRASS a nevyžaduje inštaláciu QGIS.

**Pre každého (stačí účet GitHub):** tlačidlo **Spustiť výpočet máp** na začiatku tohto návodu otvorí formulár žiadosti (Issues → New issue → Výpočet máp MÚSES a VZFU). Vyplní sa kód a názov k. ú., okres a kraj a žiadosť sa odošle. Výpočet sa spustí automaticky a o približne 45 minút pribudne do žiadosti komentár s odkazom na súbor ZIP. Ak výpočet zlyhá alebo je zrušený, žiadosť sa zatvorí a znova otvorí (Close → Reopen) a výpočet sa spustí znova.

**Pre správcov repozitára** je k dispozícii aj priame spustenie:

1. V repozitári sa otvorí **Actions → Mapy MÚSES a VZFU → Run workflow**.
2. Vyplní sa kód katastrálneho územia (6 číslic), názov k. ú. presne podľa katastra, okres a kraj. Obec a autor na mapách sú nepovinné. Namiesto týchto polí možno zadať existujúcu konfiguráciu zo `sites/`, napríklad `modra`.
3. Po spustení výpočet trvá približne 45 minút. Pri opakovanom spustení pre to isté územie sa stiahnuté údaje použijú z cache a výpočet je rýchlejší.
4. Výsledok je na stránke behu v časti **Artifacts** ako súbor ZIP s mapovými listami PDF, náhľadmi PNG, tabuľkami CSV, vrstvami GeoPackage a logom. Súbor je dostupný 30 dní.

Obvod sa pri spustení na GitHub vždy odvodí z hranice katastrálneho územia po odpočítaní zastavaných plôch; vlastnú hranicu obvodu (`obvod_shp`) formulár neumožňuje nahrať. Ak niektorý krok zlyhá, chybové hlásenia sú vo výpise behu a v logu v súbore ZIP.

Služby ÚGKK neprijímajú spojenia zo serverov GitHub, ktoré sa nachádzajú v USA. Požiadavky na ÚGKK a na hlavný server Overpass preto idú cez WireGuard VPN s výstupom v Európe; ostatná komunikácia ide priamo. Bezplatná VPN Proton dovoľuje len jedno pripojenie naraz, preto beží vždy iba jeden výpočet a ďalšie čakajú v poradí.

Pri vlastnej kópii repozitára (fork) treba VPN nastaviť jednorazovo:

1. Vytvorí sa bezplatný účet Proton VPN a v časti **Downloads → WireGuard configuration** sa stiahne konfigurácia pre Linux s bezplatným serverom v Európe (napríklad v Poľsku).
2. Obsah súboru `.conf` sa vloží v repozitári do **Settings → Secrets and variables → Actions** ako tajomstvo `WG_CONFIG`.

Súbor `.conf` obsahuje súkromný kľúč VPN. Ukladá sa iba do tajomstva repozitára a nezverejňuje sa.

Pri každej zmene kódu sa automaticky spúšťajú kontroly (workflow `CI`): syntax skriptov, konfigurácie `sites/*.yaml` a testy spúšťača v systémoch Windows a Linux.

## Výpočtový postup

| Krok | Obsah spracovania | Hlavný výstup |
|---|---|---|
| `obvod_ku` | Pri chýbajúcej vstupnej hranici: vymedzenie k. ú. z WFS ÚGKK po odpočítaní zastavaných plôch OSM | `data/obvod_z_ku.gpkg` |
| `obvod` | Obvod PPÚ, vylúčené plochy, samostatné časti a výmery do tabuľky č. 1 | `obvod_vymery.csv` |
| `stiahnut` | BPEJ, veterná erózia a LPIS (VÚPOP); geológia, IG a HG rajóny (ŠGÚDŠ); DMR 5.0 a katastre (ÚGKK); vrstvy ZBGIS z WMS; III. vojenské mapovanie, ZM SR a ortofoto; cesty, toky, využitie krajiny, chránené územia a výškové kóty z OSM | `data/raw/` |
| `priprava` | Import vrstiev do GeoPackage; DMR s rozlíšením 2 m a 10 m, tieňovaný reliéf, sklon a expozícia | `data/raster/` |
| `bpv` | Posun výšok DMR do Bpv podľa modelu DVRM05 (GKÚ). Pri nedostupnosti modelu sa použije odhad z najmenej troch kót OSM a DMR. | `data/bpv_offset.txt` |
| `ls` | Faktor dĺžky a sklonu svahu LS prostredníctvom GRASS `r.watershed` | `dlzka_svahu.tif` |
| `vm1` | Súčasná krajinná štruktúra v 18 kategóriách z masiek ZBGIS, LPIS a OSM; vrstva chránených území | `VM1_bilancia_sucasne_vyuzitie.csv` |
| `historia` | Odvodenie historického využitia krajiny v období 1876 až 1884 podľa značiek III. vojenského mapovania | `B_UM7_historicke_vs_sucasne.csv` |
| `muses` | Potenciálna prirodzená vegetácia (PPV), biocentrá, biokoridory pozdĺž tokov, interakčné prvky vrátane NDV, protieróznych pásov a alejí; opatrenia OP 1 až OP 6; KES súčasného a navrhovaného stavu; evidenčné listy | `bilancia_prvkov_MUSES.csv`, `KES.csv`, `el.txt` |
| `vzfu` | Typologicko-produkčné kategórie (TPK), chránená pôda, toky, pobrežné pozemky a ochranné pásma; sieť hlavných, vedľajších a prístupových poľných ciest; hony do 60 ha s určením funkcie; spoločné a verejné zariadenia bez viacnásobného započítania plôch; bilancia 6.1 | `C_UM1_cesty_navrh.csv`, `VZFU_hony.csv`, `VZFU_bilancia_SZO.csv`, `VZFU_bilancia_druhov.csv` |
| `mapy` | 13 listov MÚSES a 26 listov VZFU vo formáte A3 v S-JTSK s legendou, poznámkami a zdrojmi údajov | `mapy/` |
| `projekt` | Projekt QGIS s relatívnymi cestami, správa a záznam kontroly | `<územie>.qgz`, `sprava.md`, `tabulky/project_qa.json` |

### Kontrola a spracovanie viacerých území

Pri výpadku katastrálnej služby INSPIRE WFS skúsi doplnok obnoviť overené podklady z iného výpočtu toho istého územia v rovnakom priečinku výsledkov. Ak ich nenájde, automaticky načíta hranice z [archívu ZBGIS](https://www.gku.sk/gku/produkty-sluzby/na-stiahnutie/zbgis.html) (GKÚ Bratislava, CC BY 4.0). Archív môže byť starší. Zdroj a dátum hranice nájdete v paneli, v súbore `data/hranica_zdroj.json` a po dokončení v správe. Na odvodenie obvodu treba aj údaje OpenStreetMap.

Pri výpadku služby VÚPOP a neúplných overených lokálnych údajoch pokračuje výpočet automaticky s 29 mapami (10 MÚSES a 19 VZFU). Správa uvádza dôvody vynechania ďalších 10 listov.

Od verzie 0.3.0 je v doplnku QGIS predvolene zapnutá voľba **Automaticky pokračovať po obnovení služby**. Pre vybraný priečinok ju môžete vypnúť a znova zapnúť. Čakajúce úlohy sa ukladajú v profile QGIS a zostanú tam aj po reštarte. Kým je QGIS spustený a doplnok zapnutý, každých 10 minút overí dostupnosť služby. Panel môžete zavrieť.

Po obnovení VÚPOP pribudnú len chýbajúce 3 listy MÚSES a 7 listov VZFU. Pri inom dočasnom výpadku doplnok zopakuje skript, ktorý nedokončil sťahovanie, a vykoná zostávajúce zvolené kroky. Ak môže overiť už stiahnuté údaje, použije ich znova. Pri neuložených zmenách počká. Uložený projekt daného územia môže dočasne zatvoriť a znova otvoriť. Pri miestnej chybe výpočet automaticky neopakuje.

Ak chcete mapy doplniť ručne, použite **Otvoriť uložený výpočet… → Dopočítať 10 máp VÚPOP** alebo `python-qgis run.py --site modra --complete-vupop`.

Pri doplnení zostanú pôvodné mapy, hranice honov a trasy ciest nezmenené. Všetkých 39 listov je v jednom pracovnom projekte. Pôvodný návrh vznikol bez LPIS a bilancie SZO a KES zostávajú predbežné. Rozsah zmien nájdete v `sprava.md`. Ak chcete zosúladiť aj pôvodný návrh s novými podkladmi, zvoľte **Celý výpočet**.

Pri exporte sa kontroluje každý nový PDF, náhľad PNG a správa o rozložení. Pred prepočtom návrhu vznikne záloha v `backups/`. Postup pre [kontrolu 71 území a experimentálny doplnok QGIS](docs/terrain-verification.md) opisuje aj obnovu spracovania a posudzovanie variantov.

### Pravidlá návrhu

- Biocentrá sa odvodzujú zo súvislých plôch lesa a nelesnej drevinovej vegetácie (NDV) s výmerou nad 1 ha. Pri plochách menších ako 3 ha sa navrhuje rozšírenie na priľahlú ornú pôdu, trvalé trávne porasty (TTP) alebo sady.
- Pomenované vodné toky s dĺžkou aspoň 500 m v obvode tvoria základ hydrických biokoridorov s predvolenou šírkou 30 m. Bezmenné toky s dĺžkou aspoň 800 m sa zaraďujú medzi navrhované miestne biokoridory.
- Na ornej pôde so sklonom nad 7° sa navrhujú trávnaté protierózne pásy s drevinami široké 10 m. Pásy sledujú vrstevnice s výškovým intervalom 15 m.
- Opatrenie OP 6 zahŕňa zatrávnenie ornej pôdy na svahoch nad 12° podľa 5. číslice kódu BPEJ v rozsahu 6 až 9. Opatrenie OP 4 sa vzťahuje na zosuvné územia podľa Geologickej mapy SR v mierke 1 : 50 000.
- Existujúce poľné cesty dlhé aspoň 400 m sa zaraďujú medzi vedľajšie poľné cesty (VPC) s návrhom rekonštrukcie. Najdlhšie úseky napojené na verejnú cestu sa zaraďujú medzi hlavné poľné cesty (HPC). Hony nad 60 ha sa delia novou VPC. Nadbytočné navrhované cesty sa vypúšťajú pri zachovaní prístupu k honom.
- Existujúce TTP a sady si zachovávajú funkciu. Pri ornej pôde sa navrhuje zatrávnenie, ak prevláda TPK skupiny T, aspoň 50 % plochy leží na svahoch nad 12° alebo aspoň 30 % na zosuvoch. TPK O1 zostáva ornou pôdou. Dôvod zaradenia každého honu je uvedený v `VZFU_hony.csv`.

Konfigurácia `sites/<k_u>.yaml` obsahuje nastavenia územia, stupne ekologickej stability, vybrané prahové hodnoty a vlastné texty. Príklady ich zápisu sú v `sites/sablona.yaml`. Ďalšie geometrické pravidlá a prahové hodnoty sú definované priamo vo výpočtových skriptoch.

### Vetrolamy

V časti `muses` zvoľ `auto` na odhad osi silného vetra alebo zadaj overený smer, **odkiaľ fúka erózne účinný vietor**. Číselný azimut sa meria od geografického severu v smere hodinových ručičiek (0 až menej ako 360°, napríklad `315` pre severozápadný vietor). Bez sekcie `vetrolamy` sa zobrazí iba ohrozenie pôdy. Údaje o vetre sa sťahujú len pri voľbe `auto`.

```yaml
muses:
  vetrolamy:
    smer_vetra_deg: auto
    # mesiace_vetra: [3, 4, 5]  # príklad pre jar, predvolene celý rok
    sirka_m: 12
    rozstup_m: 400
    min_dlzka_m: 150
    min_plocha_ha: 2
    min_erozia: 2
```

Pri voľbe `auto` sa súradnice ťažiska obvodu pošlú do [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api). Hodinové rýchlosti a smery vetra vo výške 10 m za roky 2016 – 2025 (UTC) pochádzajú z [ERA5](https://doi.org/10.24381/cds.adbb2d47). Odpoveď sa uloží do `data/raw/era5_*.json` a pri zmene mesiacov sa použije znovu. Bezplatné API je určené na [nekomerčné použitie](https://open-meteo.com/en/terms).

Mesiace vyber podľa obdobia, keď pôdu nekryje porast. Skript vynechá bezvetrie a z hodín s rýchlosťou aspoň na úrovni 90. percentilu vypočíta priemer dvojitých uhlov. Polovica výsledného uhla určí os, takže opačné vetry sa navzájom nevyrušia. Pri viac ako 10 % chýbajúcich hodín, bezvetrí počas celého obdobia alebo slabej sústredenosti smerov (dĺžka priemerného vektora R₂ < 0,2) sa výpočet zastaví. Tieto hranice slúžia na predbežný návrh. Prah erózie závisí aj od pôdy a jej vlhkosti.

V `tabulky/veterna_ruzica.csv` sú počty a podiely hodín v 16 smeroch, prah rýchlosti a obidve osi. Súbor `veterna_ruzica.svg` zobrazuje silný vietor. Pri návrhu pásov sa ružica zobrazí aj na B_UM-4c a A_UM-8b. Mriežka ERA5 má rozlíšenie približne 25 km, preto smer over podľa miestnych meraní a reliéfu.

Krok `muses` pretne ornú pôdu v obvode (VM 1, kód 1) s triedami veternej erózie VÚPOP od zvoleného prahu po triedu 4. Odpočíta prvky MÚSES, opatrenia a orientačné odstupy od zmapovaných ciest, tratí, budov, tokov a sietí. V každej súvislej ploche od 2 ha vedie osi [kolmo na vietor](https://www.nrcs.usda.gov/conservation-basics/land/forests/agroforestry-systems/field-windbreak) so zohľadnením natočenia siete S-JTSK. Pásy majú predvolenú šírku 12 m a rozstup osí 400 m. Úseky kratšie ako 150 m sa vynechajú.

Vrstvy `interakcne` a `ip_osi` spája kód IP. Filter `"stav" = 'navrhovaný vetrolam'` vyberie návrh. Dĺžku a výmeru uvádza `bilancia_prvkov_MUSES.csv`. V KES sa použije stupeň líniovej NDV (kód 7). VZFU vyčlení pásy z honov a zaradí ich medzi protierózne zariadenia. Vrstva `vetrolamy_delenie` zobrazuje tie isté pásy. Na kontrolu slúžia mapy B_UM-4c, VM 3 a výsledná mapa VZFU.

Ak sú vstupné vrstvy už pripravené, spusti `run.bat --site nazov_uzemia --from muses`. Tento krok prepíše aj ručné zmeny návrhu. Pred spustením si ich zálohuj.

## Obmedzenia a odborné overenie

- Druhové zloženie porastov, invázne druhy, kultúrne prvky, skládky a meliorácie vyžadujú terénny prieskum. Príslušné položky v mapách a evidenčných listoch sú označené „terénny prieskum“ alebo „doplniť“.
- Kódy, názvy a väzby prvkov RÚSES sa dopĺňajú podľa textovej a mapovej časti RÚSES okresu do `sites/*.yaml`. Automatické označenie prvku ako regionálneho alebo nadregionálneho nepotvrdzuje jeho zhodu s RÚSES.
- Návrh vetrolamov je orientačný. Smer vetra over podľa miestnej veternej ružice. Šírku, rozstup a druhovú skladbu uprav podľa stanovišťa a očakávanej výšky porastu. V teréne over prístup na pozemky, existujúce porasty a ochranné pásma. Výmera výsadby nevyjadruje výmeru pôdy chránenej pred vetrom.
- PPV sa odvodzuje podľa IG rajónov, nadmorskej výšky a vodných tokov. Vymedzenie jednotiek treba porovnať s Geobotanickou mapou (Michalko a kol.).
- Rekonštrukcia historického využitia je poloautomatická. Lúky sa rozpoznávajú len čiastočne a značky viníc sa nerozpoznávajú, preto môžu byť vinice zaradené do ornej pôdy. Na listoch III. vojenského mapovania s lesom bez kruhových značiek vzniká rovnaká chyba; v ukážke Modry sa týka horskej časti lesa. Výsledok sa kontroluje na `data/raw/img/hist_kontrola.png` a podľa potreby sa opraví vrstva `hist_vyuzitie`.
- Chránené územia sa preberajú z OSM. Ich rozsah a kategórie vyžadujú overenie podľa údajov ŠOP SR a na enviroportal.sk.
- Územný plán, inžinierske siete vrátane plynovodu a vodovodu a údaje lesného hospodárskeho plánu (LHP) nie sú súčasťou automatického spracovania a dopĺňajú sa samostatne.
- Skupiny kvality BPEJ sa preberajú z atribútu VÚPOP. Ich zaradenie treba overiť podľa prílohy nariadenia vlády SR č. 58/2013 Z. z.
- Názvy biocentier vychádzajú z miestnych názvov v OSM. Overené názvy zo ZM SR 1 : 10 000 (`data/raw/img/zmsr.jpg`) sa zapisujú do `muses.mbc_nazvy`.

## Úprava textov a vrstiev

Poznámky mapových listov sa zostavujú z vypočítaných údajov o výškach, sklone, erózii, BPEJ a výmerách. Vlastné znenie sa zadáva v `sites/<k_u>.yaml`. Zástupné výrazy v zložených zátvorkách sa nahrádzajú hodnotami z výpočtu:

```yaml
texty:
  poznamky:
    B_UM-3a:
      - "Členitý reliéf: {zmin} – {zmax} m n. m. Bpv (medián {zmed} m)."
      - "Priemerný sklon {sklon}°; svahy nad 7° tvoria {nad7} % obvodu."
```

Opätovné spustenie kroku `muses` prepíše aj ručne upravené návrhové vrstvy v `data/<k_u>.gpkg`. Ručné zásahy sa preto vykonávajú po výpočte. Ak majú zostať zachované, nadväzujúce spracovanie sa spustí iba príkazom `--steps vzfu mapy`.

## Štruktúra repozitára

```
run.py, run.bat        slovenské rozhranie spustenia; --lang en prepína na angličtinu
run_en.py, run_en.bat  anglické rozhranie spustenia
README.en.md          anglická dokumentácia
sites/                 nastavenia území (sablona.yaml, sablona.en.yaml, modra.yaml)
scripts/               jednotlivé kroky (dajú sa spúšťať aj samostatne s premennou KP_SITE)
tools/                 pomocné skripty (referenčný obrázok s mriežkou na ručnú digitalizáciu;
                       site_from_inputs.py, issue_form.py – konfigurácia územia z formulárov GitHub)
.github/workflows/     ci.yml – kontroly kódu; maps.yml – výpočet máp na serveroch GitHub;
                       issue-maps.yml – výpočet zo žiadosti cez formulár Issues
.github/ISSUE_TEMPLATE/ formulár žiadosti o výpočet máp
docs/img/              náhľady príkladu
mapy/modra/            zverejnené mapové listy Modry (PDF a PNG)
work/                  pracovné priečinky (údaje a výstupy, nie sú v gite)
```

## Zdroje údajov a metodika

ÚGKK SR poskytuje podklady ZBGIS, INSPIRE CP a EL vrátane DMR 5.0, III. vojenského mapovania, ZM SR a ortofotomozaiky. Údaje BPEJ, veternej erózie a LPIS pochádzajú z NPPC–VÚPOP. Geologická mapa SR v mierke 1 : 50 000, IG a HG rajonizácia a podklady Atlasu krajiny SR pochádzajú zo ŠGÚDŠ. Údaje OpenStreetMap sú použité s uvedením © prispievatelia OpenStreetMap, licencia ODbL. Zdroje sú uvedené aj v rohovej pečiatke každého mapového listu a pri ďalšom použití máp sa zachovávajú.

Výpočet KES vychádza z metodiky Reháčkovej, T. a Pauditšovej, E. (2007): stupne ekologickej stability podľa tabuľky č. 4 a hodnotiaca stupnica KES podľa tabuľky č. 5.

## Licencia

Zdrojový kód a konfiguračné súbory projektu sú dostupné pod licenciou [GNU General Public License v3.0](LICENSE) (`GPL-3.0-only`). Pri šírení upravených verzií sa zachováva táto licencia a príjemcom sa poskytuje príslušný zdrojový kód. Softvér sa poskytuje bez záruky v rozsahu uvedenom v licencii.

Vstupné geodáta, mapové podklady a ich použitie v mapových výstupoch podliehajú podmienkam pôvodných poskytovateľov. Pri ďalšom použití máp sa zachovávajú uvedené zdroje a príslušné licencie údajov vrátane ODbL pre OpenStreetMap.

© 2026 Anton Rakhno.
