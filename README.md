# muses-vzfu – MÚSES a VZFU pre pozemkové úpravy v QGIS

Skripty, ktoré pre jedno katastrálne územie na Slovensku pripravia podklady k zadaniu z **krajinného plánovania**:

- **MÚSES** – miestny územný systém ekologickej stability: účelové mapy B_UM-1 až B_UM-7, výsledné mapy VM 1 – VM 3,
  koeficient ekologickej stability (KES), evidenčné listy prvkov;
- **VZFU** – všeobecné zásady funkčného usporiadania územia v obvode projektu pozemkových úprav: mapy časti A (prieskumy
  a rozbory) a C (návrh), návrh poľných ciest, nové hony a ich funkcia, spoločné a verejné zariadenia, bilancie.

Všetko sa robí z verejných údajov (ÚGKK, VÚPOP, ŠGÚDŠ, LPIS, OpenStreetMap). Na začiatku stačí kód katastrálneho územia
a hranica obvodu. Výsledok je **39 mapových listov A3** (PDF + PNG náhľad) a tabuľky v CSV.

> **Dôležité:** výsledok je pracovný návrh, nie hotové zadanie. Skript urobí to, čo sa dá vypočítať z údajov
> (výmery, prekrytia, sklon, erózia, bilancie, prvý návrh prvkov a ciest). Odborné rozhodnutia a overenie v teréne,
> v RÚSES, ÚPN a v ŠOP SR ostávajú na tebe – pozri [Čo skript nerobí](#čo-skript-nerobí).

## Príklad: k. ú. Modra

Ukážka je spracovaná pre k. ú. Modra (okres Pezinok) – len ako príklad, nie je to odovzdaný projekt.
Obvod nie je zo zadania: skript ho odvodil z hranice k. ú. bez zastavaného územia.

| výsledok (k. ú. Modra) | hodnota |
|---|---|
| obvod netto (k. ú. 4 963,5 ha bez 6 zastavaných plôch) | 4 534,9 ha |
| lesy / orná pôda / sady a vinice (VM 1) | 52,5 % / 15,0 % / 11,0 % |
| KES súčasný → po návrhu MÚSES | 2,89 → 2,92 (stredná stabilita) |
| prvky MÚSES | lesný komplex Malých Karpát, 4 MBc, 8 MBk, 23 alejí, OP 1, 2, 5, 6 |
| poľné cesty: HPC / VPC (z toho nové) / prístupové | 1,5 / 9,8 (5,6) / 15,7 km |
| nové hony | 58 honov (najväčší 58,8 ha) + 12 zvyškov na zatrávnenie |
| spoločné a verejné zariadenia (bez prekrytí) | 636,2 ha (14,0 % obvodu) |
| čas spracovania (notebook, vrátane sťahovania) | cca 45 min |

| | |
|---|---|
| ![VM 1](docs/img/VM_1_sucasne_vyuzitie_SKS.png) | ![VM 3](docs/img/VM_3_navrh_MUSES.png) |
| VM 1 – súčasná krajinná štruktúra | VM 3 – návrh MÚSES |
| ![B_UM-3a](docs/img/B_UM_3a_sklon_reliefu.png) | ![B_UM-4b](docs/img/B_UM_4b_vodna_erozia.png) |
| B_UM-3a – sklon reliéfu | B_UM-4b – vodná erózia podľa BPEJ |
| ![C_UM-1](docs/img/C_UM_1_navrh_komunikacnych_zariadeni.png) | ![VZFU](docs/img/VZFU_vysledna_mapa_1_funkcne_usporiadanie.png) |
| C_UM-1 – návrh poľných ciest | VZFU – výsledná mapa funkčného usporiadania (hony) |

## Čo treba mať

- **QGIS 4.x** (testované na 4.2.3, Windows) s GRASS – inštaluje sa spolu s QGIS. Skripty bežia v Pythone, ktorý je súčasťou QGIS
  (`python-qgis.bat`), nič ďalšie sa neinštaluje.
- Internet – údaje sa sťahujú z verejných služieb (spolu niekoľko sto MB na jedno k. ú.).
- Približne 1 GB miesta na disku na jedno k. ú.

## Ako spustiť

1. Skopíruj `sites/sablona.yaml` ako `sites/moje_ku.yaml` a vyplň aspoň:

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

   Ak hranicu obvodu nemáš, riadok `obvod_shp` vynechaj – obvod sa odvodí z hranice k. ú. bez intravilánu (len približne).

2. Spusti v príkazovom riadku v priečinku repozitára:

   ```
   run.bat --site moje_ku
   ```

   alebo priamo `"C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" run.py --site moje_ku`.
   Ak máš QGIS inde, nastav predtým `set QGIS_ROOT=C:\cesta\k\QGIS`.

3. Výsledky sú v `work/moje_ku/`:
   - `mapy/` – listy MÚSES (PDF), `mapy/VZFU/` – listy VZFU, `mapy/nahlad/` – PNG náhľady;
   - `tabulky/` – bilancie a výmery (CSV, oddeľovač `;`, otvára sa v Exceli);
   - `data/<k_u>.gpkg` – všetky vrstvy, dajú sa otvoriť v QGIS a ďalej upravovať;
   - `log/` – podrobný výpis behu (sem pozri, keď niečo zlyhá).

Celé spracovanie trvá 15 – 60 minút podľa veľkosti územia a rýchlosti služieb. Kroky sa dajú spúšťať aj samostatne:

```
run.bat --list                          # zoznam krokov
run.bat --site moje_ku --steps mapy     # len prekreslí mapy (napr. po úprave textov v sites/*.yaml)
run.bat --site moje_ku --from muses     # od návrhu MÚSES ďalej (po ručnej úprave vrstiev v gpkg)
```

Stiahnuté údaje sa nesťahujú znova – ak chceš niektorý súbor stiahnuť nanovo, zmaž ho v `work/<k_u>/data/raw/`.

## Čo skript robí

| krok | čo urobí | výstup |
|---|---|---|
| `obvod_ku` | ak chýba shp obvodu: hranica k. ú. (WFS ÚGKK) bez zastavaného územia (OSM) | `data/obvod_z_ku.gpkg` |
| `obvod` | obvod PPÚ, vylúčené plochy (enklávy), samostatné časti, výmery do tab. 1 | `obvod_vymery.csv` |
| `stiahnut` | BPEJ, veterná erózia, LPIS (VÚPOP); geológia, IG a HG rajóny (ŠGÚDŠ); DMR 5.0 a katastre (ÚGKK); vrstvy ZBGIS z WMS; III. vojenské mapovanie, ZM SR, ortofoto; OSM (cesty, toky, landuse, chránené územia, kóty) | `data/raw/` |
| `priprava` | import do GeoPackage, DMR 2 m / 10 m, tieňovaný reliéf, sklon, expozícia | `data/raster/` |
| `bpv` | posun elipsoidických výšok DMR do Bpv (medián z kót OSM) | `data/bpv_offset.txt` |
| `ls` | LS faktor (dĺžka a sklon svahu) – GRASS r.watershed | `dlzka_svahu.tif` |
| `vm1` | súčasná krajinná štruktúra (18 kategórií) z masiek ZBGIS + LPIS + OSM, chránené územia | `VM1_bilancia_sucasne_vyuzitie.csv` |
| `historia` | rozpoznanie značiek III. VM (krúžky lesa, trávne značky, domy) → historické využitie 1876 – 1884 | `B_UM7_historicke_vs_sucasne.csv` |
| `muses` | PPV, biocentrá (min. 3 ha), biokoridory pozdĺž tokov, interakčné prvky (existujúce NDV, protierózne pásy po vrstevnici, aleje), ekostabilizačné opatrenia OP 1 – OP 6; KES súčasný a navrhovaný; evidenčné listy | `bilancia_prvkov_MUSES.csv`, `KES.csv`, `el.txt` |
| `vzfu` | TPK, chránená pôda, toky a pobrežné pozemky, ochranné pásma; návrh siete poľných ciest (HPC, VPC, prístupové) a nové hony ≤ 60 ha s funkciou (orná pôda / TTP / sady); SZO bez dvojitého započítania; bilancia 6.1 | `C_UM1_cesty_navrh.csv`, `VZFU_hony.csv`, `VZFU_bilancia_SZO.csv`, `VZFU_bilancia_druhov.csv` |
| `mapy` | 13 listov MÚSES + 26 listov VZFU, A3, S-JTSK, s legendou, poznámkami a zdrojmi | `mapy/` |

### Hlavné pravidlá návrhu

- **Biocentrá:** súvislé plochy lesa a NDV > 1 ha; menšie ako 3 ha sa rozšíria na susednú ornú pôdu, TTP alebo sady.
- **Biokoridory:** pomenované toky ≥ 500 m (pás 30 m), bezmenné toky ≥ 800 m ako navrhované MBk.
- **Protierózne pásy:** trávnaté pásy s drevinami š. 10 m po vrstevnici každých 15 m výšky na ornej pôde so sklonom > 7°.
- **OP 6:** zatrávnenie ornej pôdy na svahoch > 12° (5. číslica BPEJ 6 – 9); **OP 4:** zosuvy podľa GM SR 1 : 50 000.
- **Cesty:** existujúce poľné cesty ≥ 400 m sa rekonštruujú ako VPC, najdlhšie od verejnej cesty ako HPC; hony > 60 ha sa delia
  novou VPC; nové cesty, bez ktorých hony nestratia prístup, sa vypustia.
- **Funkcia honov:** existujúce TTP a sady ostávajú; orný hon sa zatrávni pri TPK T alebo ak ≥ 50 % leží na svahoch > 12°
  alebo ≥ 30 % na zosuvoch; TPK O1 ostáva ornou pôdou. Dôvod je zapísaný pri každom hone (`VZFU_hony.csv`).

Prahové hodnoty, stupne ekologickej stability a texty sa dajú zmeniť v `sites/<k_u>.yaml` – všetky možnosti sú opísané
v `sites/sablona.yaml`.

## Čo skript nerobí

- **Nenahradí terénny prieskum.** Druhové zloženie, invázne druhy, kultúrne prvky, skládky a meliorácie sú v mapách
  a evidenčných listoch označené „terénny prieskum“ alebo „doplniť“.
- **Nepozná RÚSES.** Prvky RÚSES (kódy, názvy, väzby) treba vypísať z textu RÚSES okresu do `sites/*.yaml`. Bez toho sú
  všetky biocentrá a biokoridory miestne.
- **Vetrolamy nenavrhuje.** Návrh je urobený pre pahorkatinu a vrchovinu s vodnou eróziou. Na rovine s veternou eróziou
  (Podunajská nížina a pod.) mapa B_UM-4c ukáže ohrozenie, ale vetrolamy treba doplniť ručne.
- **PPV je odvodená**, nie prevzatá z Geobotanickej mapy – hranice podľa IG rajónov, výšky a tokov. Porovnaj s mapou Michalka et al.
- **Historické využitie** je poloautomatické – lúky sa rozpoznajú len čiastočne a vinice (značky viniča) vôbec nie,
  takže vo vinohradníckych obciach sa zarátajú do ornej pôdy. Na niektorých listoch III. VM je les kreslený bez krúžkov –
  napr. v Modre sa tak horská časť lesa zaradila do ornej pôdy. Výsledok treba vždy pozrieť na
  `data/raw/img/hist_kontrola.png` a prípadne opraviť vrstvu `hist_vyuzitie`.
- **Chránené územia** sa berú z OSM (služby ŠOP SR nie sú vždy dostupné) – over ich na enviroportal.sk.
- **ÚPN, siete (plyn, vodovod), LHP** nie sú vo verejných dátach – treba ich doplniť.
- **Skupiny kvality BPEJ** sa berú z atribútu VÚPOP – over ich v prílohe NV SR č. 58/2013 Z. z.
- Názvy biocentier sú z bodov OSM – over ich na ZM SR 1 : 10 000 (`data/raw/img/zmsr.jpg`) a zapíš do `muses.mbc_nazvy`.

## Vlastné texty a úpravy

Poznámky na mapách sa generujú z údajov (výšky, sklon, erózia, BPEJ, výmery …). Keď chceš vlastný text, zapíš ho do
`sites/<k_u>.yaml`; hodnoty z výpočtu sa dajú vložiť cez `{…}`:

```yaml
texty:
  poznamky:
    B_UM-3a:
      - "Členitý reliéf: {zmin} – {zmax} m n. m. Bpv (medián {zmed} m)."
      - "Priemerný sklon {sklon}°; svahy nad 7° tvoria {nad7} % obvodu."
```

Ručne upravené vrstvy v `data/<k_u>.gpkg` (napr. posunutý biokoridor) sa pri ďalšom behu kroku `muses` prepíšu –
uprav ich až nakoniec, alebo po úprave spusti len `--steps vzfu mapy`.

## Štruktúra

```
run.py, run.bat        spustenie
sites/                 nastavenia území (sablona.yaml, modra.yaml)
scripts/               jednotlivé kroky (dajú sa spúšťať aj samostatne s premennou KP_SITE)
tools/                 pomocné skripty (referenčný obrázok s mriežkou na ručnú digitalizáciu)
docs/img/              náhľady príkladu
work/                  pracovné priečinky (údaje a výstupy, nie sú v gite)
```

## Zdroje údajov

ÚGKK SR (ZBGIS, INSPIRE CP a EL – DMR 5.0, III. vojenské mapovanie, ZM SR, ortofotomozaika), NPPC–VÚPOP (BPEJ, veterná erózia,
LPIS), ŠGÚDŠ (Geologická mapa SR 1 : 50 000, IG rajonizácia, Atlas krajiny SR), © prispievatelia OpenStreetMap (ODbL).
Pri použití máp uveď zdroje – každý list ich má v rohovej pečiatke.

Metodika KES: Reháčková, T., Pauditšová, E. (2007) – stupne ekologickej stability (tab. 4) a hodnotiaca stupnica KES (tab. 5).
