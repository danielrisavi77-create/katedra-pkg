# Katalog kvarova — `rad-audit`

Vlastiti katalog motora. Numeracija teče od 1 i neovisna je o katalozima
`rad-docx` (1–23) i `katedra-lite` (24–…). Referenca na kvar uvijek nosi vlasnika:
„rad-audit 1", ne samo „kvar 1".

Format unosa: `katedra/references/kvar.md`.

---

## 1. Domena se detektira zbrajanjem podnizova, pa rad iz medijskih studija ispadne čelična konstrukcija

`domains.detect_domain()` bodovao je svaki paket s `tl.count(k)` za korijene iz rječnika
domene. `count` traži slobodan podniz, bez granice riječi, a rječnik `celik` sadrži korijene
koji su u hrvatskom obične riječi: `stup`, `okvir`, `temelj`, `profil`.

Na diplomskom radu iz medijskih studija (moralne panike oko koncerata, 13 203 riječi) to je
dalo **83 boda za „celik"** i klasifikaciju `čelične konstrukcije / građevinarstvo`. Razlaganje
po ključnoj riječi pokazuje da **nijedan pogodak nije bio pojam iz struke**:

```
stup     30×   dostupan, dostupna, dostupnost, nastup, nastupa
okvir    38×   teorijski okvir, analitički okvir, uokvirivanje
temelj   13×   temelji se, temeljna
profil    2×   profilima (korisnički profil na mreži)
```

Posljedica nije kozmetička. Faza C nastavlja s rječnikom te domene, pa je „Vrijednosti po
jedinici" ostalo prazno, „Kandidati za sukob" vratilo **„nema"**, a ručni podsjetnik na kraju
faze glasio je „površina = Σ(a×b)?" i „broj stupova/greda vs broj okvira?" — nad radom o
glazbi. Stvarni brojčani sukob u tom radu (isti podatak jednom kao **„oko četrdeset pet
zemalja"**, drugi put kao **„iz oko 4 zemalja"**) prošao je neopaženo.

Dva su uzroka i oba su popravljena u `scripts/domains/__init__.py`:

1. **nema granice riječi** — korijeni se sad traže na početku riječi (`(?<!\w)` + korijen),
   čime „nastup" i „dostupan" prestaju biti stupovi. Na istom radu 83 → 38 bodova.
2. **golo zbrajanje nije dokaz struke** — na dovoljno dugom tekstu dvije česte riječi
   prijeđu svaki fiksni prag. Domena se sad prihvaća samo ako uz `min_score` ima i jedan od
   dva dokaza: **≥ 5 različitih** ključnih riječi (`MIN_RAZLICITIH`) ili **≥ 1 domensku
   oznaku** iz `claim_patterns` (IPE 300, S235, RAL 9006, IP44, HTTP 404…). Rad iz medijskih
   studija ima 4 različite i 0 oznaka → `generic`, što je točan odgovor.

`detect_domain_detail()` uz odluku vraća i razlog, pa `numbers_inventory.py` ispisuje
`↳ 'celik' ima 38 bodova, ali samo 4 različitih ključnih riječi (traži se 5) i 0 domenskih
oznaka`. Kriva detekcija je time barem vidljiva, a ne tiha.

Fixtures u `katedra/assets/`: `domena_celik.docx` (stvarni inženjerski rječnik — i prije i
poslije daje `celik`, bez regresije) i `domena_drustvene.docx` (`celik` prije → `generic`
poslije).

## 2. Ključ `Prezime, I. (GODINA)` ne poznaje izvor bez osobnog autora, pa medij i institucija ispadnu citat bez reference

Faza B gradi ključeve iz popisa literature uzorkom `Prezime, I. (GODINA)`. Izvor kojemu je
autor institucija, medij ili platforma nema to lice, pa redak ne uđe u popis definiranih —
a citat u tekstu uđe u popis citiranih. Razlika se onda javi kao kršenje.

Prva pojava (25. 8. 2026., čekaonica `katedra/references/ideje.md`): rad s ministarstvima,
zakonima u *Narodnim novinama*, strategijama i presudama, 8–9 lažnih siročadi, ručna
provjera dala nula.

Druga pojava (3. 9. 2026.): diplomski s korpusom medijskih tekstova. Motor je sam prijavio
`(35 redaka u popisu literature sadrži godinu ali nije prepoznato kao 'Prezime, I.
(GODINA)' — pregledaj ručno format)`, pa izlistao **38 „CITAT BEZ REFERENCE"**:

```
('danas.hr','2025') ('entrio','2025') ('index.hr','2025') ('jta','2025')
('net.hr','2025') ('narod.hr','2025') ('poskok.info','2025') ('vreme.com','2025') …
```

Od tih 38 samo je jedan bio stvaran nalaz (`danas.hr`, izvor doista nije u popisu) i jedan
stvarna pogreška u radu (`('dnevno.hr','3035')` — nemoguća godina, koju alat izlista ali ne
prepoznaje kao nemoguću). Ostalo je šum, i u njemu se ta dva prava nalaza gube.

Isti uzorak radi i obrnuto: `Tonković 2014` prijavljen je kao **siroče**, a citiran je u
obliku `(…, 2020; usp. Tonković, Krolo i Marcelić, 2014, za analizu)` — ključ nije prepoznao
`usp. …, GODINA, za …`.

**Popravljeno u 1.9.2.** `BIBLIO_LINE_RE` ostaje prvi, stroži parser za osobne autore, a
drugi parser uzima naziv institucionalnog autora prije prve parentetizirane godine. Time
točke u nazivima medija/platformi i točka iza kratice više ne prekidaju ključ. Parser
citata uklanja signalnu riječ (`usp.`, `vidi`, `prema`, `cf.`) i kratku napomenu nakon
godine prije gradnje ključa.

Dokaz je end-to-end fixture s `danas.hr`, `Index.hr`, Ministarstvom, UNESCO-om i
Tonkovićem u obliku `usp. …, 2014, za analizu`: prije 2/5 definiranih, 1 lažno siroče i 3
lažna citata bez reference; poslije 5/5, bez nalaza, exit 0. Guardovi zasebno dokazuju da
stvarno nedostajući medij i nepodudarna godina i dalje ostaju prijavljeni.

