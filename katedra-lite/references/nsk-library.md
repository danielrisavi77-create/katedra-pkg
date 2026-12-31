# Pretraživanje javnog kataloga NSK

Skripta `scripts/discover_nsk.py` šalje naslove i, kod kratkih naslova, ime autora u javni [SRU servis NSK](https://katalog.nsk.hr/view/sru/385BUKINET_ZANSK). Namijenjena je objavljenim bibliografijama. Rukopis, identifikatori radova, bilješke i privatni dokumenti ne šalju se servisu.

Pretražuje se baza NSK `385BUKINET_ZANSK`. [NSK zasebno navodi skupni katalog](https://nsk.hr/katalog-i-izvori-za-pretrazivanje/) `385BUKINET_NETWORK:VU1_UNION`. Pokrivenost drugih knjižnica time nije potvrđena.

Ulaz `ciljevi.json` je niz referenci. U `original` prenesi izvorna polja bez uređivanja. `work` mora odgovarati nazivu datoteke rukopisa. `oldId` služi za praćenje prenumeriranih referenci.

```json
[
  {
    "work": "rad.json",
    "id": "src-1",
    "oldId": "src-1",
    "original": {
      "title": "Osnove analize javnih politika",
      "authors": "Grdešić, Ivan",
      "year": "2006",
      "venue": "Zagreb: Fakultet političkih znanosti."
    }
  }
]
```

```bash
python scripts/discover_nsk.py ciljevi.json rezultati
python scripts/discover_nsk.py ciljevi.json rezultati --offline
python -m pytest -q scripts/tests/test_discover_nsk.py
```

Pokreni jedan proces po predmemoriji. Između zahtjeva je razmak od najmanje deset sekundi. Kod zabrane, previše zahtjeva ili privremene nedostupnosti (403, 429, 503) daljnji dohvat prestaje. Za odgovore s dijagnostikom složenog upita skripta pokušava jednostavniji upit po naslovu. U načinu `--offline` čita samo spremljene odgovore i kontrolira njihove SHA-256 sažetke.

- `library-cache/` sadrži izvorne MARCXML odgovore i dnevnik zahtjeva.
- `library-log.json` razlikuje uspješno pretraživanje bez rezultata od dijagnostike, nepotpunog odgovora, izmijenjene predmemorije i nedostupnog upita.
- `library.json` sadrži kandidate za pregled. Skripta čita broj zapisa iz 001, autore iz 100/110 i 700/710, naslov i potpis iz 245, podatke o izdanju iz 250, nakladnika iz 260/264 i časopis iz 773. Uspoređuje godine s kodiranim podatkom 008. Zadržava samo ISBN-ove s valjanom kontrolnom znamenkom.

Podudarnost naslova služi pronalaženju kandidata. Prije uporabe provjeri sve autore i izdanje. Knjižnični zapis ne dokazuje sadržaj knjige ili članka. Pretražuje se najviše 50 zapisa po upitu, stoga izostanak rezultata ne dokazuje da izvor ne postoji.

Datoteka `library-review.json` sadrži odvojene poveznice za pretragu po naslovu
u skupnom katalogu BukiNet. To su upiti za ručni pregled, bez zaključka o
postojanju zapisa. U polje izvora smije ući samo adresa pojedinačnog zapisa.
