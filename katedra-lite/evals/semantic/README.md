# Usmjeravanje pregleda izvora

Probni profil `fpzg-pilot-v1.json` sadrži logističke koeficijente za tri zadatka. Prva dva procjenjuju je li tekst vlastito tumačenje i postoji li veći rizik da je potpora djelomična ili nepotvrđena. Treći rangira parove tvrdnje i pronađenog ulomka. Ulazi su značajke formulacije, poklapanja teksta, brojki, lokatora i rezultata lokalnih jezičnih modela. Ocjene, bilješke recenzenata i njihovi dodatni lokatori ne ulaze u značajke. Vrijednosti nisu kalibrirane vjerojatnosti.

## Ponovna izrada

Potrebni su izlaz provjere izvornih nacrta s oba lokalna modela i JSON niz oznaka. Polja su `name` (naziv JSON datoteke rada), `p` (broj odlomka od 1), `id` (ID izvora ili `uncited`), `label` i `paragraphHash` (SHA-256 izvornog retka u UTF-8 nakon uklanjanja vanjskih razmaka). Oznake iz drugih inačica teksta ne vrijede. Za izdvojeni ulomak provjeravaju se i njegov SHA-256 te podudarnost s normaliziranim tekstom. Za učenje su potrebni numpy i scikit-learn, za primjenu koeficijenata samo standardna biblioteka Pythona.

    python katedra-lite/scripts/train_triage.py izvorni-audit.json oznake.json profil.json rezultati.json

Svaki od šest radova ocjenjuje se koeficijentima iz ostalih pet. Rukopis prepoznajemo prema nazivu datoteke. Zadrži isti naziv i nakon dorade. Preimenovanje ili ponavljanje sadržaja s drugim identifikatorom narušava razdvajanje. Za nov rad koristi se model iz cijelog skupa.

## Kako čitati rezultat

`support_candidate` predlaže ulomak za čitanje. Polje `supportBasis` razlikuje jak signal modela zaključivanja (`nli`), kombinirano rangiranje (`paired_rank`) preklapanje teksta uz sličnost (`lexical`) i doslovno podudaranje riječi u dužoj tvrdnji (`verbatim`). Oznaka `priority_review` može značiti nedostajući dokaz ili nesiguran lokator. Oznaka `semantic_verified` ostaje isključena. Za konačnu potvrdu potreban je neovisan pregled.

Za `paired_rank` učenje obuhvaća samo parove sa stvarnim ulomkom. Procjena izostaje ako u treningu ima manje od pet primjera bilo koje klase ili profil nema koeficijente `support`. Dodatno izdvajanje zahtijeva lokator, procjene obaju modela, nizak rizik proturječja i slaganje više pokazatelja. Rangiranje se izostavlja kod više citata, mogućeg neslaganja negacije i nepotvrđene brojke. Broj izričito navedenog članka može biti u oznaci lokatora ako se točno podudara i u tvrdnji nema drugih brojki. Kod vrlo slabog signala jezičnih modela dodatno se traži podudaranje količine napisane riječima u hrvatskoj tvrdnji i engleskom pravnom tekstu. Ova provjera obuhvaća samo dio brojeva i razlomaka te sama ne potvrđuje iznos ili smisao propisa.

## Razvojno mjerenje

Od 773 ocjene njih 338 nema zaseban izvor. Za 78 dodatnih veza koje su našli agenti parser nije izdvojio odgovarajući citat, a za još deset nije pronađen odlomak u izvoru. Preostalo je 347 veza s ulomkom, od kojih je 328 ranije označeno potkrijepljenima.

| Postupak | Izdvojene potkrijepljene veze | Odziv | Slaganje među kandidatima | Rizične stavke zadržane za pregled |
|---|---:|---:|---:|---:|
| Raniji profil i pravila | 42/328 | 12,8 % | 42/42 | 14/14 |
| Dopunjeni profil i pravila | 59/328 | 18,0 % | 59/59 | 14/14 |

Od 59 kandidata njih 37 dolazi iz jakog signala modela zaključivanja, 20 iz kombiniranog rangiranja i dva iz preklapanja teksta. Rizične stavke obuhvaćaju 13 djelomično potkrijepljenih veza i jednu neprovjerenu. Za njih četiri predložen je prioritetni pregled, za pet pregled konteksta i za pet pregled teksta bez citata.

Oznake se odnose na vezu odlomka i izvora. Slaganje s njima ne jamči da baš izdvojena rečenica dokazuje svaku tvrdnju. Pragovi su prilagođeni nakon pregleda ovog skupa. Uz samo šest radova i malo primjera pogrešaka rezultati su razvojni. Za neovisnu procjenu potrebni su novi radovi i više primjera proturječja. Nakon promjene teksta ranije se oznake ne smiju prenijeti bez ponovnog pregleda.

Pri provjeri na dodatnim radovima pronađena su zaglavlja časopisa i isprepleteni stupci koje su modeli pogrešno predlagali kao potporu. Takve izvatke šaljemo na pregled. Za doslovno podudaranje uspoređuje se cijeli slijed riječi i brojki uz spajanje prijeloma riječi na kraju retka. Razvojne brojke uključuju te dorade.
