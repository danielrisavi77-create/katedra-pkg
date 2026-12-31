# Provjera izvora i potpora u lokalnom načinu rada

Skripta spaja izdvajanje teksta u katedra-pkg s Katedrinim prepoznavanjem citata, registrom Crossref i provjerom Narodnih novina. Evaluacija ne koristi sadržaj rukopisa za preuzimanje adresa. Koristi samo lokalne dokumente koje je odabrao operater. Rukopis i njegovi navodi ne smiju biti izvor manifesta, putanje izvršnih datoteka ni rezultata provjere.

## Ulaz i pokretanje

U nastavku su katedra i katedra-pkg susjedne mape. Potrebni su Node s instaliranim ovisnostima projekta, Python 3.11+ i Poppler. Manifest je objekt čiji su ključevi točne vrijednosti urlOrDoi iz rukopisa. Svaki zapis ima file (putanja unutar mape manifesta), status 200, kind PDF ili HTML, checkedAt u ISO formatu, sha256 izvornih bajtova i url preuzetog dokumenta kada se adresa razlikuje od DOI-ja. Otisak otkriva promjene u odnosu na manifest. Sam otisak ne jamči vjerodostojnost izdavača.

    python katedra-pkg/katedra-lite/scripts/source_snapshot.py manifest.json docs.json
    node katedra/scripts/evals/provjera-potpora.mjs --manuscripts rukopisi --documents docs.json --crossref crossref.json --narodne-novine propisi.json --out provjera.json
    python katedra-pkg/katedra-lite/scripts/review_report.py provjera.json rukopisi pregled

Za pokretanje bez registra izostavi odgovarajući argument. Izlazna datoteka mora biti nova. Ulazni rukopisi su JSON iz evaluacije obranjenih radova s poljima sources i sections, a svaka sekcija sadrži role i text. Mapa rukopisa smije sadržavati samo tražene ulaze. Za usporedbu s izvornicima dodaj --documents i skripti scripts/evals/obranjeni.mjs. Za izdvojenu provjeru kroz Python upotrijebi verify_sources.py --trusted-documents docs.json rukopis.json.

## Neobvezna lokalna procjena

Za rangiranje rečenica i klasifikaciju dodaj argumente --python /put/do/venv/bin/python --retriever /put/do/e5 --model /put/do/nli. Mape modela lokalno sadrže config.json, tokenizer.json i datoteku onnx/model_quantized.onnx spremljenu kao model_quantized.onnx. Modeli se ne preuzimaju tijekom izvršavanja. Za ponavljanje koriste se sljedeće inačice.

- Xenova/multilingual-e5-small, revizija 761b726dd34fb83930e26aab4e9ac3899aa1fa78
- MoritzLaurer/mDeBERTa-v3-base-mnli-xnli, revizija 8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c
- Python 3.12 s numpy 2.3.5, tokenizers 0.21.4 i onnxruntime 1.32.0

## Tumačenje

Svaka poveznica odlomka i izvora provjerava se zasebno. Lokalni model rangira ograničen izbor rečenica u dosegu lokatora. Kod opisnog lokatora bez točnog podudaranja dodatni searchLead služi isključivo pretrazi. To se ne upisuje u potporu. NLI uspoređuje izdvojenu rečenicu ili skup rečenica s pronađenom građom. Najveći rezultat ispod 0,80 dobiva oznaku uncertain. Prag je radna postavka za razvrstavanje i nije kalibriran na hrvatskim radovima. Neutralno može značiti da nedostaje kontekst, da ulomak govori o drugoj temi ili da model ne prepoznaje odnos između jezika. Posebno treba provjeriti tablice, pravne iznimke, višestruke izvore, prijevode i nejasne oznake izdanja.

U JSON-u registryVerified označava početni nalaz registra, verified rezultat Katedrine lokalne evaluacije i packageIdentity zaseban test dokumenta. agreed zahtijeva potvrdu iz oba sustava za dodatne dokumente i ne zamjenjuje postojeću potvrdu iz registra kad nema izravnog sukoba. Verzije kojima nedostaje DOI pregledaj zasebno čak i kad registrirani zapis prolazi. Broj uspješnih provjera nije ocjena rada. Datoteke sadrže privatni tekst i ulomke izvora. Nemoj ih slati u zapisnike ili javne repozitorije.

