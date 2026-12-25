# Kontrola 71 území a práca s projektom QGIS

## Samostatné územie

Príkaz `run.bat --site modra` spustí celý výpočet. Na Linuxe sa používa Python s modulmi QGIS. Posledný krok `projekt` vytvorí súbor QGZ s relatívnymi cestami, správu `sprava.md` a kontrolné súčty v `tabulky/project_qa.json`. Pri prenose skopírujte celý pracovný priečinok územia vrátane údajov. Samotný QGZ neobsahuje podkladové súbory.

Hranica odvodená z katastra a zastavaných plôch OSM je orientačná. Presný obvod zo zadania sa nastavuje v `obvod_shp`. Voľba `intravilan_budovy: true` pridáva pri odvodení hranice zhluky budov z osobitného dotazu OSM. Táto voľba už nezávisí od prítomnosti súboru `osm.json` z iného kroku. Po zmene hranice zvoľte nový pracovný priečinok, aby staršie rastre neostali v inom rozsahu.

Skript kontroluje zápis do GeoPackage, celistvosť PPV a historického využitia, bilanciu SZO a nové výstupy všetkých 39 listov. Každý beh má vlastný `log/run_*.json` a textový log. Pri chybe je návratový kód nenulový. Po oprave zdroja sa dá pokračovať od chybného kroku, napríklad `run.bat --site modra --from stiahnut`. Pri voľbe `--steps mapy` vzniknú iba mapové výstupy. Správu a projekt doplní `--steps projekt`.

Súbor `tabulky/vm1_qa.json` porovnáva každý druh využitia s počtom buniek na metrovej mriežke. Rozdiel nad 0,01 m² pri ktorejkoľvek triede po prevode na polygóny zastaví ďalšie spracovanie. Pri výpočte obvodu sa spoja aj úseky hraníc z viacerých častí relácie OSM. Výmera po vonkajšej hranici zahŕňa samostatné časti a výmera vylúčených plôch zohľadňuje ostrovy vnútri enkláv.

Pri oreze reliéfu sa pôvodná hranica bez zjednodušenia prenesie priamo na mriežku každého rastra. Skript zachováva hodnoty buniek a kontroluje ich po zápise. Pri WMS sa všetkých 25 vrstiev ZBGIS po prevode na polygóny znovu otvorí. Platná maska bez označených buniek má v GeoPackage zodpovedajúcu prázdnu vrstvu.

Na mape VM 1 sa výmera najväčšieho dielu LPIS počíta len z časti vnútri obvodu. Pri vynechaní plôch lesa, ciest alebo prvkov MÚSES sa pri prázdnej vrstve zachová pôvodná geometria. Chyba geometrickej operácie preruší výpočet.

V tabuľke `VZFU_hony.csv` označuje kód `Hon` samostatný hon a kód `Z` izolovaný zvyšok určený na zatrávnenie. Výsledná mapa aj kontrola uvádzajú tieto dve skupiny oddelene. Ak sú v obvode len zvyšky, mapa neuvádza najväčší hon. Pri kontrole série sa každý kód a výmera v tabuľke porovnávajú so záznamom v GeoPackage po zaokrúhlení na 0,01 ha.

V správe a v poli `geological_coverage` súboru `project_qa.json` sa uvádza plocha pokrytá jednotlivými polygónovými vrstvami ŠGÚDŠ. Prekrývajúce sa plochy sa započítajú raz. Prvky, ktoré sa obvodu iba dotýkajú, k výmere neprispievajú. Územie bez údajov si vyžaduje overenie u poskytovateľa.

Na mapách širších vzťahov sa prehľadová mapka, severka a mierka presunú do voľného priestoru medzi poznámkami a údajmi o projekte, ak by prekrývali obsah mapy a zmestia sa spolu do panelu. Pri nedostatku miesta sa zachová poloha v mapovom poli a prípadné prekrytie podkladu sa uvedie v zázname kontroly.

## Nová séria z aktuálnych služieb

Použite samostatný klon alebo pracovný strom Git bez predchádzajúcich údajov v `work`. Všetky príkazy spúšťajte z koreňa repozitára cez Python QGIS. Vo Windows možno použiť PowerShell.

```powershell
$env:QGIS_ROOT = 'C:\Program Files\QGIS 4.2.3'
$python = Join-Path $env:QGIS_ROOT 'bin\python-qgis.bat'
& $python tools/terrain_batch.py --prepare --watch
```

