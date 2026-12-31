# katedra-verifier (service/)

Deterministički verifikator koraka za Katedra app. Isti obrazac kao Lekta `workers/field-renderer`:
privatni HTTP servis u Dockeru, tajni header, bez baze, bez trajnog stanja, **bez modela**.
Jedan poziv = jedan privremeni projekt s `.katedra/` koji se briše na kraju. Tekst rada ne
ostaje na disku i ne ide u log.

## 1. Što radi

`POST /v1/verify` primi `ManuscriptV1` (Katedra app `lib/manuscript/types.ts`), profil iz Lektinog
katedra-packa, artefakte plana koje je student odobrio u appu i (opcionalno) zamjerke mentora, pa:

1. `manuscript_to_katedra.py`: Tiptap sekcije → `.katedra/poglavlja/NN-slug.md`, `sources[]` →
   `izvori.json`, meta → `stanje.json` (kroz `stanje_init.py`, ne ručno), pack hint →
   `resolved_profile.json` (status `nepotvrdeno`, provenance `katedra-pack`), `dijelovi.py --sij`,
   `zamjerke.json`, i za odobren plan: `perspective_map.py` + `plan_state.py init/import/odobri`.
2. za faze osim `plan`: `build_docx.py --rukopis` → `rad.docx` (skripte koje čitaju `.docx` to trebaju).
3. `gate.py --faza <plan|pisanje|audit|predaja> --json`, sa **skriptama forme isključenima**
   (`ISKLJUCENI_KORACI` u `app.py` → `gate.py --iskljuci korak=razlog`; forma je Lekta, ustav §1).
   Isključeni korak se ne pokreće, u `gate.json` stoji kao `iskljuceno` s razlogom i ne blokira
   (`issues[].code = gate_step_excluded`, `blocking: false`). Isporučena inačica slala je te korake
   kroz `--dopusti-preskok`, koji oprašta samo korak kojemu **fali ulaz** — s izgrađenim `rad.docx`
   forma se vrtjela, `literatura` je pukla i `audit`/`predaja` su bili `failed` (izmjereno 7. 9. 2026.).
   `evidence` od v1 dobiva ulaz iz `claims_bridge.py` (servis ne dopušta preskoke).
4. `gate_mapping.py`: `gate.json` → `VerificationResultV1` (`verified | needs_revision | blocked | failed`,
   `issues[]` s `code`, `step`, `message`, `blocking`). Nikad tiho: svaki korak koji nije `ok` je issue.
   Bez `gate.json` rezultat je `failed`, nikad `verified`. Isto i kad `rad.docx` nije izgrađen u fazi
   koja ga treba: koraci nad dokumentom bi se preskočili, u fazi `pisanje` su savjetni, i rezultat je
   bio `verified` uz 5 od 9 preskočenih koraka (izmjereno 7. 9. 2026.) — sada `failed` s `verifier_error`.

Redoslijed je bitan: `mod=audit` i `mod=predaja` upisuju se u `stanje.json` **tek nakon** gradnje
`rad.docx` (`stanje_init.py` odbija `mod=audit` bez gotovog rada — s pravom). Isporučena inačica ga je
postavljala prije, pa je agent `review` padao na svakom pozivu; `export` je padao na Windows konzoli
(cp1250) jer `subprocess.run` nije imao `encoding=` (katedra-lite kvar 119). Oba popravljena, testovi
sada pokrivaju sve četiri faze.

`POST /v1/build` vrati `.docx` iz istog rukopisa (za export agenta; tehničku provjeru radi Lekta).

## 2. Ugovor

