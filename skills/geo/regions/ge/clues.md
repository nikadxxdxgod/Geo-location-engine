# Georgia clues

Entries use the shared format (`references/clues/README.md` in geo-sleuth). Only clues whose "Points to" stays inside Georgia belong here; clues that tell Georgia apart from its neighbours go into geo-sleuth's `references/clues/global.md`.

## Using this pack

### Two boundary trees in Abkhazia and South Ossetia
- Look for: a candidate in Abkhazia or South Ossetia (Cyrillic-only signs, see below), or a board step that lists the children of Georgia or of a region
- Points to: Georgia has no effective control over Abkhazia and South Ossetia. OpenStreetMap maps the administration in place there as `boundary=administrative`: Abkhazia's districts sit under the Autonomous Republic of Abkhazia, and South Ossetia is an admin_level 3 area with its own districts (Цхинвал, Знауыры район, Дзауы район, Ленингоры район…). Georgia's de jure municipalities there (Java, Eredvi, Tighva, Kurta, Akhalgori; Gagra, Gudauta, Sokhumi, Gulripshi, Ochamchire, Gali, Upper Abkhazia) are `boundary=disputed` relations. `board.py children` and this pack's admin table follow the `administrative` tree; for the de jure units query `osm_local find '["boundary"="disputed"]["admin_level"="6"]'`
- Strength: method note (no strength of its own)
- Counterexamples: OSM editors change these relations; the tree in this table is the one of the 2026-12-02 extract. A municipality name such as "Akhalgori" or "Java" names a town as well as a unit, and the town keeps its name in both trees
- Sources: en.wikipedia "Administrative divisions of Georgia (country)", https://en.wikipedia.org/wiki/Administrative_divisions_of_Georgia_(country); OpenStreetMap boundary relations (tags `boundary`, `claimed_by`, `disputed_by`, `note`), Geofabrik extract georgia-latest 2026-12-02

## Text and numbers

