# ISTRAŽIVANJE — traženje literature i plan čitanja

> Mod 1, prije nego se napiše ijedan redak strukture. Alat je `scripts/pretraga.py`,
> stanje `.katedra/pretraga.json` i `.katedra/citanje.json`.

## Zašto postoji

Sve **nizvodno** od „imaš izvore” bilo je pokriveno: `verify_sources.py` provjerava postoje
li, `evidence_ingest.py` vadi dokaze s lokatorom, `claim_ledger.py` veže tvrdnju uz dokaz.
**Uzvodno nije postojalo ništa.** Odakle izvori dolaze, koje su baze pretražene, kojim
riječima, što je odbačeno i zašto.

Dvije posljedice:

1. Na obrani se pita **„kako ste došli do ove literature”**, a odgovora nema. Za sistematski
   pregled to nije propust nego izostanak metode.
2. Student čita redom kojim je izvore našao, a ne redom kojim mu trebaju — pa tjedan ode na
   tekst koji je trebalo preletjeti.

---

## 1. Prije prvog upita: pitanje i kriteriji

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py init \
  --pitanje "…" --razdoblje "2015.–2026." --jezici hr --jezici en \
  --ukljuci "recenzirani radovi i službene statistike" \
  --iskljuci "medijski napisi bez izvora"
```

**Kriteriji se pišu prije pretrage, ne poslije.** Kriterij smišljen nakon što se vidi što je
nađeno nije kriterij nego opravdanje. Ono što se ne dade obraniti kao kriterij, ne dade se
obraniti ni kao izostavljanje.

Minimum koji svaki rad treba: razdoblje, jezici, tip izvora koji ulazi, tip koji ne ulazi.

---

## 2. Baze — gdje se traži

| Baza | Kad |
|---|---|
| **Hrčak** | hrvatski recenzirani časopisi; prvi izbor za domaću literaturu |
| **CroRIS** | hrvatska znanstvena bibliografija; tko je što objavio, tko radi na temi |
| **Dabar** | završni i diplomski radovi hrvatskih ustanova — **i kao sadržajni i kao tehnički uzorak** (v. §6) |
| **NSK / knjižnica fakulteta** | knjige i monografije kojih nema u digitalnim bazama |
| **Scopus / Web of Science / EBSCO** | strana recenzirana literatura; pristup ide preko fakulteta |
| **Google Scholar** | **discovery, nikad izvor** — nađeni članak se citira sam, kanal se bilježi kao `discovered_via` (HARD: discovery servis nije bibliografski izvor) |
| **Eurostat / DZS / HNB / registri** | primarni podaci; kvaliteta A |

Svaki upit se bilježi, s brojem pogodaka i brojem zadržanih:

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py upit \
  --baza "Hrčak" --upit "turoperator AND oporavak" --pogodaka 34 --zadrzano 6
```

Omjer pogodaka i zadržanih je sam po sebi nalaz: 212 → 3 znači preširok upit, 6 → 6 znači
preuzak.

---

## 3. Kako se gradi upit

1. **Iz istraživačkog pitanja izvuci 3–5 pojmova**, ne rečenicu.
2. **Za svaki pojam napiši sinonime i hrvatsku i englesku inačicu.** „Javne politike” /
   „public policy”; „turoperator” / „tour operator”. Hrvatska baza na engleski upit vraća
   malo, i obratno.
3. **Kombiniraj s AND, širi s OR**, ograniči poljem (naslov, ključne riječi) kad je pogodaka
   previše.
4. **Skrati na korijen** gdje baza to podržava (`turoperat*`) — hrvatska sklonidba inače
   reže polovicu pogodaka.

---

## 4. Snowball — dva smjera

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py snowball --iz src_… --smjer unatrag --nasao 4
```

- **unatrag**: iz popisa literature nađenog rada. Vodi prema temeljnim tekstovima.
- **unaprijed**: tko taj rad citira (Scholar, Scopus). Vodi prema novijem i prema kritici.

Jedan dobar rad u snowballu vrijedi više od tri nova upita. Ako je tema uska, snowball je
često **glavni** kanal, i tada se tako i piše u metodologiji.

---

## 5. Zasićenje — kad se staje

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py zasicenje --dosegnuto da \
  --obrazlozenje "zadnja dva upita nisu dala nijedan nov izvor"
```