Lokalne procjene uvijek ostaju izvan produkcijskog odobrenja. Za neovisnu semantičku potvrdu koristi zasebno konfigurirani verifikator u radniku Katedre, uključujući naplatu i provjeru svakog navoda. Ne prenosi postojeće odluke nakon izmjene teksta, lokatora ili izdanja.

## Usporedba dvaju modela

Drugi lokalni model može ocijeniti iste izvatke i tvrdnje bez ponovnog traženja lokatora. U pilotu je drugi model xavierbarbier/xlm-roberta-large-xnli, revizija 38fda542725bea9ea444e3fa7872508db237a495. Drugi prolaz provjerava otisak izvatka i odbija izmijenjeni citat. Tablica moguca-proturjecja.csv izdvaja sve parove za koje barem jedan model naznačuje proturječje. To su prioriteti za čitanje, bez zaključka da je pronađena pogreška. Zbrojevi po klasama u pregled.csv odnose se na prvi model.

    python katedra-pkg/katedra-lite/scripts/second_read.py provjera.json /put/do/xlm dvije-procjene.json
    python katedra-pkg/katedra-lite/scripts/review_report.py dvije-procjene.json rukopisi pregled

## Prethodni nalazi i usmjeravanje pregleda

Skripta provjera-potpora.mjs podržava tri dodatna argumenta. Argument --second-model navodi lokalnu mapu drugog modela, --profile navodi JSON s koeficijentima (primjer u katedra-lite/evals/semantic), a --receipts zasebnu pouzdanu datoteku dokumentiranih pregleda. Svaki je neobvezan. Izlaz sadrži zasebne rezultate reviewedEvidence i triage. Ni jedan ne upisuje potvrdu za produkciju.

Pregledi su niz objekata. Svaki ima work (naziv rukopisa bez nastavka .json), id, documentUrl, sha256, textSha256, sourceHash, anchors (2 do 5 različitih doslovnih izvadaka, od 8 do 380 znakova), locator, note, fields s logičkim vrijednostima title, author i year te status confirmed, partial ili conflict. Izračun otiska bibliografije definiran je u reviewed_source.py. Otisci su zabilježeni pri pregledu i ne smiju se ponovno izračunavati iz promijenjenih izvora radi prihvaćanja stare odluke. Rad i snimku dokumenta utvrđuje pozivatelj. Potvrda vrijedi samo za podudarni sadržaj i ne dokazuje tko ju je izradio. Datoteka se preuzima iz pouzdanog radnog okruženja, nikad iz uvezenog rukopisa.

Ako se dva validatora ne slože, nalaz ostaje nevaljan. U tablici provjere-zapisa.csv rezultat ranijeg pregleda je odvojen od automatske potvrde registra i dokumenta. U semantika.csv nalaze se preporuke za čitanje, uključujući odlomke bez citata. Upozorenja nijednog pojedinačnog modela ne služe automatskom odbijanju. Tablica moguca-proturjecja.csv zadržava sve pojedinačne signale zbog usporedbe modela.

## Ponovna provjera javnih PDF-ova

Iz mape katedra-lite pokreni uvoz u zasebnu mapu. Za skenirane dokumente bez teksta potreban je prethodni OCR. Izvorni PDF ostaje netaknut.

    python scripts/fpzg_manuscript.py izvornici rukopisi
    python scripts/crossref_snapshot.py rukopisi registar
    python scripts/hrcak_documents.py rukopisi clanci --pdf-dir izvornici

Crossref dobiva samo izričite DOI oznake osim pri zasebno uključenoj pretrazi javnih referenci. Za mrežno preuzimanje s Hrčka potrebni su requests, pdfinfo i pdftotext. Provjeri mape registar/linked i clanci/held-docs.json prije lokalne provjere. Ako stranica članka vodi na PDF druge adrese, pronalazak ulomka ne potvrđuje automatski identitet bibliografskog zapisa. U izvještaju pokrivenost.csv ostaju i izvori bez adrese.

Za zasebnu provjeru pronalaženja dokumenata koristi službeni popis JSON s poljima id i abstract. Naziv svakoga rukopisa mora odgovarati id-u s nastavkom .json. Pokus uspoređuje prvih 100 riječi svakog službenog sažetka s deset ravnomjerno raspoređenih uzoraka glavnog teksta svakog rada. Prosjek triju najvećih sličnosti određuje rang rada.

    python scripts/retrieval_benchmark.py zapisi.json rukopisi lokalni-e5 rangovi.json

Ovaj test nema pristup izvornim odlukama agenata. Pogodak rada ne dokazuje vjerodostojnost njegovih navoda.