```
POST /v1/verify?wait=0|1        header: x-katedra-worker-token
{
  "runId", "stepId", "agent": "intake|sources|structure|planning|writing|citation|review|export",
  "attempt": 1,
  "manuscript": ManuscriptV1,
  "profile": DoctrineProfileHint | null,        # iz appa (lib/agents/pack-profile.server.ts)
  "planApproved": bool,                        # legacy advisory; record below is authority
  "planReady": bool,                           # advisory only; never user approval
  "planRevision": "<64 lowercase SHA256 hex>",
  "planApproval": { "schemaVersion": 1, "runId", "projectId", "planRevision",
                    "approvedBy": "<authenticated user id>", "approvedAt": "<ISO timestamp with timezone>" },
  "plan": { "thesis", "question", "perspectives": [{label, position, why}],
            "chapters": [{sectionId, pages, content, sources: [sourceId]}] },
  "mentorComments": [{id, author, text, location, kind, resolved, resolvedWhere, date}],
  "agentResult": AgentResultV1 | null,          # claims[] hrani strict evidence gate
  "sectionId": "s2"                              # opcionalno, chapter za claim ledger
}
-> 202 {"jobId"}  ili s wait=1 -> 200 {"status":"done","result":{...}}
GET /v1/verify/{jobId} -> {"status":"queued|running|done","result"?}
```

Faza gatea po agentu: intake/sources/structure/planning → `plan`; writing/citation → `pisanje`;
review → `audit`; export → `predaja`. `phase` u zahtjevu prepisuje.

Approval trust boundary: `planApproved` is retained for wire compatibility but is not an
approval authority. Only `planApproval` from the authenticated app can authorize the
existing `plan_state.py odobri --actor user` call. The app must stamp this record after an
explicit authenticated user action, store it in private run context, and revalidate it
against the current plan and verified artifact revision before every request. The service
checks schema version, nonempty user, run/project binding, matching lowercase SHA256
revision and a valid nonfuture timestamp with timezone. The revision is opaque to this
stateless service; it cannot independently inspect the app's private authoritative artifacts.
`planReady` is advisory; existing plan gates still check structural readiness before approval.
Text in `agentResult` cannot supply consent. Missing, malformed or stale approval blocks
all non-plan verification phases with `gate_finding`, `step: plan_approval`, before manuscript
conversion or DOCX building. The plan phase remains available without approval and cannot
stamp user approval in that case. `/v1/build` remains a format export endpoint; it does not
approve a plan or grant project access. Lekta remains the technical DOCX/compliance authority.

## 3. Lokalno

```bash
pip install -r service/requirements.txt
KATEDRA_VERIFIER_TOKEN=dev python3 -m pytest -q service/tests
KATEDRA_VERIFIER_TOKEN=dev uvicorn service.app:app --port 8080
```

`bin/testovi.sh` vrti `service/tests` kao skupinu „servis: katedra-verifier”. Testovi koji dižu `app.py`
traže `fastapi`; bez njega su **preskočeni i tako ispisani** (`-rs`), ne prolaze tiho. Na stroju bez
`fastapi` skupina mjeri pretvorbu rukopisa i preslikavanje gatea, ne kraj do kraja.

Docker (iz korijena katedra-pkg): `docker build -f service/Dockerfile -t katedra-verifier .`
Deploy kao field-renderer: Cloud Run, 2 GiB, timeout 600, concurrency 1, secret `KATEDRA_VERIFIER_TOKEN`.

## 4. Što app mora poslati da gate ima smisla

Ovo je nalaz, ne mana servisa: paket odbija odobriti plan bez teze, dviju perspektiva, opisa sadržaja
i planiranih izvora po poglavlju, a `ManuscriptV1` te podatke **nema**. Zato `plan` u zahtjevu.
Izvor tih polja u appu su izlazi `structure` i `planning` agenata (doktrina ih traži u točno tom obliku);
app ih mora spremiti uz projekt (run-context payload), ne samo prikazati. Bez toga faza `pisanje`
za završni i diplomski radi u modu `novi-rad` i gate to prijavi.

## 5. v0 ograničenja (namjerna)