Poradie určuje `sites/t_order.txt`. Procesy získavajú hranice, OSM, WMS, tri vrstvy VÚPOP a sedem vrstiev ŠGÚDŠ. Pri nedostupnosti služby sa kontrola opakuje približne každých päť minút. Predbežne sa počíta reliéf a interpretácia historického mapovania. Výpočet návrhu čaká na všetky potrebné vstupy. Úspešná odpoveď bez prvkov je samostatný prípad. Pri nedostupnom zdroji sa žiadna prázdna vrstva nevyrába.

Čas začiatku série je uložený v `work/_tests/campaign.json`. Každé územie má `work/_tests/<územie>/sources.json` s kontrolnými súčtami, pre vrstvy ArcGIS aj s adresou služby, rozsahom, počtom prvkov a časom prevzatia. Súbory z predošlej série sa do novej série nezapočítajú. Po prerušení obnovte rovnakú sériu až po ukončení existujúcich pracovníkov. Znovu použite pôvodný príkaz. Súbežne nespúšťajte druhú kópiu spracovania rovnakých údajov.

- `work/_tests/stats.csv` uvádza každý katastrálny kód, čakajúce vstupy, stav, overené listy, chyby a výmery. Stĺpce `n_hony` a `n_remnants` uvádzajú počty honov a izolovaných zvyškov.
- `work/_tests/<územie>/stats.json` obsahuje podrobnosti o jednotlivých skriptoch a výstupoch.
- `& $python tools/terrain_inspect.py --watch` nezávisle kontroluje referenčný kód katastra, geometriu, súradnicový systém, pokrytie rastrami a podiel nerozpoznaných buniek. Výsledky sú v `work/_tests/terrain.csv`.
- `& $python tools/terrain_inspect.py --verify-clips` po príprave overí každú orezanú bunku výšok, expozície, LS, sklonu a tieňovania oproti hodnotám na pôvodnej mriežke. Počty buniek sú v `work/_tests/clip_checks.csv`.
- `& $python tools/terrain_preview.py --watch` počas čakania overuje štyri listy širších vzťahov a reliéfu a vytvorí `podklady.qgz`. Stav je v `preview.json` a v stĺpci `preliminary_sheets`. Riadne overenie vyžaduje nový export všetkých 39 listov.
- `python tools/terrain_exports.py` otvorí dokončené projekty a nezávisle vykreslí každú stranu PDF. Preverí aj veľkosť papiera, orientáciu, obsah a čitateľnosť súborov PNG a relatívne odkazy v projekte. Používa samostatné prostredie Python s balíkmi Pillow a PyMuPDF. Výsledky, odtlačky súborov a upozornenia zo sadzby sú v `work/_tests/exports.csv`. Voľba `--preview` preverí iba štyri predbežné listy a uloží `preview_exports.csv`.
- `& $python tools/terrain_batch.py --only t_mojs` opakuje neúspešný výpočet pripraveného územia po oprave.
- `& $python tools/terrain_compare.py` porovná dostupné tabuľky a vypíše odchýlky.

Stav `passed` znamená splnenie technických kontrol konkrétnej verzie výpočtu. Pri vektorovej PPV a historickom využití sa po opätovnom otvorení povoľuje najviac 1 m² medzier, 1 m² prekryvov a 1 m² mimo obvodu. Pri porovnaní rastrových výmer s vektorovým obvodom je pracovná tolerancia 1 % alebo 0,05 ha podľa väčšej hodnoty. Zaokrúhlená bilancia pred návrhom a po návrhu sa musí zhodovať do 0,1 ha. Pre hony platí `vzfu.hon_max_ha` s predvolenou hodnotou 60. Tieto hranice slúžia na technické porovnanie verzií.

## Pracovná séria bez VÚPOP

Pri nedostupnosti VÚPOP možno výslovne zvoliť pracovnú sériu pre 71 území. Výstupy vzniknú v `work/bez_vupop/<územie>`. Štandardné spracovanie naďalej vyžaduje všetky zdroje a 39 listov. Pri pracovnej sérii sa nepoužijú staršie snímky ani náhradné prázdne vrstvy.

V novom pracovnom strome prvý príkaz postupne získa ostatné zdroje vrátane geológie a pripraví štyri nezávislé listy. Ak sú už v aktuálnej sérii pripravené, začnite kontrolou náhľadov. Premenná `$python` označuje Python QGIS podľa príkladu vyššie. Samostatný `python` potrebuje PyYAML, Pillow a PyMuPDF.