Staje se kad novi upiti prestanu davati nove izvore, **ne kad se dosegne `izvori_min` iz
profila.** Broj iz profila je donja granica, ne cilj. Rad koji stane na petnaestom izvoru
jer profil traži petnaest, stao je na broju, ne na temi.

---

## 6. Plan čitanja — uloga određuje koliko se čita

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py citanje src_… --uloga jezgra --status neprocitano
python3 <KATEDRA_SKILL>/scripts/pretraga.py status
```

| Uloga | Koliko se čita |
|---|---|
| `jezgra` | nosi tezu ili joj proturječi → **cijelo, s bilješkama** |
| `metoda` | uzor za dizajn ili instrument → metodološki dio |
| `potpora` | potkrjepljuje jednu tvrdnju → odjeljak koji je nosi |
| `kontekst` | smješta temu → sažetak i zaključak |
| `odbaceno` | ne ulazi u rad → **razlog je obavezan** (kriterij isključenja) |

**Uloga nije ocjena kvalitete izvora** — to je taksonomija A/B/C/D/E/X u `izvori.json`.
Uloga kaže koliko vremena izvor zaslužuje u ovom radu.

Redoslijed čitanja koji `status` predlaže: jezgra → metoda → potpora → kontekst, a unutar
toga nepročitano prije preletjenog. Izvor koji proturječi tezi čita se **prvo, ne zadnji** —
ako obara tezu, bolje je to znati prije nego što se napiše osam poglavlja.

Kad je izvor pročitan, dokazi se vade alatom, ne pamćenjem:

```bash
python3 <KATEDRA_SKILL>/scripts/evidence_ingest.py ./izvori/autor2024.pdf \
  --source-id src_… --source-verification ./.katedra/izvori.json \
  --out ./.katedra/evidence.jsonl
python3 <KATEDRA_SKILL>/scripts/pretraga.py citanje src_… --status izvuceno
```

---

## 6b. Pozicioniranje — „što je tu novo?”

Prvo pitanje komisije i rečenica koja u uvodu razlikuje rad koji zna gdje stoji od rada
koji je samo pročitao literaturu.

```bash
python3 <KATEDRA_SKILL>/scripts/pretraga.py pozicija \
  --izvor "Čavlek 1998" \
  --sto-radi "definira turoperatora i lanac vrijednosti, bez podataka o oporavku" \
  --razlika "ovaj rad testira definiciju na podacima 2019.–2024."