### Landline area code on signs and vehicles
- Look for: a fixed-line number on a shop sign, banner or company van: `032 2xx xx xx`, `(0422) 2x xx xx`, `+995 431 xx xx xx`
- Points to: the municipality of that landline → `clues.py lookup area-code <whole number> --country ge`; since the 2011 reform a code starting with 3 is in eastern Georgia and one starting with 4 in western Georgia; Tbilisi is 32
- Strength: medium (single source; a shop's own landline is usually local)
- Counterexamples: numbers starting with 5 are mobile and say nothing about the place (number portability since 2011); 7XX are non-geographic (790/791 fixed wireless), 8XX toll-free; a chain's sign may show its head office, often in Tbilisi; a sign older than 2011 may show a code from the previous plan
- Sources: en.wikipedia "Telephone numbers in Georgia (country)", geographic numbering table, https://en.wikipedia.org/wiki/Telephone_numbers_in_Georgia_(country)

### Russian-plan phone numbers
- Look for: a number written `+7 840 …` or `+7 940 …` (or `8 840`, `8 940`), or `+7 929 …`, on a sign inside what otherwise looks like Georgia
- Points to: `+7 840` / `+7 940`: Abkhazia (formerly `+995 44`); `+7 929`: South Ossetia (the calling codes given for them by Wikipedia)
- Strength: medium (single source each)
- Counterexamples: +7 is Russia's calling code, so any +7 number can also be an ordinary Russian number; a business in Georgia proper may list a Russian contact number
- Sources: en.wikipedia "Abkhazia", infobox calling code, https://en.wikipedia.org/wiki/Abkhazia; en.wikipedia "South Ossetia", infobox calling code, https://en.wikipedia.org/wiki/South_Ossetia

### Number plates carry no region
- Look for: Georgian plates: current `AA-123-AA` (since 1 September 2014, blue strip with the flag and `GE` on the left), or older `AAA-123`
- Points to: nothing below the country. Current plates have no region code. On `AAA-123` plates the first letter named the territory of registration only until 2004 (A Tbilisi, B Adjara, C Abkhazia, D Kutaisi, E Rustavi, F Zugdidi, L Poti, M Guria, N Akhaltsikhe, O Gori, P Mtskheta, R Telavi, S Bolnisi); after that the combination was free, and the old format stays valid until 2030
- Strength: weak (single source): an `AAA-123` plate on a visibly pre-2004 car can hint at a region; never use the letter on a newer car
- Counterexamples: vanity and bought-up series (e.g. TBC, MZE, POL, SOS) on old-format plates; the old letters look like the 2004 list but mean nothing after 2004; Soviet-era plates (to 1993) used ГА, ГГ, ГР for all of Georgia, АИ only for Abkhazia and ЮО only for South Ossetia
- Sources: en.wikipedia "Vehicle registration plates of Georgia (country)", sections "1993 to 2014" and "Current series", https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Georgia_(country)

### Cyrillic-only signs and ruble prices
- Look for: shop signs, street signs and price tags only in Cyrillic (Russian, Abkhaz or Ossetian) with no Georgian script, prices in rubles
- Points to: Abkhazia or South Ossetia, which use the Russian ruble; elsewhere in Georgia signs are in Georgian script and prices in lari
- Strength: medium (one source per territory)
- Counterexamples: a Russian-language sign or a ruble price can also turn up in Georgia proper; old Soviet-era signs; neighbouring Russia across the Greater Caucasus looks the same
- Sources: en.wikipedia "Abkhazia", infobox currency and section Economy, https://en.wikipedia.org/wiki/Abkhazia; en.wikipedia "South Ossetia", infobox currency, https://en.wikipedia.org/wiki/South_Ossetia

## People and languages

### Armenian script and Armenian churches
- Look for: shop signs or inscriptions in Armenian script (Ա, Բ, Գ, Դ…), Armenian Apostolic churches
- Points to: Samtskhe-Javakheti, where ethnic Armenians were half of the population in the 2014 census (Akhalkalaki, Ninotsminda); also Tbilisi and Abkhazia, which have large Armenian communities
- Strength: weak (single source): Armenian lettering is found in several regions
- Counterexamples: Armenian churches and old houses in Tbilisi's historic districts (Avlabari); Abkhazia's Gagra, Sukhumi and Gulripshi districts; the border with Armenia is near Javakheti, so a photo may be in Armenia itself
- Sources: en.wikipedia "Armenians in Georgia", https://en.wikipedia.org/wiki/Armenians_in_Georgia

### Azerbaijani signs and mosques in the south-east
- Look for: signs in Azerbaijani (Latin letters with ə, ş, ğ, ı), mosques, carpets of the Gazakh type for sale
- Points to: Kvemo Kartli (Marneuli, Bolnisi, Gardabani, Dmanisi, Tsalka), less often Kakheti (Sagarejo), Shida Kartli and Mtskheta-Mtianeti, where most of Georgia's Azerbaijanis live
- Strength: weak (single source)
- Counterexamples: Tbilisi has an Azerbaijani community and theatre; Azerbaijan itself is across the border from Marneuli and Gardabani; Turkish text uses the same Latin letters except ə
- Sources: en.wikipedia "Azerbaijanis in Georgia", https://en.wikipedia.org/wiki/Azerbaijanis_in_Georgia

## Buildings and transport

### Svan towers
- Look for: tall, slightly tapering stone tower houses of 3–5 storeys with small openings near the top, standing next to houses, often several in one village
- Points to: Svaneti (Samegrelo-Zemo Svaneti: Mestia, Ushguli and around); about 3,500 towers stand there
- Strength: medium (single source; very distinctive, but see counterexamples)
- Counterexamples: a reconstructed Svan tower stands in the Tbilisi Open Air Museum of Ethnography; similar tower houses exist in the North Caucasus (Vainakh towers)
- Sources: en.wikipedia "Svan towers", https://en.wikipedia.org/wiki/Svan_towers

### Metro
- Look for: a metro station entrance, a metro logo, underground platforms with Georgian signs
- Points to: Tbilisi, the only metro system in Georgia (2 lines, 23 stations)
- Strength: medium (single source; strong in practice, since no other city has one)
- Counterexamples: stations in other former Soviet metros look alike (deep, decorated halls); a photo of rolling stock outside the city
- Sources: en.wikipedia "Tbilisi Metro", https://en.wikipedia.org/wiki/Tbilisi_Metro

## Climate and vegetation

### Palms and citrus: the west coast
- Look for: palm trees, citrus orchards or tea plantations in the open (not in pots)
- Points to: the Black Sea coast from Abkhazia to the Turkish border and the Colchis Lowland inland from it, with a humid subtropical climate (1,000–2,000 mm of rain a year); in the west, below about 650 m
- Strength: medium (single source) for western vs eastern Georgia
- Counterexamples: palms planted as ornaments in eastern towns; potted citrus; the same vegetation on Turkey's and Russia's Black Sea coast
- Sources: en.wikipedia "Geography of Georgia (country)", section Climate, https://en.wikipedia.org/wiki/Geography_of_Georgia_(country)

### Dry plains and semi-desert in the south-east
- Look for: open, dry grassland or semi-desert with sparse shrubs, brown hills in summer
- Points to: eastern Georgia's plains (continental, 500–800 mm rain a year), the semi-arid Iori Plateau in the south-east
- Strength: weak (single source; season matters)
- Counterexamples: any region looks brown in a dry late summer; highland meadows above the tree line; Azerbaijan's plains across the border
- Sources: en.wikipedia "Geography of Georgia (country)", section Climate, https://en.wikipedia.org/wiki/Geography_of_Georgia_(country)