```powershell
& $python tools/terrain_partial.py --stage acquire
python tools/terrain_exports.py --preview
& $python tools/terrain_partial.py --stage base
& $python tools/terrain_partial.py --stage design
& $python tools/terrain_partial.py --stage maps
python tools/terrain_partial_report.py --recheck
```

Pri súbežnom spracovaní rôznych území možno kroky `design`, `maps` a kontrolu spustiť s voľbou `--follow`. Opakované spustenie vynechá úspešné kroky. Ak treba po úprave zopakovať úspešný krok, použite napríklad `--stage design --only t_mojs --redo` a následne `--stage maps --only t_mojs`. Súčasne nesmie prebiehať druhý výpočet toho istého kroku na tom istom území. Po opätovnom spracovaní spustite kontrolu.

Pracovná verzia overuje 29 listov vrátane štyroch už overených nezávislých máp. Zoznam desiatich vynechaných výstupov je v správe každého územia. Kontrola `verified_partial` zahŕňa opätovné otvorenie projektu, súčty výmer, geometriu PPV a historického využitia, každý hon a kontrolu PDF a PNG. Prehľad a výsledky sú v `work/bez_vupop/report.md`, `stats.csv` a `exports.csv`.

VM 1 používa ZBGIS a OSM bez LPIS. Hony majú geometriu a výmeru, ich funkcia ostáva neurčená. V tabuľke sú TPK a trieda ohrozenia vodnou eróziou prázdne. Pri posudzovaní ciest chýba ochrana pôdy podľa BPEJ. Výpočet nepoužíva OP 6 ani návrh vetrolamov. KES a pracovná bilancia v `VZFU_bilancia_druhov_pracovna.csv` sú predbežné. Na ďalšie rozhodovanie treba doplniť chýbajúce zdroje a odborné posúdenie.

## Doplnok MÚSES a VZFU pre QGIS

V správcovi doplnkov QGIS zvoľte inštaláciu zo ZIP a vyberte `muses_vzfu.zip`. Archív už obsahuje skripty potrebné na výpočet. Na počítači používateľa stačí overená inštalácia QGIS 4.2.3 pre Windows s GRASS GIS a dodávanými knižnicami Pythonu. Na sťahovanie údajov potrebujete internet a dostupné verejné služby. Pri zostavení zo zdrojového kódu príkaz `python tools/package_plugin.py` vytvorí súbor `work/muses_vzfu.zip`.