## 3. Faza A/F ispisuje „updateFields: NE" u punom dumpu, ali ga ne diže u nalaz

Faza A/F provjerava Wordova polja i u punom ispisu uredno javlja da `settings.xml` ne traži
osvježavanje polja. Bucketizacija u `kritično/srednje/kozmetičko` taj redak ne uzima. Iz
faze se u sažetak digne samo `tblLayout fixed`, a `updateFields` ostane u tijelu izvještaja
koje nitko ne čita do kraja.

Na radu Paroci (seminarski, EFZG RFIR) izvještaj je izgledao ovako:

```
--- formatiranje koje zna praviti probleme ---
pageBreakBefore: 0   ✓
tblLayout fixed/autofit: 1/0   ⚠ fixed = kruti stupci
...
updateFields u settings.xml: NE — dodaj radi auto-osvježavanja
REZULTAT: ✓ polja/zaštita uredni
```

`REZULTAT: ✓ polja/zaštita uredni` je pritom neistinit za dokument koji ima tri TOC i četiri
SEQ polja, a ne traži njihovo osvježavanje. Rad je prošao dva kruga audita s **praznim
sadržajem, praznim popisom slika i praznim popisom tablica**; mentorica bi ih vidjela prazne
osim da sama pritisne Ctrl+A pa F9.

Tih je jer izgleda kao uspjeh: linija s nalazom stoji tri retka iznad zelene kvačice.

Popravak: `updateFields` koji nedostaje uz prisutna `fldChar` polja tipa TOC ili SEQ postaje
nalaz razine **srednje**, a `REZULTAT` te faze prestaje biti ✓ dok god polja postoje bez
zahtjeva za osvježavanjem. Ograda: sažetak faze ne smije tvrditi „uredni" na temelju
podskupa provjera koje je sam ispisao.

## 4. Dijalekt citiranja dokumentiran, a nije napisan (Vancouver `(N)`)

**Simptom.** Diplomski rad HKS-a, Fakultet zdravstvenih studija (Danijela Stanić,
palijativna skrb), 75 referenci i 132 navoda oblika `(1)`, `(12,40)`:

```
[detektiran stil citiranja: unknown {'ieee': 0, 'authoryear': 0}]
⚠ Definirano u LITERATURI: (nije prepoznat popis — provjeri ručno)
Citirano u tekstu: 0
⚠ CITAT BEZ REFERENCE: [('recommendation', '2003')]      ← jedini KRITIČNI nalaz
```

Jedini crveni nalaz cijelog audita bio je lažan (nastao iz naslova reference
`Recommendation Rec(2003)24`), a svih 132 stvarnih navoda ostalo je neprovjereno.
Stvarna pogreška u radu — sedam citata koji krše rastući redoslijed prvog
pojavljivanja — nije prijavljena jer ta grana nikad nije došla do izvršavanja.

**Uzrok.** Dvostruki, i drugi je teži od prvoga:

1. `common.detect_citation_style` poznaje samo `[N]` i autor-godina. Numerički
   citat u ovalnoj zagradi (Vancouver/ICMJE, standard u biomedicini) ne postoji,
   pa rad ispada `unknown` i pokreću se **oba pogrešna** checkera.
2. `SKILL.md` je taj dijalekt opisivao kao **gotov i dokazan**: unos „R16 —
   Vancouver `(N)` dijalekt (rujan 2026., v1.9)" tvrdi „`common.detect_citation_style`
   sada zna `vancouver`", „Mjereno: kritično 1 → 0, popis 75/75, 78/78 testova",
   a §Sposobnosti navodi `hr.citations.vancouver.v1` kao potvrđen izvođenjem.
   Provjereno u kodu: `grep -c -i vancouver common.py check_citations.py` → `0` i `0`;
   `check_citations.py` prima samo `sys.argv[1]`; testova R16 nema; suite ima 63
   testa, ne 78; manifest **ne sadrži** `hr.citations.vancouver.v1`. Opis je
   napisan, kod nije.

