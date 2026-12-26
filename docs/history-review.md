# Kontrola B_UM-7 a evidenčných listov od verzie 0.3.1

Výpočet historického využitia je predbežná interpretácia mapy. Pri kontrole začnite údajmi o podiele neurčenej plochy v tabuľke `tabulky/B_UM7_historicke_vs_sucasne.csv`. Ak jej výmera presahuje toleranciu 1 m², stĺpec zmeny výmery zostáva prázdny. V súbore `tabulky/history_qa.json` hodnota `passed` overuje geometrickú celistvosť. Hodnota `comparison_supported` vyjadruje, či zostala neurčená plocha v rámci tejto tolerancie. Ani úplné pokrytie nepotvrdzuje správnosť všetkých tried.

## Ako čítať mapu

- Pridajte do QGIS raster `data/raster/hist_podklad.vrt`, ktorý vzniká pri vykreslení B_UM-7. Odkazuje na použité `data/raw/img/hm3.jpg`. Z GeoPackage územia pridajte vrstvy `obvod` a `hist_vyuzitie`.
- Na liste B_UM-7 je dnešný les a NDV vyznačený zeleným obrysom. Jeho poloha nedokazuje historický les. Fialová označuje neurčené využitie. Pri prekrytí značiek šrafami alebo popisom môže zostať neurčený aj celý obvod.
- Pri spracovaní obrazu s rozlíšením 2 m sa prah tmavých pixelov prispôsobuje jasu papiera. Pri stromoch sa sleduje aj svetlý stred kruhu spojeného s ďalšou čiarou. Osamelé značky, body na jednej priamke a duplicity v triedach lesa a lúk sa filtrujú. Veľkosť výslednej bunky je 10 m.
- Pri prevahe hustej šrafúry sa pôda bez presvedčivých značiek neurčí. Na čitateľnejších listoch sa odhad ornej pôdy zo zvyšku uvádza osobitne. Skontrolujte najmä drobné značky lúk, viníc a okraje sídiel. Súbor `data/raw/img/hist_kontrola.png` slúži iba na kontrolu automatických značiek pred orezaním a opravami.

## Ako zachovať opravy

1. V priečinku `data` daného výpočtu vytvorte súbor `hist_overene.gpkg` s polygónovou vrstvou `hist_overene` v EPSG:5514. Pridajte dve textové polia `kat` a `zdroj`.
2. Zakreslite len skontrolované plochy. Do poľa `zdroj` uveďte použité mapovanie, list a podľa potreby archívnu značku. Do poľa `kat` zadajte jednu z hodnôt `les`, `lúky a pasienky`, `orná pôda`, `vodné toky`, `zastavané plochy (domy, dvory)` alebo `nerozpoznané`. Posledná možnosť umožňuje odmietnuť nepresvedčivý automatický odhad.
3. Uložte úpravy a uvoľnite otvorené vrstvy výpočtu. Spustite znovu krok `historia` a následne export máp. Ak potrebujete aktualizovať celý nadväzujúci návrh, najprv zálohujte ručné úpravy a spustite výpočet od kroku `historia`. Pri dosiahnutom režime `completed-vupop` platia obmedzenia opakovania jednotlivých krokov popísané v návode.
4. Výpočet oreže overené polygóny na obvod a použije ich pred automatickými triedami. Pri prekryve, chýbajúcom zdroji, neplatnej geometrii, nepovolenej triede alebo polygóne mimo obvodu sa výpočet zastaví. Zoznam vstupných prvkov, výmery a zdroje sú v `reviewed_features` v `tabulky/history_qa.json`. Pôvodný súbor `hist_overene.gpkg` zostáva zachovaný.

## Lesné prvky

Pri prvku `RBk L` sa vypĺňa terestrický biokoridor, pri `RBc MK` regionálne biocentrum. Dlhšia os lesného komplexu nevyjadruje dĺžku vodného toku. Texty o brehových porastoch sa používajú pri vodných tokoch. Vlastné texty evidenčných listov v YAML majú prednosť. Kód, polohu a funkciu overte v RÚSES a v teréne.