```

**Tri najbliža rada su minimum.** S jednim se ne vidi je li razlika u temi, u podacima ili
u pristupu.

Razlika se piše konkretno. „Noviji podaci” sama za sebe nije razlika — svaki rad ima
novije podatke od starijega. Razlika je: **drugi predmet, drugi podaci, druga metoda,
druga razina analize ili suprotan nalaz.**

Bez ovog zapisa rečenica o doprinosu piše se napamet, pred kraj, i obično ispadne „o ovoj
je temi malo pisano” — najslabija moguća tvrdnja, jer se obara jednim naslovom.

## 7. Što od ovoga ide u rad

| Kamo | Što |
|---|---|
| **Metodologija** (`references/metodologija.md` §7) | baze, razdoblje, kriteriji, snowball, zasićenje — za pregledni i sistematski rad to **jest** metoda |
| **Uvod** | jedna rečenica o dosegu literature ako je tema uska ili građa ograničena |
| **Obrana** | odgovor na „kako ste došli do literature” i na „što je tu novo” — doslovno iz `status` ispisa |
| **Ograničenja** | baze kojima nije bilo pristupa, jezici koji su izostavljeni |

Zapis pretrage nije birokracija nego **jedini oblik u kojem se postupak poslije dade
obraniti**. Bez njega je odgovor na obrani rekonstrukcija po sjećanju, a sjećanje na to
kojim se riječima tražilo prije tri mjeseca ne postoji.

---

## 8. Granice

- Alat **ne pretražuje baze umjesto tebe** i ne zna koliko je pogodaka bilo — brojeve
  upisuješ ti. Zapis je onoliko točan koliko je unos pošten.
- **Ne ocjenjuje je li izvor dobar.** Postoji li → `verify_sources.py`; koliko vrijedi →
  taksonomija A/B/C/D/E/X.
- Zasićenje je **tvoja prosudba**, ne izračun. Alat ju bilježi i traži obrazloženje.

## Ponovna provjera izvora u rukopisu

Za provjeru već napisanog teksta vidi [postupak i ulazne formate](../docs/automatska-provjera.md). Izvode i podatke za provjeru čuvaj odvojeno od tvrdnji autora.

- `scripts/source_snapshot.py` priprema lokalnu snimku dokumenta. `scripts/document_identity.py` uspoređuje bibliografske podatke. `scripts/reviewed_source.py` provjerava pripada li raniji pregled istom izvoru, izdanju i radu.
- `scripts/manuscript_audit.py` obrađuje rukopise. `scripts/passage_audit.py` traži tekst na navedenom mjestu. `scripts/local_inference.py` omogućuje procjenu lokalnim modelom, a `scripts/second_read.py` usporedbu s drugim modelom.
- `scripts/train_triage.py` iz ocjena odvojenih po radovima računa koeficijente. `scripts/semantic_triage.py` određuje što pregledati prvo. `scripts/review_report.py` izvozi rezultate u tablice.

Prije prihvaćanja tvrdnje pročitaj odlomak u izvoru i provjeri doseg zaključka. Pronađen tekst i slaganje modela sami po sebi nisu dovoljni za potvrdu tvrdnje.

### Vanjska provjera na obranjenim radovima

- `scripts/fpzg_manuscript.py` pretvara tekst javnih PDF-ova u odjeljke i bibliografske zapise. Provjeri upozorenja o granicama poglavlja i neprepoznatim zapisima prije tumačenja rezultata.
- `scripts/crossref_snapshot.py` dohvaća javne zapise prema DOI-ju. Opcija `--search-public-references` šalje naslov, autore i godinu javnih referenci Crossrefu. Koristi je samo za javne bibliografije. Izvorni rukopis ostaje neizmijenjen.
- `scripts/scholarly_edition.py` i `scripts/edition_rules.json` razdvajaju godinu akta, prvog izdanja i pretiska te provjeravaju repozitorijske naslovnice. `scripts/catalog_identity.py` povezuje dokument s odvojenim kataloškim zapisom ili OCR-om iste datoteke. Podatak o identitetu izvora nije dokaz tvrdnje.
- `scripts/retrieval_benchmark.py` uspoređuje službeni sažetak s uzorcima glavnih tekstova u skupini radova. Rang točnog rada mjeri pronalaženje dokumenta, a ne potporu pojedinoj tvrdnji.
- `scripts/hrcak_documents.py` dohvaća javne članke s Hrčka prema numeričkim poveznicama u bibliografiji. Potrebni su requests, pdfinfo i pdftotext. Provjeri rezultate i izostale zapise u mapi predmemorije.

## Dopuna popisa literature bez poveznica

Za mapu rukopisa u JSON-u pokreni iz mape katedra-lite

```bash
python scripts/literature_discovery.py rukopisi rezultat --public-cache predmemorija
```

Opcija `--public-cache` šalje bibliografska polja javnim servisima. Koristi je za javnu literaturu.
`scripts/discover_crossref.py` traži DOI po naslovu, autoru i godini.
`scripts/discover_books.py` pretražuje Open Library po naslovu i autoru te uspoređuje godine izdanja.
`scripts/discover_openalex.py` pretražuje OpenAlex i OpenAIRE po naslovu, a lokalna obrada uspoređuje autore i godine.
Kod ograničenja servisa pogledaj datoteke `*-log.json`. Nakon isteka ograničenja ponovi naredbu s istom predmemorijom i novom izlaznom mapom.

Za lokalni rad `scripts/discover_local.py --hrcak indeks.json --mods mapa-mods --out lokalno.json`
priprema javne metapodatke Hrčka (Srce) i Dabra. Izvanmrežna usporedba prima jednu ili više datoteka kataloga

```bash
python scripts/literature_discovery.py rukopisi rezultat lokalno.json predmemorija/crossref.json --baseline postojeci-registar.json
```

Koristi samo pouzdane izvoze. Izvorne rukopise i prethodne poveznice zadrži.
U `discovery.json` svaki je prijedlog vezan uz datoteku i ID izvora.
`matched` označava jedinstven prijedlog iz Crossrefa za dodatnu provjeru.
`ambiguous` i `review` zahtijevaju pregled, `incomplete` dopunu zapisa, a `not_found`
znači da nema prihvatljivog kandidata u učitanim rezultatima. Provjeri je li dohvat dovršen.
`registry.json` čuva metapodatke odgovora Crossrefa. Poveznica sama ne potvrđuje sadržaj tvrdnje.

### Provjera izdanja i otvorenih tekstova

`scripts/corroborate_doi.py` provjerava DOI-je dobivene iz dodatnih kataloga prema Crossrefu. Za različite zapise s istim identifikatorom ponovno koristi spremljeni odgovor. Ako se poklapaju časopis, svezak i raspon stranica, `issueEvidence` pomaže pri korekciji autora ili naslova. Ne razrješava nesklad automatski.

`scripts/catalog_links.py` povezuje samo jedinstven zapis iz lokalnog izvoza OpenAlexa ili OpenAIRE-a s odgovarajućim naslovom, autorima i godinom. URL kataloga služi pregledu. `scripts/oa_documents.py` pretražuje otvorene tekstove prema DOI-ju, a `scripts/public_pdfs.py` zasebno provjerava HTTPS poveznice na prethodno odobrenim domenama. Za javne bibliografije primjer pokretanja iz mape katedra-lite

```bash
python scripts/catalog_links.py rezultat/discovery.json predmemorija rezultat/catalog-links.json
python scripts/oa_documents.py --manuscripts rukopisi --discovery rezultat/discovery.json --crossref rezultat/registry.json --crossref predmemorija/crossref.json --out otvoreno
python scripts/public_pdfs.py rukopisi izravno pdf-domene.txt --article-hosts clanci-domene.txt --skip dokumenti.json
```

Svaka lista domena sadrži točna imena domaćina odvojena novim redom. Mapa izravno mora biti nova. Za lokalnu reprizu druge naredbe dodaj `--offline`. Uspjeh preuzimanja ne potvrđuje potpunost članka, bibliografski identitet ni tvrdnju. U tablici tragovi-bez-lokatora.csv prikazani su kandidati za ručni pregled bez izvornog lokatora. Ne ubrajaju se u povezane ulomke.

Za knjige `scripts/book_editions.py rezultat/discovery.json predmemorija/book-cache` dohvaća javne zapise o izdanjima Open Libraryja. Uz `scripts/catalog_links.py` navedi `--editions predmemorija/book-cache/editions.json --manuscripts rukopisi`. Prijedlog zahtijeva istovjetan naslov, puna imena autora, godinu, nakladnika, potpun popis izdanja i samo jedno podudarno izdanje. Kataloški zapis ostaje izvan potvrđenih izvora.

Za ponovljeno mjerenje dodaj naredbi `scripts/review_report.py` opciju `--compare rezultat/discovery.json prije/audit.json prije/discovery.json`. Datoteka ponovna-provjera.csv prikazuje ranije nepovezane zapise s kandidatima. Promjena autora, godine, naslova ili ključeva prekida usporedbu.

Opcija `--candidate-documents otvoreno/oa-docs.json` uz `--compare` proizvodi zaseban izvještaj o PDF-ovima koji nisu dobili potvrđenu poveznicu. Njihovi ulomci ne ulaze u semantičku analizu. Ako se uz isti odlomak pojavljuju različiti radovi iste godine, odabir rečenice provjerava i ime autora. Trag s više mogućih zapisa istog autora i godine ostaje za ručni pregled.

### Hrvatski katalozi i ispravci prije pisanja

`scripts/discover_croatian.py` uspoređuje Hrčak i Dabar te provjerava naslov, donositelja, broj i godinu službene objave u Narodnim novinama. U javnom načinu pretražuje službene stranice i dohvaća javne tekstove. Lokalni primjer koristi izvezene metapodatke i već prikupljene dokumente.

```bash
python scripts/discover_croatian.py --manuscripts rukopisi --out hrvatska --hrcak-index indeks.json --mods mapa-mods --local lokalno.json --snapshots dokumenti.json --offline
python scripts/reconcile_references.py rukopisi rezultat/discovery.json rezultat/registry.json popravci.json
python scripts/corroborate_catalogs.py popravci.json adrese.json predmemorija/openalex.json predmemorija/openaire.json predmemorija/crossref.json
```

U hr-conflicts.json provjeri upućuje li poveznica na pravi akt. Novela i izvorni zakon imaju zasebne identifikatore. `scripts/reconcile_references.py` uspoređuje izvorni zapis s jedinstvenim časopisom, sveskom i stranicama u registru. `scripts/corroborate_catalogs.py` daje samo adresu kataloga nakon usporedbe metapodataka. Za provjeru izdanja knjiga upotrijebi `scripts/book_editions.py popravci.json predmemorija/book-cache --catalog predmemorija/books.json --out izdanja.json`.

### Skenirane stranice

Za lokalni OCR postavi KATEDRA_OCR=1. Modul `scan_ocr.py` koristi pdfinfo, pdftoppm
i Tesseract s jezicima hrv+eng. Postavi TESSDATA_PREFIX na mapu koja sadrži obje
jezične datoteke. Za drugi prolaz na tankom naslovu koristi se Pillow. Izvornik
ostaje neizmijenjen. Ugrađeni tekst ima prednost na svakoj stranici.
`source_snapshot.py` pohranjuje broj fizičke stranice, pouzdanost i hash prihvaćenog
teksta u objektu ocr. Rezultat ispod 78 ili s manje od 60 slova ostaje za provjeru.
Nakon najviše 30 praznih stranica ili 150 sekundi pregledaj skipped i pages.
Alternativno zaglavlje služi samo pronalaženju naslova. Ne citiraj ga kao tijelo
članka. Usporedi brojke, vlastita imena i doslovne citate sa slikom stranice.
Za ponovnu provjeru evidencije treba upotrijebiti iste modele i postavke kao pri uvozu.

### Dodatna pretraga literature

Za javnu knjižničnu pretragu koristi [pretragu NSK](nsk-library.md) i
`scripts/discover_nsk.py`. Razlikuj kataloški zapis, digitalni primjerak i dokaz
pojedinačne tvrdnje. Oznaka nepotpunog upita znači da popis nije iscrpan.

```bash
python scripts/reference_resolution.py ciljevi.json registar.json knjige.json izdanja.json prijedlozi.json
python scripts/hrcak_credit.py --candidates hrvatska/hr.json --documents hrvatska/hr-docs.json --out provjereni-autori.json
```

Prva skripta izvozi provjerljive prijedloge za DOI ili izdanje knjige. Druga
uspoređuje naslov i redoslijed potpisa na prvoj stranici PDF-a s metapodacima
Hrčka. Radi nad izvornim snimkama i čuva hash, URL i doslovne potpise. U slučaju
nesklada prezimena, godine, autorstva ili izdanja treba zadržati izvorni navod
u evidenciji do završetka pregleda.

Za provjeru parafraze paraphrase_review.py uspoređuje uzročnost, doseg,
sigurnost, negaciju i smjer promjene na hrvatskom i engleskom. Ako je uključeno
lokalno zaključivanje, do četiri rečenice provjeravaju se zasebno na istom
ulomku. Dulje tvrdnje i djelomična potpora traže čitanje izvornika.
Slične riječi same po sebi nisu dovoljne za preporuku. Oznake su upozorenja
za pregled i mogu biti pogrešne, osobito kad ulomak sadrži više tema.

Za proširenje pretrage javnih tekstova koristi scripts/open_fulltext.py s
--manuscripts, --out, --targets i --skip. Kao dopunu možeš navesti
--candidates za prethodno prikupljene adrese i --hrcak-index za DOI-jeve
domaćih časopisa. OpenAIRE mora označiti otvorenu kopiju na razini
konkretnog zapisa. Uvezi docs.json kroz --open-docs u provjera-potpora.mjs.
Na naslovnicama AEI i CEPAL provjeri i autora, godinu i izdanje. Sirovi
tekst i prijelomi stranica ostaju sačuvani. Kad nema dostupnog teksta ili
je više mogućih zapisa, pogledaj lookup.json i ostavi navod otvoren.
Za ponavljanje iz lokalne pohrane koristi --offline.