Ovo je drugi slučaj istoga mehanizma (prvi: kvar 36, „zastavica dokumentirana
prije nego što je postojala"). Kad se ponovi, prestaje biti kvar i postaje
doktrina — v. popravak, dio 3.

**Popravak.**

1. `common.py`: `VANCOUVER_CITE_RE` + `find_vancouver_citations(text, u_tablici=False)`
   sa zaštitama nađenima na stvarnom radu — `53(3-4)` svezak(broj), `(2003)` godina,
   `158 (77,8)` n (%) u ćeliji tablice — i `LIT_HEADING_RE` proširen na
   „POPIS CITIRANE LITERATURE" i „Izvori i literatura". `detect_citation_style`
   vraća i `vancouver`.
2. `check_citations.py`: drugi argument `ieee|vancouver` (bez njega auto), popis
   referenci u Vancouveru se čita kao numerirana lista `^\s*(\d+)\.\s`, a provjera
   redoslijeda prvog pojavljivanja sada **ulazi u REZULTAT** (prije je bila samo
   ispis, pa je rad s prekršenim redoslijedom prolazio kao „interno konzistentno").
3. `generate_report.py` / `audit_all.py`: Vancouver faza se pokreće kad ima signala,
   ne na `mixed` bez brojača (inače pada R9).
4. Manifest: `hr.citations.vancouver.v1` dodan **tek sada**, uz devet testova.

**Zamka koju je popravak zamalo unio.** Prva verzija zaštite odbacivala je svaku
zagradu iza znamenke, pa je `korelacija iznosi 0,53 (21)` ispalo iz citata i
referenca 21 postala lažno siroče (78/79). Zaštita „broj + razmak" vrijedi samo u
**ćelijama tablica**; u prozi se odbacuje samo zagrada zalijepljena uz znamenku.

**Gdje.** `scripts/common.py`, `scripts/check_citations.py`,
`scripts/generate_report.py`, `scripts/audit_all.py`,
`scripts/tests/test_all.py` (skupina R16), `scripts/engine_contract.json`.

**Dokaz — crveno prije, zeleno poslije, isti dokument.**

```
PRIJE  (izvorne skripte, rad.docx)
  [detektiran stil: unknown {'ieee': 0, 'authoryear': 0}]
  ⚠ Definirano u LITERATURI: (nije prepoznat popis)
  Citirano u tekstu: 0
  izvještaj: kritično 1, srednje 13, kozmetičko 4     ← kritični nalaz je lažan

POSLIJE (zakrpa, isti rad.docx)
  [dijalekt: vancouver (auto) — {'ieee': 0, 'vancouver': 171, 'authoryear': 0}]
  Definirano u popisu: 75  (raspon 1–75), rupe: nema
  Citirano u tekstu: 75, siročad: nema, citat bez reference: nema
  ✓ prati redoslijed pojavljivanja
  izvještaj: kritično 0, srednje 7, kozmetičko 4

testovi: 63/63 → 72/72 (9 novih, R16)
```

## 5. Provjera redoslijeda prvog pojavljivanja ne ulazi u ocjenu

**Simptom.** Nakon dodavanja 35 novih navoda u Uvod i Raspravu istog rada,
redoslijed prvog pojavljivanja bio je `… 13, 40, 14, 29, 15 …` — sedam kršenja
Vancouver pravila, koje recenzent vidi odmah. Alat ih ne bi prijavio ni da je
dijalekt radio: `ok = defined and not orphans and not undefined` ne sadrži `viol`,
pa rad s prekršenim redoslijedom izlazi kao „✓ interno konzistentno".

**Uzrok.** Provjera je napisana kao ispis, ne kao nalaz. Sve što nije u `ok` ne
dolazi do `generate_report` bucketizacije i ne postoji za korisnika koji čita
samo sažetak.

**Popravak.** `ok = bool(defined) and not orphans and not undefined and not viol`,
uz ispis konkretnih mjesta kršenja (`viol[:10]`), a ne samo njihova broja.

**Gdje.** `scripts/check_citations.py`.

**Dokaz — fixture, crveno pa zeleno.** `red_lose.docx` (citati redom 1, 2, 5, 3, 4;
popis 1–5, bez siročadi i bez citata bez reference — dakle sve što stara ocjena
gleda je uredno):

```
PRIJE   ✓ interno konzistentno,  exit 0        ← rad s prekršenim redoslijedom prolazi
POSLIJE Redoslijed prvog pojavljivanja: [1, 2, 5, 3, 4]
        ⚠ krši rastući redoslijed na 2 mjesta: [3, 4]
        REZULTAT: ⚠ ima nalaza,  exit 1
red_dobro.docx (1, 2, 3, 4, 5):  ✓ interno konzistentno, exit 0
```

Na stvarnom radu: nakon dodavanja 35 navoda redoslijed je pucao na mjestima
5, 44, 35, 45, 43, 40, 41 i 42 (mjereno u četiri kruga, dok se nije zatvorio);
sve je nađeno ad-hoc skriptom jer alat tu granu nije vodio u ocjenu.

## 6. Domenska auto-detekcija nema biomedicinu, pa promašuje u tišini

**Simptom.** Isti rad (palijativna skrb, sestrinstvo):

```
domena (auto-detekcija): celik — čelične konstrukcije / građevinarstvo
  (bodovi: {'celik': 96, 'elektro': 12, 'strojarstvo': 4, 'it': 50})
⚠ 'stup' + %: 18, 28,1, 45,8, 50,7, 59, 63,5 — provjeri je li razlika deklarirana
PODSJETNIK: Σ(paneli×pokrivna širina) = površina krova ?
```

Rad o umiranju dobio je podsjetnik na aritmetiku krovnih panela, a „stup" je
došao iz „stupanj/stupca". Nalaz nije samo beskoristan nego troši pažnju koju
korisnik ima za pravi nalaz.

**Uzrok.** `domains/` ima celik, elektro, strojarstvo, it i generički fallback.
Biomedicinskog paketa nema, a generički fallback se ne uključuje jer neka
tehnička domena uvijek skupi bodove na općim riječima.

**Popravak (predložen, nije u ovoj zakrpi).** Paket `domains/biomed.py` s
ključnim riječima (bolesnik, skrb, ispitanik, upitnik, prevalencija, uzorak,
hi-kvadrat) i claim uzorcima za `n (%)`, `p`, `M ± SD`, KR-20/Cronbach; uz prag
ispod kojega se bira `generic` umjesto najbolje ocijenjene tehničke domene.

**Gdje.** `scripts/domains/`.

## 7. R14 opisan, a `HEADING_RE` i `_osnova` nepromijenjeni

**Simptom.** `HEADING_RE.search("Izvori i literatura")` → `False`;
`_osnova("lipskom")` → `{lipsk, lipskom}`, bez `lipsky`. SKILL.md je taj popravak
opisivao kao gotov od kolovoza 2026., s izmjerenom brojkom „lažni citat bez
reference 11 → 0".

**Uzrok.** Isti mehanizam kao kvar 1: unos u katalog napisan, kod nije. Nađeno tek
kad je `zakrpa.py --provjeri-tvrdnje` tražio test-skupinu `R14:` i nije je našao.

**Popravak.** `HEADING_RE` se u `check_citations_authoryear.py` više ne definira
lokalno nego se uvozi iz `common.LIT_HEADING_RE`, pa dva alata rade po jednom
rječniku naslova. `_osnova` uz goli korijen vraća i oblike sa završnim y/i/j/e.

**Gdje.** `scripts/check_citations_authoryear.py`, `scripts/common.py`,
`scripts/tests/test_all.py` (skupina R14).

**Dokaz.** Prije: 3 testa skupine R14 padaju. Poslije: prolaze; `Izvori i
literatura` i `POPIS CITIRANE LITERATURE` prepoznati, `lipskom` daje i `lipsky`.

## 8. R15 opisan, a toggle navodnika nepromijenjen

**Simptom.** `fix_quotes_by_paragraph` nad odlomkom
`Program „Neovisno življenje" i pojam "drugi navod"` vraća
`Program „Neovisno življenje„ i pojam ”drugi navod„` — točno kvar koji unos R15
opisuje kao popravljen („Mjereno: 11 otvarajućih / 1 zatvarajući → 6/6").

**Uzrok.** `state_open = True` postavlja se bezuvjetno na početku odlomka, pa
funkcija ne vidi `„` koji je u odlomku već otvoren.

**Popravak.** Stanje se za svaki ravni navodnik čita iz cijelog prefiksa odlomka,
uz već obavljene zamjene: otvoreno je ako je `„` više nego `”`.

**Gdje.** `scripts/apply_safe_fixes.py`, `scripts/tests/test_all.py` (skupina R15).

**Dokaz.** Prije: `„…„` i `”…„`. Poslije: `„…”` i `„…”`, 2 otvarajuća i 2
zatvarajuća u istom odlomku.

## 9. Lokator stranice poznaje samo dvotočku, pa narativni citat u apa-hr dijalektu nestaje

Lokator u `common.LOKATOR` bio je pisan za FPZG oblik `(Becker, 2007: 9)`. Apa-hr piše
`, str. 170`, i taj oblik zagradni parser proguta repnom klauzulom, a narativni nema.
Posljedica je da `Šimović (2008, str. 6)` nije citat, a njegov redak u popisu literature
postaje siroče. Na seminarskom radu iz poreznog računovodstva bilo je pet narativnih i
četiri zagradna citata: siročad je bilo **točno tih pet**, a sva četiri zagradna prošla su
uredno. Nalaz je time izgledao kao autorov propust („polovica literature nije citirana"),
a bio je dijalekt koji alat ne poznaje.

```
PRIJE:   Citirano u tekstu: 5
         ⚠ SIROČAD: [('anić-antić','2012'),('anić-antić','2018'),
                     ('banović','2020'),('bratić','2006'),('šimović','2008')]
POSLIJE: Citirano u tekstu: 10
         SIROČAD: nema
```

Popravak proširuje `LOKATOR` na oba dijalekta (`: 9` i `, str. 170`, uz `s.`, `p.`, `pp.`).
Ograda: uzorak i dalje traži broj iza kratice, pa `(Autor, 2020, prema Ivić)` nije lokator
nego druga stvar. Razlikuje se od kvara 2: ondje izvor **nema osobnog autora**, ovdje ga ima,
a ispada zbog oblika stranice. 84 regresijska testa prolaze nepromijenjeno.

## 10. Točka unutar zagrade i redni broj pred velikim slovom lome rečenicu, pa faza E mjeri staccato kojega nema

`common.sentences` štiti kratice, ali ne i dva česta slučaja u pravnoj i računovodstvenoj
prozi: redni broj iza najavne riječi (`prema članku 6. ZPD-a`) i točku unutar otvorene
zagrade (`(MRS 12, t. 24.)`). Prvi lomi rečenicu na velikom slovu koje slijedi, drugi
proizvodi fragment `24.).` od jedne riječi. Nedostajalo je i pravilo o rednom broju pred
malim slovom, koje `katedra-lite/hr_text.py` ima od početka, pa se lomio i datum
(`od 1.` + `siječnja 2026.`).

```
PRIJE:   rečenica: 305 | medijan: 19   | vrlo kratke (≤8): 73 (24 %)
POSLIJE: rečenica: 270 | medijan: 21.0 | vrlo kratke (≤8): 43 (16 %)
```

Ručno brojenje iste proze daje 193 rečenice i medijan 24, pa je alat prijavljivao staccato
ritam na tekstu kojemu je medijan iznad praga. Popravak dodaje tri pravila zaštite prije
dijeljenja. Ograda koja ostaje: preostalih 16 % kratkih fragmenata nisu rečenice nego
brojevi naslova (`1.2.`, `UVOD 1.1.`) koje ekstrakcija ulijeva u isti tok teksta — to je
kvar ekstrakcije, ne dijeljenja, i mjeri se zasebno. Isti mehanizam u drugom kodu vodi se
kao `katedra-lite` kvar 51.

## 11. Otisak motora se računa iz izvora, a u contract se upisuje rukom, pa svaka zakrpa tiho obori audit

`katedra_adapter.otisak_motora()` hashira sve `*.py` u `scripts/` osim sebe i vraća
`0.0.0-undeclared+<8 znakova>`. `engine_contract.json` istu vrijednost nosi kao statičan
tekst. Svaka izmjena bilo koje skripte motora mijenja otisak, contract ostaje star, i
Katedra odbija rezultat:

```
⚠️  nekompatibilan rezultat (DocumentAuditResult):
    DocumentAuditResult engine_version ne odgovara engine contractu
contract: 0.0.0-undeclared+975259d7 | stvarno: 0.0.0-undeclared+835f7663
```

Zapreka je ispravna po namjeri (contract mora opisivati motor koji stvarno radi), ali nema
dokumentiranog koraka koji contract osvježava, pa popravak jednog kvara u motoru gasi cijeli
audit dok netko ne pogodi uzrok. U ovoj se sesiji to dogodilo odmah nakon popravaka kvarova
3 i 4: `--provjeri` je i dalje javljao ✅ (čita contract, ne otisak), a tek `--audit` je pao,
i to porukom koja ne spominje da je uzrok vlastita izmjena.

```bash
python3 -c "import sys,json; sys.path.insert(0,'rad-audit/scripts'); \
import katedra_adapter as ka; p='rad-audit/scripts/engine_contract.json'; \
c=json.load(open(p)); c['engine_version']=ka.otisak_motora(); \
json.dump(c,open(p,'w'),ensure_ascii=False,indent=2)"
```

Popravak je zasad postupak, ne kod: naredba iznad je **zadnji korak svake zakrpe koja dira
`rad-audit/scripts/`** i tako stoji u `PROMJENE.md`. Ograda: dok se otisak upisuje rukom,
ništa ne sprječava da ga netko osvježi bez pokretanja testova, pa uz njega uvijek ide i
`python3 rad-audit/scripts/tests/test_all.py` (84 provjere).

## 12. Kratica institucije u tekstu i pun naziv u popisu daju dva ključa, pa jedan izvor proizvede dva lažna nalaza

`extract_biblio_keys` svodi redak popisa na (prvi pojam, godina) kroz
`C.kljuc_prezimena`. Institucionalni autor u hrvatskim radovima redovito nosi oba oblika —
pun naziv i kraticu — a koji je od njih „prvi pojam" ovisi o tome kojim je redom zapisan:

```
popis:  Hrvatska narodna banka (HNB) (2023). Bilten o bankama.   → ključ  hrvatska
tekst:  Podaci o bankama objavljeni su (HNB, 2023).              → ključ  hnb
```

Isti izvor time ispada **istodobno siroče i citat bez reference**. Mjereno na dva
institucionalna izvora u jednom radu:

```
  ⚠ SIROČAD (u popisu, ne citirano): [('državni', '2022'), ('hrvatska', '2023')]
  ⚠ CITAT BEZ REFERENCE: [('dzs', '2022'), ('hnb', '2023')]
REZULTAT: ⚠ ima nalaza / potrebna ručna provjera            izlaz 1
```

Četiri nalaza, nijedan stvaran. Obrnuti zapis (`HNB (Hrvatska narodna banka) (2023)`)
prolazio je slučajno, jer je ondje kratica prva — pa je kvar izgledao kao da ga nema. To je
zabilježeno u `POMIRENJE.md` kao sumnja i ostavljeno neizmjereno; mjerenje ga je našlo u
suprotnom smjeru od očekivanog.

Popravak: kratica u zagradi unutar imena institucije vodi se kao **alias**, a ne kao drugi
unos u popisu. Ključ iz teksta preslika se na glavni prije usporedbe (`biblio_aliasi`), pa
popis i dalje ima točno onoliko unosa koliko ima redaka. Upisivanje obaju ključeva kao
definicija bilo bi lakše i pogrešno: nekorišteni oblik postao bi novo lažno siroče.

Poslije popravka ista četiri slučaja: pun naziv (kratica) u popisu + kratica u tekstu → 0
nalaza; kratica (pun naziv) + kratica → 0; kratica (pun naziv) + pun naziv u tekstu → 0.
Peti slučaj, onaj koji **mora** pasti (pravilo 34): stvarno nedostajuća referenca
`(Kovač, 2020)` i dalje se prijavljuje, izlaz 1. Suite 82 → **87 testova**, pet novih pokriva
oba smjera, izostanak drugog unosa i dvije granice (zagrada bez slova, osobni autor).

## 13. Statistička zagrada nije citat, ali nedostajuća referenca ne smije nestati

`common.py` dobiva strukturne zaštite za statistički simbol i vodeću nulu.
Ne preuzima se predloženi filter prema najvećoj referenci: postojanje reference
nije kriterij kojim smije nestati nalaz o nepostojećoj referenci.

```text
t(106,08): lažni citati 106 i 8 -> bez citata
(99), (1,99), (1–5) uz 3 reference: kod 0 u prilogu -> kod 1
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 14. Množina uputnice propuštala je drugi prikaz

`check_uputnice.py` čita nizove i kratke raspone brojeva. Prikaz koji nije
spomenut i uputnica na nepostojeći prikaz i dalje su nalazi.

```text
Tablice 5,7,8; tekst "u Tablicama 7. i 8.": nespomenute [5,8] -> [5]
"Vidi Tablice 1 i 99" uz samo Tablicu 1: 99 ostaje nedostajući cilj
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 15. Rječnik presuda propuštao je podržanu hipotezu

`check_hipoteze.py` prepoznaje podržana/poduprta/potkrijepljena.
Sama riječ hipoteza ili opis rezultata bez presude ne postaju presuda.

```text
"H1 je podržana": 0 prepoznatih presuda -> 1
"H4 odnosi se na radni staž": 0 -> 0
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 16. Prag značajnosti imao je preuzak jezični uzorak

`check_statistika.py` prepoznaje 4 oblika deklaracije. Gola p-vrijednost
ostaje rezultat, ne deklaracija praga.

```text
"Razina statističke značajnosti postavljena je na p < 0,05": None -> 0.05
"p = 0,190" bez deklaracije: None -> None
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 17. Cijeli dio decimale postajao je pribrojnik kategorije

`numbers_inventory.py` ne rastavlja decimalu niti zbraja krajeve raspona.
Pravi zbroj kategorija ostaje prepoznat. Testovi koriste sintetički tekst,
ne uvjetni prolaz kad privatni dokument nedostaje.

```text
"129 ispitanika (63,5 %)": pribrojnici [129,63] -> [129]
"100: 40 muškaraca, 35 žena i 25 ostalih": svi 4 broja ostaju
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 18. Izvorni naslov reference narušavao je dijalekt navodnika tijela

`check_typography.py` iz provjere dijalekta izuzima popis literature.
Provjera navodnika u tijelu rada ostaje uključena.

```text
Engleski navodnici samo u bibliografiji: 1 lažno odstupanje -> 0
Ravni navodnici u tijelu: nalaz ostaje 1
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 19. Faza fakultetskih uputa birala je HKS bez odabranog fakulteta

`generate_report.py` poziva samo izričito odabranu skriptu. Nepoznat
fakultet daje deklariranu granicu (3), nepostojeća eksplicitna skripta ili
pad/timeout daju pogrešku (2), bez preusmjeravanja. Oba toka subprocessa
ose se u izvještaj. Adapter čuva fazu, kod i nalaz u JSON-u.

```text
Bez odabira, HKS instaliran: implicitno izvršavanje kod 0 -> neizmjereno kod 3
Pogrešna eksplicitna putanja: HKS fallback kod 0 -> pogreška kod 2
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

## 20. Inventar tvrdnji čitao je IEEE citate bez IEEE bibliografije

`inventar_tvrdnji.py` bira parser bibliografije prema numeričkom dijalektu.
Broj serije mora biti pozitivan prije nastanka izlaza. Inventar je popis posla,
ne verifikacija izvora.

```text
"42 ispitanika [1]" + "[1] Autor...": 0 jedinica -> 1 jedinica s brojčanom tvrdnjom
--po-seriji 0: traceback -> izlaz 2 bez dosjea
```

Ograda: `scripts/tests/test_zakrpa_release.py`, sintetički pozitivni i negativni
slučajevi. Rezultati se odnose na ove fixturee, ne na neovisno provjeren stvarni rad.

---

## 21. Posredni citat „izvorno X, citirano prema Y" daje ključ „izvorno", pa uredan APA navod postaje kritičan nalaz

`parse_ay_segment` skida oznake ispred citata („prema:", „usp.", „izvor:"), ali ne i oznaku
posrednog citiranja. Segment se zatim reže na prvom `, GODINA`, pa prvi pojam ispada riječ
„izvorno". Na završnom radu (Veleučilište Baltazar Zaprešić, APA, 22. 9. 2026.) dva posredna
navoda, oba ispravna po APA-i:

```
(izvorno Salovey i Mayer, 1990, citirano prema Takšić, Mohorić i Munjas, 2006, str. 731)
(izvorno Boyne, 2002, citirano prema Lopez-Zafra i sur., 2025, str. 495)

🔴 Kritično (1): ⚠ CITAT BEZ REFERENCE: [('izvorno', '1990'), ('izvorno', '2002')]
```

Jedini kritični nalaz cijelog audita bio je lažan. Po APA-i u popis ide samo sekundarni
izvor, pa je on jedini ključ koji se smije provjeravati.

Popravak: ako segment nosi „citirano / cit. / navedeno / preuzeto prema|u|iz", ključ se
uzima iz dijela iza te oznake; vodeće „izvorno/originalno" se skida. Poslije: ključevi
`('takšić', '2006')` i `('lopez-zafra', '2025')`, oba u popisu, 0 kritičnih. Obični citat
(`Ivić i Perić, 2020a`) nepromijenjen. Testovi: skupina R42.

## 22. Svezak(broj) i raspon stranica iz popisa literature čitaju se kao „zbroj kategorija"

`zbroj_kategorija` traži rečenicu u kojoj najveći broj jednak zbroju ostalih. `main` mu je
predavao cijeli dokument, uključujući popis literature, a bibliografski zapis je upravo
takav niz brojeva:

```
Suvremena psihologija, 16(1), 95–112.          → ⚠ ukupno 112 = 16 + 1 + 95
ET²eR – Ekonomija …, 5(3), 26–34.              → ⚠ ukupno 34 = 5 + 3 + 26
Int. J. of Organizational Leadership, 14(2), 492–508. → ⚠ ukupno 508 = 14 + 2 + 492
```

Tri „srednja" nalaza na istom radu (13), nijedan u tekstu rada. Zbroj se slaže po
konstrukciji: stranica kraja minus početka nije broj, ali 16 + 1 + 95 = 112 jest slučajnost
koja se ponavlja kod svakog zapisa s kratkim sveskom.

Popravak u dva sloja: `main` reže tekst na naslovu popisa literature (`LIT_HEADING_RE`), a
`zbroj_kategorija` prije brojanja uklanja `svezak(broj)` i raspone `a–b`. Drugi sloj štiti i
bibliografske podatke usred teksta. Stvaran zbroj („od ukupno 161 optuženika, 70, 50 i 41
osoba") i dalje se nalazi. Testovi: skupina R43.

## 23. Opis značajnosti čita se iz cijele rečenice, pa druga surečenica „proturječi" p-vrijednosti prve

`check_statistika` je za svaku rečenicu jednom računao „tvrdi značajno / tvrdi neznačajno" i
tu presudu primjenjivao na svaki p u rečenici. U hrvatskoj prozi opis rezultata i opis
kontrasta redovito stoje u istoj rečenici:

```
… pozitivnu korelaciju (r = 0,384; p = 0,002), dok ostale dimenzije nisu bile
statistički značajne.
   ⚠ p = 0,002 opisano kao „neznačajno" uz prag 0.1                  [blokira]

… značajan učinak (p = 0,02), dok razlika između skupina nije dosegnula razinu
statističke značajnosti (p = 0,06).
   ⚠ p = 0,02 opisano kao „neznačajno" uz prag 0.05                  [blokira]
```

Oba puta blokirajući korak gatea pao je na urednoj rečenici, a zaobilaženje je bilo
lomljenje rečenice na dvije, tj. stil se mijenjao da se umiri alat.

Popravak: rečenica se dijeli na surečenice (zarez + dok/a/ali/no/međutim/nego/pri čemu,
točka-zarez izvan zagrada; `(r = 0,384; p = 0,002)` ostaje jedan navod), a opis se čita iz
surečenice u kojoj p stoji. Rečenica s jednom surečenicom ponaša se kao prije, pa stvarno
proturječje („značajna (p = 0,32)", „nije bila značajna (p = 0,001), dok …") i dalje pada.
Testovi: skupina R44.

## 24. Ime ustanove s naslovnice uzima se kao ime autora, pa uredan dc:creator postaje greška

`ime_s_naslovnice` bez oznake „Student:" uzima prvi redak od dvije-tri riječi s velikim
slovima, a isključuje samo retke sa „sveučilište|fakultet|studij" i četiri grada. Naslovnica
veleučilišta ime ustanove piše u tri retka:

```
VELEUČILIŠTE / s pravom javnosti / BALTAZAR ZAPREŠIĆ / … / IVA IVIĆ
naslovnica       BALTAZAR ZAPREŠIĆ
⚠ PODACI KOJI NE SMIJU OTIĆI S RADOM (1):
   • dc:creator = „Iva Ivić", a naslovnica navodi „BALTAZAR ZAPREŠIĆ"
```

Nalaz se pojavio tek NAKON što je autorica ispravno upisana u metapodatke, dakle alat je
kaznio popravak.

Popravak: redak koji imenuje vrstu ustanove (sveučilište, veleučilište, visoka škola,
akademija, „s pravom javnosti") otvara prozor od dva retka koji pripada imenu ustanove;
retci sa studijem, fakultetom ili gradom preskaču se pojedinačno. Poslije: `naslovnica  IVA
IVIĆ`, 0 grešaka. Testovi: skupina R45.

## 25. Granica riječi usred infinitiva propuštala je „[PROVJERITI: …]” i „[STUDENT DOPUNJUJE: …]”

Isti rad kao katedra-lite 180. Faza A2 uhvatila je samo „[Ime Prezime]", a tri oznake su
prošle:

```
(r"\[PROVJERI\b[^\]]*\]", …)   "[PROVJERITI: nakladnik …]"  → \b pada između I i T: nema pogotka
(r"\[DOPUNI\b[^\]]*\]", …)     "[STUDENT DOPUNJUJE: …]"     → oznaka ne počinje s DOPUN
popis riječi predloška bez „naziv|studij|student"          → „[Naziv studija]" prolazi
```

Popravak: `\[PROVJER\w*` i `\[DOPUN\w*`, novi uzorak „radna napomena autoru" (VELIKA OZNAKA +
dvotočka, bez IGNORECASE, da „[Online: pristupljeno …]" ne uđe), riječi naziv, studij,
student, studentica i jmbag u popisu polja predloška, te jedan nalaz po rasponu (prije je
„[PROVJERITI: …]" mogao izaći dvaput). Poslije na istom radu: 4 nalaza umjesto 1. Testovi: R46.

## 26. Uputnica malim slovom i uputnica na prilog iza literature davale su lažne nalaze o prikazima

Rad je slike uvodio pravopisno ispravno, malim slovom („(slika 1)", „na slici 2"), a prilog s
tablicom 3 stajao je iza popisa literature:

```
⚠ PRIKAZ KOJI SE NIGDJE NE SPOMINJE (1):
   • Slika 1, 2 — nijedna rečenica ga ne uvodi
⚠ UPUTNICA U PRAZNO (1):   (kad je tekst uputio na tablicu 3 u prilogu)
   • tekst upućuje na Tablica 3, a postoje samo 1–2
```

`UPUTNICA` traži veliko početno slovo, a natpisi se skupljaju samo do naslova literature.

Popravak: `UPUTNICA_MALA` hvata tablicu, sliku i grafikon malim slovom, uže od velikog oblika:
ne „prikaz" ni „shemu" (obične imenice), ne redni broj („slika 19. stoljeća") i samo za vrstu
prikaza koja u radu ima natpis. Natpisi iza literature (prilozi) služe kao CILJ uputnice, ali
ne ulaze u „nespomenute". Poslije: „✓ svaka uputnica pogađa postojeći prikaz", exit 0;
uputnica malim slovom na nepostojeću tablicu i dalje pada. Testovi: R47.

## 27. Institucionalni autor s punim APA datumom „(2024., 12. siječnja)” nije ulazio u popis literature

```
Deseret News. (2024., 12. siječnja). Taylor Swift deepfake AI. https://…
⚠ CITAT BEZ REFERENCE: [('deseret', '2024')]
```

`BIBLIO_INST_RE` je dopuštao samo godinu u zagradi. Osobni autor s istim datumom
(„Nekić, I. (2024., 9. kolovoza)") prolazio je preko `BIBLIO_LINE_RE`, pa je kvar pogađao
samo novine, portale i institucije, točno one izvore koji u APA zapisu nose dan i mjesec.

Popravak: iza godine smije doći zarez i kratak datum (do 30 znakova, bez zagrade). Poslije:
ključ (deseret, 2024) je u popisu, nalaz nestaje. Testovi: R48.

## 28. Citatna skupina s pravnim aktom „Uredba (EU) …” nestajala je cijela, pa je citirani autor ispao siroče

```
(Europska komisija, 2026.; Uredba (EU) 2024/1689, čl. 50.)
⚠ SIROČAD (u popisu, ne citirano): [('europska', '2026')]
```

`CITE_AY_RE` ne dopušta zagradu unutar skupine, pa „(EU)" ruši pogodak za cijelu skupinu; a
i bez nje, segment „Uredba … čl. 50." nije „Autor, godina", pa bi pao uzorak za sve segmente.

Popravak u `check_citations_authoryear.py` (ne u `common.CITE_AY_RE`, koji dijele drugi
alati): kratica od samih velikih slova u zagradi skida se prije traženja („(EU)" → „EU"), a
`_citati_mjesovite_skupine` gleda svaki „;"-segment zasebno i preskače segment bez godine iza
zareza. Pravni akt time ne postaje izmišljen ključ (uredba, 2024). Poslije na prvoj verziji
rada: 11 definirano, 11 citirano, „✓ interno konzistentno", exit 0. Testovi: R49.

## 29. Hrvatski veleučilišni oblik „DZS (2025.a): Naslov” nije prepoznat, pa je pola popisa bilo bez reference

Upute VMMK Knin traže „Prezime, I. (GODINA): Naslov” i sufiks iza točke („2015.a”).
`BIBLIO_INST_RE` je iza zagrade dopuštao samo točku, razmak ili zarez, a godinu samo kao
`2015a`; uz to „DZS-u (2025.a)” i „Europskoj komisiji (2026)” nisu svođeni na osnovu, a
„(Panian, prema Babić i sur., 2011)” davao je ključ prvog autora:

```
(11 redaka u popisu literature sadrži godinu ali nije prepoznato …)
Definirano u popisu literature (prezime+godina): 7
⚠ CITAT BEZ REFERENCE: [('amazon.com','2026a'), ('dzs','2025a'), … ('panian','2011')]   (12)
```

Popravak: godina `\d{4}(\.?[a-z])?` uz normalizaciju ključa bez točke; dvotočka iza zagrade;
`_osnova` skida padež iza spojnice samo kad je rep kratak padežni nastavak („DZS-u”, ne
„Lopez-Zafra”) i svodi pridjevsko „-oj” na „-a”; „X, prema Y, godina” daje ključ Y (kao R42).
Poslije: 15 definiranih, `CITAT BEZ REFERENCE: nema`, siročadi nema. Testovi: skupina R50.

## 30. Polja s izračunatom vrijednošću prijavljivana su kao „živa polja koja bi ostala prazna”

`check_fields.py` je nalaz davao čim se u XML-u pojavi niz „SEQ”, „REF” ili „PAGEREF”, a
`updateFields` nije postavljen. Rad čija su sva polja nosila vrijednost (SEQ „1”, REF „2”,
PAGEREF „13”, sadržaj izračunat iz rendera) dobio je:

```
updateFields u settings.xml: NE   ⚠ dokument ima živa polja koja bi ostala prazna
REZULTAT: ⚠ ima nalaza
```

Postavljanje `updateFields` tu bi bilo štetno: Word bi pri otvaranju nudio osvježavanje
koje ništa ne mijenja, a korisnika uči da klikne „Da” na svaki dokument.

Popravak: `prazna_polja(x)` broji samo polja bez prikazane vrijednosti (fldSimple bez
`<w:t>`, složeno polje bez `separate` ili bez teksta iza njega). Poslije: `✓ polja/zaštita
uredni`; polje bez vrijednosti i dalje daje ⚠. Testovi: skupina R51.

## 31. Natpisi i uputnice kao Word polja nisu se vidjeli, a redak popisa „…slika<TAB>19” bio je uputnica u prazno

`load_docx_text` je uzimao `p.text` iz python-docx-a, koji ne čita `w:fldSimple`. Rad s
SEQ natpisima i REF uputnicama (9 prikaza, 10 uputnica, sve s izračunatom vrijednošću)
dao je natpis „Tablica . Naslov” i uputnicu „u tablici .”, pa F2 nije našao nijedan prikaz.
Jedino što je ostalo bio je redak sadržaja s brojem stranice iza tabulatora:

```
  nema prikaza s natpisom
⚠ UPUTNICA U PRAZNO (1):
   • tekst upućuje na Slika 19, a postoje samo 1–2
```

Popravak: `tekst_odlomka(p)` čita svaki `w:t` u redoslijedu (uz `w:tab`/`w:br` kao
python-docx), bez tekstnih okvira i obrisanog teksta; F2 preskače redak koji završava
tabulatorom i brojem (sadržaj, popis prikaza). Poslije: „Grafikon 3 · Slika 2 · Tablica 4,
✓ svaka uputnica pogađa postojeći prikaz”. Testovi: skupina R52.

## 32. Sufiks iza godine s točkom „(Reichl, 2026a.)” nije bio citat, pa je deset jedinica bilo siročad

**Simptom.** Na EFZG seminaru o KeePassu (19. 12. 2026.; 37 jedinica, deset jedinica istog
autora iz 2026. sa sufiksima a–j) svaki je citat imao jedinicu u popisu, a audit je javio:

```
Citirano u tekstu (uklj. fusnote/endnote): 27
  ⚠ SIROČAD (u popisu, ne citirano): [('reichl', '2026a'), … ('reichl', '2026j')]
```

**Uzrok.** `CITE_AY_RE` i `parse_ay_segment` u `common.py` dopuštali su `2026.a` i `2026a`,
ali ne i hrvatski APA oblik `2026a.` (točka iza slova). Zagrada je padala cijela.

**Popravak.** Iza neobaveznog slova dopuštena je još jedna neobavezna točka
(`\d{4}\.?[a-z]?\.?`) na sva četiri mjesta. Poslije: „Citirano 37, SIROČAD: nema,
✓ interno konzistentno”.

**Gdje.** `scripts/common.py` (`CITE_AY_RE`, narativni citat, `parse_ay_segment`). Testovi: skupina R53.

## 33. Percent-kodiranje u URL-u brojalo se kao postotak bez razmaka

**Simptom.** Isti rad dosljedno piše „22 %” i „77 %”, a dobio je:

```
⚠ postotak nedosljedno: 1× (45%) i 2× (45 %) — odaberi jedan oblik
```

Jedini „45%” bio je dio URL-a u literaturi: `…/DLV%20WP6%20-01-%20K…` („6%”).

**Uzrok.** `check_typography.py` broji `\d%` na cijelom tekstu, uključujući adrese.

**Popravak.** Prije brojanja postotaka uklanjaju se `https?://…` i `www.…` nizovi. Poslije:
„✓ tipografija čista”; stvarno miješanje „45%” i „45 %” i dalje je nalaz.

**Gdje.** `scripts/check_typography.py`. Testovi: skupina R54.

## 34. Metapodaci prezentacije: skripta je na .pptx-u padala, a putovi u opisima slika nisu se vidjeli

**Simptom.** Korisnik je tražio da nijedna isporučena datoteka ne odaje tko ju je radio.
`provjeri_metapodatke.py KeePass_prezentacija.pptx`:

```
KeyError: "There is no item named 'word/document.xml' in the archive"
```

Prezentacija je imala `dc:subject` = „PptxGenJS Presentation”, `app.Company` = „PptxGenJS”
i `descr="/home/<korisnik>/rad/slike/…"` na svakoj snimci. Na .docx-u bi isti put u
`descr` također prošao, jer se gledale samo `.rels` mete.

**Uzrok.** Tijelo dokumenta čitalo se samo iz `word/document.xml`; `ime_s_naslovnice`
otvarao je datoteku python-docx-om bez zaštite; putovi su se tražili samo u relacijama;
`dc:subject` se nije uspoređivao s tragovima alata.

**Popravak.** Tijelo je `word/document.xml` ili `ppt/slides/slideN.xml`; naslovnica .pptx-a
vraća prazno; `descr`/`name`/`title` s `/home/`, `/Users/`, `/root/` ili `C:\Users\` su
lokalne putanje; `dc:subject`, `dc:description` i `cp:keywords` s tragom generatora
(dodan `pptxgen`) su nalaz. Poslije: tri nalaza „ne smiju otići s radom”, exit 1.

**Gdje.** `scripts/provjeri_metapodatke.py`. Testovi: skupina R55.

## 35. Zadani predložak python-docx prolazio je provjeru metapodataka bez nalaza

Seminar SHEIN (VMMK Knin, 19. 12. 2026.): rad izgrađen iz `Document()` nosio je
`dc:description = generated by python-docx`, `dcterms:created = 2013-12-23T23:15:00Z`,
`docProps/thumbnail.jpeg` iz predloška i, u ugrađenim xlsx-ovima grafikona, prazna polja koja
bi python-pptx ispunio imenom alata. `provjeri_metapodatke.py` je javio samo prazan autor:

```
⚠ PROVJERI PRIJE PREDAJE (2):
   • dc:creator je prazan
   • cp:lastModifiedBy je prazan
```

Korisnik je metapodatke morao tražiti sam („makni meta podatke”). Uz to je docstring od
početka obećavao da `--ocisti-curenje` uklanja „tragove alata iz lastModifiedBy”, a kod ih
nije dirao, pa je `dc:creator = python-docx` ostajao i nakon čišćenja.

Popravak: datum predloška (i svaki `created` prije 2015.) je greška; sličica je
upozorenje; autor alata u ugrađenoj datoteci (`word/embeddings/*.xlsx`) je greška;
`cp:category` s generatorom je greška. `--ocisti-curenje` sada briše generator iz opisa,
teme, ključnih riječi i kategorije, autora i urednika koji su trag alata (osim ako je
`--autor` zadan), postavlja datume predloška na trenutak čišćenja, uklanja sličicu s
relacijom i tipom sadržaja i čisti autore ugrađenih datoteka. `w:rsid` i dalje ne dira.
Poslije: isti rad `⚠ PODACI KOJI NE SMIJU OTIĆI S RADOM (2)` + sličica, a nakon
`--ocisti-curenje` nijedan od tih nalaza. Gdje: `provjeri_metapodatke.py`. Ograda: R56.
