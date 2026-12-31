# katedra-pkg

Jedan repo za cijeli paket alata za akademske radove. Skillovi u Cowork/claude.ai
nose samo tanki `SKILL.md` (router); sve što ima datoteke — skripte, reference,
profili fakulteta, sateliti — živi ovdje i dohvaća se jednim `git pull`.

```
katedra/            meta-skill za UČENJE (kvar → pravilo/zakrpa); ne kopilot
katedra-lite/       kopilot za radove (7 modova, .katedra/ stanje, gate, napredak)
rad-audit/          motor audita A–G (zove ga katedra-lite engine.py)
rad-docx/           motor izrade .docx-a iz rukopisa
fpzg-diplomski/     kućni stil FPZG-a (satelit rad-docx-a)
replikacija-pspp/   neovisna provjera brojki u PSPP-u
rad-orchestrator/   Workflow skripta: plan → pisanje → audit → predaja
bin/env.sh          izvozi KATEDRA_SKILL i <SLUG>_HOME za jedan bash poziv
bin/sync.sh         clone/pull (idempotentno, --ff-only)
VERSION             verzija paketa (semver); skillovi je ispisuju u §0
```

## Instalacija u sesiji

Git autentikaciju postavi preko upravitelja vjerodajnica ili SSH ključa.
Za čitanje privatnog repozitorija dovoljan je pristup `Contents: read`.
Ako mreža nije dostupna, koristi priloženi paket ili postojeću lokalnu kopiju.

```bash
export KATEDRA_PKG_URL="https://github.com/danielrisavi77-create/katedra-pkg.git"
if [ -d ~/.katedra-pkg/.git ]; then
  bash ~/.katedra-pkg/bin/sync.sh
else
  git clone -q --depth 1 "$KATEDRA_PKG_URL" ~/.katedra-pkg
fi
. ~/.katedra-pkg/bin/env.sh
```

U svakoj novoj ljusci učitaj `. ~/.katedra-pkg/bin/env.sh` prije poziva skripti.
Vjerodajnice nikada ne upisuj u URL, karticu skilla, naredbu ni dnevnik. Ako je stari
token tako spremljen, opozovi ga, ukloni iz kartice i postavi čistu adresu naredbom
`git -C ~/.katedra-pkg remote set-url origin https://github.com/danielrisavi77-create/katedra-pkg.git`.

## Prva objava iz lokalnog bundlea

Za vlastiti privatni repozitorij zamijeni `<user>` imenom računa. Nakon kloniranja
Git kao adresu origin već ima lokalni bundle.

```bash
git clone katedra-pkg.bundle katedra-pkg && cd katedra-pkg
git remote set-url origin 'git@github.com:<user>/katedra-pkg.git'
git push -u origin main
```

## Mjerenje usmjeravanja

`python3 katedra-lite/scripts/tests/test_trigger.py` provjerava način mjerenja bez modela.
Za mjerenje na instaliranoj kartici koristi ovlašteni Claude CLI i izdvojenu radnu mapu.
Ovaj primjer koristi karticu instaliranu u repozitoriju.

```bash
python3 katedra-lite/evals/pokreni_trigger.py --ponavljanja 3 --radnika 3 \
  --kartica .claude/skills/katedra-lite/SKILL.md --izlaz /tmp/trigger.json
```

Izvještaj bilježi sažetak kartice i skupa pitanja, opažene modele te odvojene brojeve
propuštenih i pogrešnih aktivacija. Stari rezultat za 24 upita ostaje povijesni zapis.

## Verzioniranje

`VERSION` je jedina istina. Svaka promjena koja mijenja ponašanje skripte diže patch;
novo pravilo u SKILL.md diže minor. `docs/PROMJENE.md` unutar `katedra-lite/` ostaje
povijest po nalazu.

## Odnos prema synced skillovima

SKILL.md u Cowork skillu je router i ostaje tanak. Kad repo nije dostupan, skill pada
na synced kopiju (`/root/.claude/skills/synced/*/katedra-lite`) i to kaže — pravilo 8.
Skripte u synced kopiji tada mogu biti starije od SKILL.md-a; pravila koja spominju
skriptu koje nema izgovaraju se, ne izmišljaju.