1. V ponuke doplnkov otvorte **MÚSES a VZFU → Nové územie…**. Zadajte presný názov a šesťmiestny kód katastrálneho územia, obec, okres, kraj, autora a dátum. Dátum slovom a rok sa doplnia automaticky a môžete ich upraviť.
2. Vyberte priečinok výsledkov. Pre kód 828459 vznikne priečinok `ku_828459`. Pri opakovanom vytvorení územia bude mať nový priečinok príponu `_2`, `_3` a podobne. Nastavenia sa uložia automaticky.
3. Ak máte zadanú hranicu PPÚ, vyberte jeden súbor SHP alebo GeoPackage s jedinou neprázdnou líniovou alebo polygónovou vrstvou v EPSG:5514. Doplnok uloží vlastnú kópiu. Bez súboru vytvorí orientačný obvod z katastra a údajov OpenStreetMap.
4. Na kontrolu hranice zvoľte **Iba obvod a kontrola výmer → Spustiť výpočet**. Otvorte `podklady.qgz` a skontrolujte `tabulky/obvod_vymery.csv`. Pred ďalším výpočtom uložte úpravy a v QGIS otvorte prázdny projekt (Ctrl+N), aby sa uvoľnili údaje.
   Ak kataster INSPIRE WFS neodpovedá, doplnok skúsi obnoviť overené údaje toho istého územia zo susedného priečinka. Ak ich nenájde, automaticky stiahne [administratívne hranice ZBGIS](https://www.gku.sk/gku/produkty-sluzby/na-stiahnutie/zbgis.html) (GKÚ Bratislava, CC BY 4.0, približne 40 MB). V paneli a v súbore `data/hranica_zdroj.json` overte zdroj a dátum. Archív môže byť starší. Ak služba vráti nesprávny kód alebo iný názov, výpočet sa zastaví. Skontrolujte údaje o území. Archív hraníc nenahrádza OpenStreetMap, DMR ani WMS.
5. Pre všetky mapy zvoľte **Celý výpočet → Spustiť výpočet**. Po úspešnom dokončení použite **Otvoriť projekt QGIS → Mapové listy…**. Projekt obsahuje priestorové vrstvy a 39 tlačových zostáv A3 s náhľadmi hotových máp. Na tlač použite pôvodné PDF v priečinkoch `mapy` a `mapy/VZFU`.
6. Ak služba VÚPOP neodpovedá a chýba úplná overená lokálna kópia jej podkladov, výpočet automaticky pokračuje bez nich. Pri dostupnosti ostatných zdrojov vznikne 10 listov MÚSES a 19 listov VZFU. V projekte a na mapách je uvedené označenie pracovnej verzie bez VÚPOP. Súbor `sprava.md` uvádza všetkých 10 vynechaných máp a dôvody. Výpočet neodhaduje chýbajúce pôdne údaje. Ak existovali staršie verzie vynechaných máp, po úspešnom exporte ich nájdete v `backups`.
7. Od verzie 0.3.0 je voľba **Automaticky pokračovať po obnovení služby** predvolene zapnutá. Pre vybraný priečinok ju môžete vypnúť a znova zapnúť. Čakajúce úlohy zostanú v profile QGIS aj po reštarte. Kým je QGIS spustený a doplnok zapnutý, každých 10 minút overí dostupnosť služby aj pri zatvorenom paneli.
   Pri neuložených zmenách doplnok počká. Uložte projekt a ukončite úpravy vrstiev. Doplnok môže projekt daného územia dočasne zatvoriť. Znova ho otvorí, ak ste medzitým nezačali pracovať na inom projekte.
8. Po obnovení VÚPOP doplnok overí BPEJ, veternú eróziu a LPIS, doplní funkcie pôvodných honov a pripraví len chýbajúce 3 listy MÚSES a 7 listov VZFU v dočasnej kópii. Pred uložením skontroluje všetkých 39 listov. Záloha nahradených súborov zostane v `backups`. Ručne môžete doplnenie spustiť cez **Otvoriť uložený výpočet… → Dopočítať 10 máp VÚPOP**.
9. Pôvodných 29 listov, geometria honov a trasy ciest zostanú bez zmeny. Preverte prieniky OP 6 s pôvodnými honmi. VM 1 vznikla bez LPIS a hodnoty KES aj bilancie SZO a MÚSES zostávajú predbežné. Rozsah doplnenia je v `sprava.md`. Ak chcete podľa obnovených zdrojov prepracovať aj celý návrh, zvoľte **Celý výpočet**.

Pri dočasnom výpadku inej služby doplnok po obnovení spojenia zopakuje skript, ktorý nedokončil sťahovanie, a vykoná zostávajúce zvolené kroky. Ak môže overiť už stiahnuté údaje, použije ich znova. Pri miestnej chybe výpočet automaticky neopakuje. Podrobnosti nájdete v priečinku `log`.

Na prenos výsledkov skopírujte celý priečinok územia vrátane `nastavenia`, `data`, `tabulky` a `mapy`. Súbor QGZ používa pre priestorové vrstvy relatívne odkazy. Projekt si môžete otvoriť priamo v QGIS. Na pokračovanie vo výpočte vyberte v doplnku **Otvoriť uložený výpočet…** a ukážte na priečinok daného územia.

V otvorenom projekte možno dvojklikom prejsť na problematický prvok. Prepojenie cestných úsekov sa preveruje v pôdoryse s toleranciou `vzfu.napojenie_m` (predvolene 1 m). Pri honoch sa sleduje aspoň 150 m hranice do vzdialenosti 12 m od napojenej siete. Mimoúrovňové križovania, právo prejazdu, funkčnosť koridorov, súlad s RÚSES a podkladmi ŠOP SR vyžadujú samostatné odborné overenie.

Automatické vrstvy sú v projekte iba na čítanie. Vybrané návrhové prvky možno s poznámkou uložiť do `data/posudene.gpkg` a upraviť v QGIS. Každý variant má vlastný identifikátor a odtlačok pôvodnej geometrie. Ďalší výpočet ponechá posúdené varianty oddelene. V `project_qa.json` sú označené zmeny geometrie na oboch stranách. Pri zmene číslovania je potrebné overiť zhodu objektov ručne. Mapy a výmery vychádzajú z vypočítaných vrstiev. Prevzatie posúdených variantov do záverečnej dokumentácie ostáva úlohou projektanta.