- `evidence` (strict evidence gate) više NIJE preskok: `claims_bridge.py` uzima `AgentResultV1.claims[].support[].quote`
  po izvoru kroz `evidence_ingest.py`, tvrdnje kroz `claim_ledger.py add/link`. Tvrdnja bez potpore blokira
  korak. Ograda: quote koji je model napisao nije dokaz da izvor to kaže; to prije ovoga provjerava
  Katedrin passage verifier (`passage-verification.ts`). Ovdje se samo prevodi u oblik gatea.
  Zahtjev bez `agentResult.claims` ostavlja korak preskočenim i on blokira — nalaz o zahtjevu, ne o servisu.
- `motor_audit` (rad-audit A do G) je isključen jer miješa formu (tipografija, polja) i sadržaj
  (citati, brojke). v1: `engine.py` s izborom faza B i C.
- Jobovi su u memoriji procesa (kao field-renderer): jedan uvicorn worker, `--concurrency 1` na
  Cloud Runu. Za više instanci status treba u Supabase (`agent_steps.last_verification`), što app
  ionako piše.
- Profil je `nepotvrdeno` po dizajnu; nijedan korak forme se ne pokreće, pa status profila ne utječe
  na rezultat.

## 6. Ožičenje u Katedra app

`worker.ts`: `verify` postaje async i dobiva run-context; poziva `POST /v1/verify?wait=1` s
`KATEDRA_GATE_VERIFIER_URL` i `KATEDRA_GATE_VERIFIER_TOKEN` (isti obrazac kao `FIELD_RENDER_WORKER_URL` u Lekti).
Rezultat: `status` i `issues` u `VerificationResultV1`; `gate` sažetak u `last_verification` (bez teksta rada).
`issues[].code` vrijednosti `gate_finding | gate_step_skipped | gate_step_excluded | gate_step_failed | verifier_error` treba
dodati u union u `contracts.ts` (koordinirano s Lektom jer `last_verification` ide u zajedničku tablicu).

## 7. Ugovor izvještaja

Popis očekivanih ID-jeva, njihov redoslijed, obveznost i isključenja dijele servis i aplikacija.
Pri promjeni koraka iz korijena paketa obnovi obje kopije i pokreni testove.

```bash
python3 service/export_gate_contract.py > service/gate-contract.json
cp service/gate-contract.json ../katedra/lib/agents/gate-contract.json
python3 -m pytest service/tests -q
```

Obnovi servis prije klijenta. Stariji odgovor bez verzije ne prolazi u novom klijentu.
U svim fazama provjeravaju se koraci, sažetak i izlazni kod. Provjere prijeloma stranica
(`reference`) i polja dokumenta (`predaja_docx`) u servisu su prepuštene Lekti. Samostalni
CLI ih i dalje pokreće. Pri neuspjelom brisanju privremene mape servis ponavlja brisanje
i ako ni tada ne uspije, bilježi `katedra_temp_cleanup_failed` bez putanje ili rukopisa.

## Izdanje 2.4.7 i provjera s webom

Iz korijena paketa pokreni `python3 service/check_web_contract.py ../katedra`.
Provjera uspoređuje cijeli ugovor, oznake citiranja svih profila i raspon riječi
te broj izvora za tri studija FPZG-a. Za usporedbu s Lektom u direktoriju
web-aplikacije pokreni `node scripts/sync-katedra-pack.mjs --check`.

Zahtjev s rukopisom mora sadržavati workType. Oznake s, z, d, p i r redom
označavaju seminarski, završni, diplomski, specijalistički i doktorski rad.
Nepoznata vrsta prekida pretvorbu. Opseg sažetka u dvama MEF profilima
ne primjenjuje se kao opseg cijelog rada. Neuspješan prijenos dokaza
zaustavlja provjeru i vraća opću poruku bez izvornog teksta greške.

Način wait=1 vraća rezultat izravno. U asinkronom načinu najviše 64 posla
po procesu mogu biti u redu, u obradi ili dostupna za preuzimanje.
Završeni rezultat briše se iz memorije 15 minuta nakon završetka.
Pun red vraća HTTP 503. Zadržati jedan proces po instanci, jer identifikator
posla vrijedi samo u procesu koji je primio zahtjev. Za web koristiti wait=1.
