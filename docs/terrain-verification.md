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

## Experimentálny doplnok

Spustite `python tools/package_plugin.py`. V správcovi doplnkov QGIS nainštalujte `work/muses_vzfu.zip` zo súboru ZIP. Doplnok potrebuje lokálny repozitár a jeho závislosti. V ponuke MÚSES a VZFU vyberte dôveryhodný súbor `sites/*.yaml` z tohto repozitára. Panel ponúka celý výpočet aj prepočet od vybraných krokov. Pred prepočtom zatvorte príslušný projekt, aby vrstvy neblokovali zápis do GeoPackage.

Po výbere konfigurácie možno tlačidlom **Vybrať obvod PPÚ pre nový výpočet** pripojiť SHP alebo GeoPackage s jednou líniovou alebo polygónovou vrstvou v EPSG:5514. Vznikne nová lokálna konfigurácia `sites/local_ppu_*.yaml` a použije sa samostatný pracovný priečinok. Pôvodný projekt ostane zachovaný. Najskôr spustite kontrolu obvodu a porovnajte výmery so zadaním. Na spracovanie všetkých podkladov potom zvoľte celý výpočet.

V otvorenom projekte možno dvojklikom prejsť na problematický prvok. Prepojenie cestných úsekov sa preveruje v pôdoryse s toleranciou `vzfu.napojenie_m` (predvolene 1 m). Pri honoch sa sleduje aspoň 150 m hranice do vzdialenosti 12 m od napojenej siete. Mimoúrovňové križovania, právo prejazdu, funkčnosť koridorov, súlad s RÚSES a podkladmi ŠOP SR vyžadujú samostatné odborné overenie.

Automatické vrstvy sú v projekte iba na čítanie. Vybrané návrhové prvky možno s poznámkou uložiť do `data/posudene.gpkg` a upraviť v QGIS. Každý variant má vlastný identifikátor a odtlačok pôvodnej geometrie. Ďalší výpočet ponechá posúdené varianty oddelene. V `project_qa.json` sú označené zmeny geometrie na oboch stranách. Pri zmene číslovania je potrebné overiť zhodu objektov ručne. Mapy a výmery vychádzajú z vypočítaných vrstiev. Prevzatie posúdených variantov do záverečnej dokumentácie ostáva úlohou projektanta.
