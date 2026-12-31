# Javno dostupni tekstovi za provjeru navoda

Pokretanje iz korijena paketa Katedra Lite

```sh
python scripts/open_fulltext.py --manuscripts linked --skip baseline.json \
  --targets target.json --candidates resolved.json --hrcak-index hrcak-index.json.gz --out full
```

Obvezni su samo direktorij rukopisa i izlazni direktorij. Za rad bez mreže dodaj `--offline`. Zadrži `full/cache` uz rezultate ako želiš ponoviti provjeru sa sačuvanim odgovorima. `--skip` čita ranije provjerene dokumente po poveznici i izbjegava njihovu zamjenu.

`--targets` je JSON niz objekata s poljima `work` (ime datoteke zajedno s nastavkom) i `id` (oznaka izvora). Za nepovezane izvore iz tog popisa mrežna pretraga šalje normalizirane naslove OpenAIRE-u. `--candidates` po potrebi čita dodatne kandidate s poljima `work`, `id`, `title`, `url` i neobveznim DOI-jem. Može se zadati više puta. Ciljani prijedlog može ostati u rezultatima bez prihvaćanja u radu. `--hrcak-index` omogućuje još jednu provjeru članka preko DOI-ja u lokalnom indeksu Hrčka.

Za identifikatore DOI provjerava se oznaka otvorenosti pojedinačne kopije u OpenAIRE-u ili izravna poveznica na dokument s Hrčka. Za ostale izvore provjeravaju se isključivo javne HTTPS adrese s popisa dopuštenih domena. Program odbija preusmjeravanja, prekida pristup poslužitelju kod ograničenja pristupa i ne upotrebljava prijavu ni kolačiće. PDF se čita pomoću alata Poppler. HTML se provjerava prema naslovu, opsegu i znakovima ograničenja pristupa. Provjera opsega ne jamči cjelovitost članka ili odsutnost navigacijskog teksta.

- `full/docs.json` sadrži izdvojene dokumente, izvorne adrese, sažetke SHA-256 i vezu s naslovom. U Katedri koristi `--open-docs full/docs.json` za dodatnu provjeru aktivnog naslova, adrese, stranica i sažetaka. Format je kompatibilan i s `--pdf-docs`.
- `full/lookup.json` daje ishod po izvoru i pregled pokušaja.
- `full/target-candidates.json` čuva rezultate ciljane pretrage. Izvor se ne dodaje u rukopis automatski.

Sažetak otkriva izmjenu podataka unutar provjerenog lokalnog postupka. Nije digitalni potpis. Upotrebljavaj samo izlaz iz pouzdanog direktorija. Pronađeni tekst tek treba provjeriti prema bibliografskim podacima, izdanju i konkretnoj tvrdnji.
