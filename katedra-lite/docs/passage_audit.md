# Lokalna provjera odlomka i lokatora

Funkcija `audit_passage(text, source, document)` u `scripts/passage_audit.py` prima jedan odlomak i jedan par bibliografskog zapisa i lokalnog dokumenta. U JSON-u su `source` polja rukopisa (`id`, `authors`, `year`, `title`), a `document` sadrži `url`, `title`, `text`, `sha256`, `metadata` i `pages`. Pozivatelj odgovara za povezivanje zapisa s dokumentom, dohvat i provjeru identiteta. Alat ne otvara URL-ove i prenosi dostavljeni sažetak SHA-256 bez ponovnog izračuna.

Naredba čita jedan JSON objekt ili niz objekata, iz datoteke ili standardnog ulaza. Rezultat piše kao JSON. Primjer iz direktorija `katedra-lite` slijedi u nastavku.

```sh
python3 scripts/passage_audit.py <<'JSON'
{
  "text": "Upisano je 28 osoba (Novak, 2021, PDF 2).",
  "source": {"id":"src-1", "authors":"Novak, Ana", "year":"2021", "title":"Primjer"},
  "document": {
    "url":"https://example.org", "title":"Primjer", "sha256":"",
    "text":"Naslovnica\nUpisano je 26 osoba.", "metadata":{},
    "pages":["Naslovnica", "Upisano je 26 osoba."]
  }
}
JSON
```

U primjeru `missing_numbers` sadrži `"28"`, a `physical_pages` sadrži `2`. Izostanak broja može značiti pogrešku, račun izveden iz podataka ili pripadnost drugom izvoru u istom odlomku.

| Status | Postupak |
|---|---|
| `located` | Pronađen je ulomak bez dodatnog signala. Provjeriti stvarno značenje i opseg tvrdnje. |
| `review` | Postoji kandidat uz dodatne razloge za pregled u `reasons`. |
| `unresolved` | Nema uporabljivog ulomka. Provjeriti izvor, izdanje, lokator i strojno čitljiv tekst. |

`semantic_verified` uvijek je `false`. Status nije odobrenje citata niti zamjena za evidenciju dokaza. `raw_excerpt` je najviše 580 znakova jednog neprekinutog ulomka. `excerpt` sažima bjeline istog ulomka. Brojke se traže u svim pronađenim dijelovima pa za provjeru cijelog navoda treba pregledati i okolni tekst.

- Polje `pages` prati fizički poredak od prve stranice PDF-a, uključujući sve naslovnice. Za HTML se predaje prazan niz. Lokator `PDF 2` označuje drugu fizičku stranicu. Za `str. 2` ili `2021: 2` prihvaćaju se izričite oznake u `metadata.page_labels` iste duljine kao `pages` ili dosljedni rubni brojevi na najmanje tri stranice. Fizički redni broj ne popunjava nepoznatu otisnutu oznaku.
- Zakonski članak traži se od naslova do idućeg naslova. Ponovljeni brojevi članaka mogu pripadati različitim protokolima. Stavak, točka i odnos novele prema osnovnom propisu zahtijevaju čitanje teksta. Zagrade u HTML-u, nazivi odjeljaka i naslovi tablica služe samo za predlaganje mjesta pregleda.
- Pri više navoda svaki izvor treba pozvati zasebno. Provjera brojki uključuje cijeli odlomak. Decimalni zarez i točka tretiraju se jednako, a razmaci između skupina od tri znamenke kao grupiranje tisućica. Nema pretvorbe mjernih jedinica, razumijevanja brojeva napisanih riječima ni izvođenja računa.
- Izrazi uzročnosti, učestalosti, općenitosti, jačine zaključka i moguće razlike u negaciji služe za ručnu provjeru. Algoritam ne razumije kontekst negacije, prijevode i sročnost. Veliko podudaranje teksta ne dokazuje da zaključak slijedi iz izvora.

Za zasebno rangiranje može se predati prazan popis preko argumenta `candidates`, primjerice `audit_passage(text, source, document, candidates=ulomci)`. Funkcija zadržava postojeće elemente i dodaje pronađene odsječke prije odabira kratkoga ulomka. Odsječci različitih lokatora mogu se preklapati pa ih treba provjeriti prema dokumentu prije uporabe u citatu.

Ako se na rubu pojavljuje tehničko podnožje, provjerava se i susjedni redak. U bočnoj margini potrebna je serija od pet stranica. Pojedinačni prekid između dvaju potvrđenih nizova s jednakim pomakom označuje se s `bracketed_page_gap` i uvijek zahtijeva pregled. Skripta ne proširuje niz izvan njegovih poznatih krajeva. Izričite oznake iz metapodataka imaju prednost.

Za HTML se koriste i doslovne oznake sažetka, brojevi odjeljaka i izdvojeni prozni blokovi uz odrednice poput uvoda. Te su veze slabije od nedvosmislene oznake članka i nose oznaku `secondary_anchor`. Isti brojevi članaka u praznom navigacijskom popisu i u tijelu propisa mogu se razlučiti jedino kad iza prve oznake nema sadržaja. Ako preostanu dva različita teksta istoga članka, potrebna je dodatna identifikacija poglavlja ili protokola.
