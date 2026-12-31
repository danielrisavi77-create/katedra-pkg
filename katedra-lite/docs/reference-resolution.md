# Dodatna provjera bibliografskih zapisa

Iz mape `katedra-lite` pokreni izvanmrežnu obradu.

```bash
python3 scripts/reference_resolution.py target.json registry.json books.json editions.json resolved.json
```

Ulaz `target.json` je niz zapisa s poljima `work` (naziv JSON datoteke), `id` i `original` (izvorni `authors`, `year`, `title`, `venue`). Opcionalni `oldId` služi pretraživanju starijeg kataloga nakon prenumeriranja. Preostala tri ulaza su operaterov registar Crossrefa, rezultati `discover_books.py` i snimke `book_editions.py`.

Rezultat sadrži samo prijedloge za neovisnu provjeru u Katedri uz `--resolutions resolved.json --crossref registry.json`. Skripta ne mijenja rukopis. Prijedlog za knjigu može sadržavati više kataloških zapisa istoga izdanja samo uz zajednički ISBN s valjanom kontrolnom znamenkom i dokaz koji izdvaja jedan zapis. Jednako uvjerljivi zapisi ostaju za ručnu provjeru. Kod uredničkih knjiga uz imena urednika ostaje oznaka `(ur.)`. Prijedlozi ne dokazuju da izvor podupire pojedinu tvrdnju.
