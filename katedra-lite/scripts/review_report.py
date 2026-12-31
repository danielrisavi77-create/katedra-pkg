"""Generate private review tables, never production approvals."""
import argparse
import csv
import json
from pathlib import Path
from collections import Counter

REASONS = {
    'unit_context_not_found':'provjeriti veličinu i jedinicu',
    'comparison_direction_mismatch':'provjeriti smjer usporedbe',
    'year_context_not_found':'provjeriti godinu podatka',
    'baseline_context_not_found':'provjeriti polazište promjene',
    'causal_overreach':'povezanost prepričana kao uzrok',
    'polarity_shift':'provjeriti negaciju',
    'scope_expansion':'provjeriti generalizaciju',
    'certainty_shift':'provjeriti stupanj sigurnosti',
    'trend_reversal':'provjeriti smjer promjene',
    'partial_paraphrase':'modeli podupiru samo dio rečenica',
    'incomplete_paraphrase':'nema suglasnosti za sve rečenice',
    'ambiguous_source':'više izvora istog autora i godine',
    'unlocated_search':'trag pretrage bez lokatora',
    'multiple_citations':'više citata',
    'no_lexical_overlap':'nema podudaranja riječi u pretrazi',
    'numbers_not_found':'broj iz odlomka nije nađen u dijelu izvora',
    'possible_negation_mismatch':'provjeriti negaciju',
    'secondary_anchor':'provjeriti uži lokator',
    'running_margin_label':'oznaka stranice iz zaglavlja ili podnožja',
    'subdivision_needs_review':'provjeriti stavak ili točku',
    'universal_claim':'opća tvrdnja',
    'frequency_claim':'tvrdnja o učestalosti',
    'html_page_marker':'oznaka stranice u HTML-u',
    'percentage_context_not_found':'provjeriti kontekst postotka',
    'unparsed_locator':'neprepoznat lokator',
    'causal_claim':'tvrdnja o uzroku',
    'section_instead_of_article':'odjeljak umjesto članka',
    'strong_inference':'jak zaključak',
    'ambiguous_article':'više članaka s istim brojem',
    'bracketed_page_gap':'praznina u oznakama stranica',
    'printed_page_not_found':'nema otisnute oznake stranice',
    'amendment_needs_review':'provjeriti izmjenu propisa',
    'article_not_found':'nema članka',
    'garbled_text':'nečitljiv tekst',
    'inferred_opening_leaf':'neoznačen prvi list',
}
LABELS = {'neutral':'neodređen odnos','uncertain':'niska sigurnost','contradiction':'moguće proturječje',
          'entailment':'moguća potpora','disabled':'model isključen','no_pair':'nema ulomka',
          'garbled':'nečitljiv tekst','too_long':'predugo za model'}
STATUS = {'verified':'potvrđeno','needs_review':'za pregled','conflict':'nesklad','blocked':'blokirano'}
def cell(v):
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):
        return "'"+v
    return v


def compare_discovery(results, discovery, previous, prior_discovery):
    """Compare the exact earlier cohort. Reject changed labels, missing IDs and duplicates."""
    def indexed(pairs):
        rows = {}
        for key, value in pairs:
            if key in rows:
                raise ValueError('duplicate discovery entry')
            rows[key] = value
        return rows

    def decisions(works):
        return indexed(((w['name'], d['id']), d) for w in works for d in w['discovery'])

    old = decisions(previous)
    new = decisions(results)
    catalog = indexed(((r['work'], r['id']), r) for r in discovery)
    original = indexed(((r['work'], r['id']), r) for r in prior_discovery)
    if not old.keys() == new.keys() == catalog.keys() == original.keys():
        raise ValueError("unmatched discovery cohort")
    reasons = dict(registry_required="Potrebna je potvrda registra ili izdanja",
                   multiple_identities="Više mogućih izdanja ili identiteta",
                   year_mismatch="Razlika u godini", author_mismatch="Razlika u autorima",
                   title_mismatch="Razlika u naslovu", insufficient_title="Prekratak naslov",
                   reconstructed_metadata="Podaci rekonstruirani iz reference",
                   registry_conflict="Neslaganje s registrom", registry_missing="Nedostaje zapis registra")
    report = []
    for key, first in original.items():
        row = catalog[key]
        if any(first[k] != row[k] for k in ('authors','title','year')):
            raise ValueError('source metadata changed')
        if not first['candidates'] or old[key]['status'] in ('linked','catalog_only'):
            continue
        dec = new[key]
        doi = dec.get('doi')
        url = ('https://doi.org/'+doi) if doi else dec.get('url')
        status = dec['status']
        candidates = row['candidates']
        hit = next((h for h in candidates if h['url']==(dec.get('workUrl') or url)),None)
        if status in ('linked','catalog_only') and not hit:
            raise ValueError('selected candidate missing')
        if not hit:
            hit = next((h for h in candidates if h.get('issueEvidence')), candidates[0] if candidates else {})
        coords = hit.get('issueEvidence') or {}
        reason = dec.get('reason') or row.get('reason')
        action = {'linked':'DOI prošao provjeru registra','catalog_only':'Samo poveznica na katalog'}.get(
            status,reasons.get(reason,'Potreban ručni pregled'))
        report.append([Path(key[0]).stem,key[1],action,row['authors'],row['year'],row['title'],
                       url,hit.get('url'),hit.get('authors'),hit.get('year'),hit.get('title'),
                       coords.get('journal'),coords.get('volume'),coords.get('pages'),len(candidates)])
    return report


def review_candidate_documents(results, discovery, documents, manuscripts):
    """Report unbound PDF candidates separately. Never let a suggestion provide claim evidence."""
    from manuscript_audit import valid_document
    from document_identity import check_identity
    source_rows = {(p.name,s['id']):s for p in manuscripts.glob('*.json')
                   for s in json.loads(p.read_text(encoding="utf-8"))['sources']}
    pending = {(w['name'],d['id']) for w in results for d in w['discovery'] if d['status']=='unresolved'}
    for row in discovery:
        key = row['work'],row['id']
        if key not in pending:
            continue
        src = source_rows[key]
        if any(str(src.get(k) or '') != row[k] for k in ('title','authors','year')):
            raise ValueError('stale document suggestion')
        for candidate in row['candidates']:
            doi = (candidate.get('doi') or '').lower()
            doc = documents.get('https://doi.org/'+doi)
            if not doi or not doc or doc.get('kind')!='PDF' or not valid_document(doc):
                continue
            proposed = dict(src,doi=doi,urlOrDoi='https://doi.org/'+doi)
            check = check_identity(proposed,doc)
            yield [Path(key[0]).stem,key[1],row['title'],doi,doc['url'],len(doc['pages']),
                   STATUS.get(check['status'],check['status']),' • '.join(check['reasons']),doc['sha256']]


def report(results, manuscripts, out, changes=None, candidates=None):
    out.mkdir(exist_ok=True,parents=True)
    def table(name, header, rows):
        with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            writer = csv.writer(f, delimiter=';')
            writer.writerow(header.split('|'))
            writer.writerows([cell(v) for v in row] for row in rows)
    if candidates is not None:
        table('nepovezani-dokumenti','Rad|Izvor|Naslov|Predloženi DOI|Adresa PDF-a|Listovi|Identitet kandidata|Razlozi za pregled|SHA-256',candidates)
    if changes is not None:
        table('ponovna-provjera','Rad|Izvor|Odluka|Autor|Godina|Naslov|Dodana adresa|Kandidat za usporedbu|Autori kandidata|Godina kandidata|Naslov kandidata|Podudarni časopis|Svezak|Stranice|Broj kandidata',changes)
    refs,checks,risks,counts = [],[],[],[]
    for work in results:
        name = work['name']
        if Path(name).name != name or not name.endswith('.json'):
            raise ValueError('invalid filename')
        paper = json.loads((manuscripts/name).read_text(encoding='utf8'))
        sources = {x['id']:x for x in paper['sources']}
        for decision in work.get('discovery') or []:
            if decision.get('status') in ('linked', 'catalog_only'):
                src = sources[decision['id']]
                if not any(src.get(k) for k in ('urlOrDoi', 'url', 'doi')):
                    src['urlOrDoi'] = decision['url'] if decision['status']=='catalog_only' else 'https://doi.org/' + decision['doi']
        key = Path(name).stem
        identities = {s['id']:s for s in work['identities']}
        by_line = {q['p']:q for q in work['queue']}
        stats = Counter()
        for i,s in identities.items():
            src = sources[i]
            proof = s.get('documentAudit') or {}
            pkg = s['packageIdentity']
            verdict = 'potvrđeno' if s['agreed'] else 'za pregled'
            stats['before']+=s['registryVerified']
            stats['after']+=s['agreed']
            fields = [('titleMatch','naslov'),('authorMatch','autor'),('yearMatch','godina'),
                      ('issueMatch','broj izdanja'),('doiMatch','DOI')]
            missing = [label for f,label in fields if proof.get(f) is False]
            if proof.get('editionAmbiguous'):
                missing.append('inačica')
            reg = s.get('verification') or {}
            if reg.get('method') == 'crossref' and not s['registryVerified']:
                missing.append('nesklad s Crossrefom')
            if not proof:
                missing.append('nedostaje dokument')
            refs.append([key,i,src.get('authors'),src.get('year'),src.get('title'),verdict,
                         'da' if s['registryVerified'] else 'ne',STATUS.get(proof.get('status'),'nema'),
                         STATUS.get(pkg['status'],'nema'),', '.join(missing),' '.join(pkg['reasons']),
                         src.get('urlOrDoi'),proof.get('evidenceUrl'),proof.get('sha256')])
        for c in work['checks']:
            q = by_line[c['p']]
            attached = any(x['citationId']==c['id'] for x in q['claim']['support'])
            stats['located']+=attached
            label = c['inference']['label']
            if attached:
                stats[label]+=1
            issues = [REASONS.get(r,r) for r in c['reasons']]
            if not attached:
                issues.append('nepotvrđena veza s tekstom')
            checks.append([key,c['p'],c['id'], 'da' if attached else 'ne',c['locator'],
                           ', '.join(map(str,c['physical_pages'])),LABELS.get(label,label),
                           ' • '.join(issues),', '.join(map(str,c['missing_numbers'])),
                           c['claim'],c['excerpt'],c.get('url'),(c.get('searchLead') or {}).get('text'),
                           q['claim']['text'],c.get('sha256'),
                           LABELS.get(c.get('secondInference',{}).get('label'),'bez druge procjene')])
        for q in work['queue']:
            if 'uncited_risk' in q['flags'] or 'unmatched' in q['flags']:
                risks.append([key,q['p'],'nepovezani navod' if 'unmatched' in q['flags'] else 'moguća činjenična tvrdnja ili naslov',q['claim']['text']])
        counts.append([key,paper['title'],len(sources),stats['before'],stats['after'],len(work['checks']),
                       stats['located'],len(work['checks'])-stats['located'],stats['entailment'],
                       stats['contradiction'],stats['neutral'],stats['uncertain'],stats['garbled']+stats['too_long']+stats['disabled']])
    rh='Rad|Izvor|Autor|Godina|Naslov|Zajednička ocjena identiteta|Registar|Dokument u Katedri|Dokument u paketu|Provjeriti u Katedri|Nalaz paketa|Adresa zapisa|Pregledana adresa|SHA-256'
    ch='Rad|Odlomak|Izvor|Izvadak povezan|Lokator|Listovi PDF-a|Procjena modela|Upozorenja|Brojevi za pregled|Tekst za usporedbu|Kandidat iz dokumenta|Dokument|Trag pretrage izvan razriješenog lokatora|Cijeli odlomak|SHA-256|Druga procjena'
    reviews, signals = [], []
    labels = {'priority_review':'provjeriti dokaz', 'context_review':'pročitati širi kontekst',
              'support_candidate':'moguća potpora', 'uncited_review':'provjeriti treba li izvor',
              'interpretation_candidate':'moguća interpretacija'}
    for work in results:
        key = Path(work['name']).stem
        for s in work['identities']:
            review = s.get('reviewedEvidence') or {}
            state = review.get('status')
            if not state:
                continue
            reviews.append([key,s['id'],{'reviewed':'potvrđeno pregledom','invalid':'nevaljan zapis',
                            'partial':'djelomično','conflict':'nesklad'}[state],
                            ' • '.join(review['reasons']), 'da' if s['agreed'] else 'ne'])
        for r in work['checks']+work.get('uncitedReview',[]):
            t = r.get('triage',r)
            if t.get('label') in labels:
                signals.append([key,r['p'],r.get('id','bez citata'),labels[t['label']],
                                ' • '.join(REASONS.get(f, f) for f in t['flags']),r.get('locator',''),r.get('claim','')])
    # Multiple bibliographic IDs may point to the same words. Preserve the IDs but count pairs separately.
    for w in results:
        if 'coverage' not in w:
            continue
        bound = {(q['p'],s['citationId']) for q in w['queue'] for s in q['claim'].get('support',[])}
        unique = {(r['paragraphHash'],r['excerptHash']) for r in w['checks'] if (r['p'],r['id']) in bound}
        if w['coverage'].get('uniquePairs',len(unique)) != len(unique):
            raise ValueError('inconsistent unique pair count')
        w['coverage']['uniquePairs']=len(unique)
    if results and all('coverage' in w for w in results):
        fields = ['sources','withLocator','verified','links','excerpts','uniquePairs','supportCandidates','unmatchedParagraphs']
        table('pokrivenost','Rad|Izvori|S adresom ili DOI|Potvrđeni izvori|Veze|Povezani ulomci|Različiti parovi teksta|Moguća potpora|Odlomci s nerazriješenim citatima',
              [[Path(w['name']).stem]+[w['coverage'][k] for k in fields] for w in results])
    if results and all('searchLeads' in w.get('coverage', {}) for w in results):
        table('pronadeni-tekstovi','Rad|Izvori s tekstom|Ulomci s lokatorom|Tragovi bez lokatora|Usporedbe oba modela',
              [[Path(w['name']).stem]+[w['coverage'][k] for k in ('withDocument','excerpts','searchLeads','dualEvaluations')]
               for w in results])
        leads = {(Path(w['name']).stem,q['p'],i) for w in results for q in w['queue'] for i in q.get('searchLeadIds',[])}
        table('tragovi-bez-lokatora',ch,[r for r in checks if tuple(r[:3]) in leads])
    if reviews:
        table('provjere-zapisa','Rad|Izvor|Rezultat pregleda|Razlozi|Potvrda bez prethodnog pregleda',reviews)
    if signals:
        table('semantika','Rad|Odlomak|Izvor|Preporuka za pregled|Upozorenja|Lokator|Izdvojena tvrdnja',sorted(signals))
    table('izvori',rh,refs)
    table('otvoreni-izvori',rh,[r for r in refs if r[5]!='potvrđeno'])
    table('tvrdnje',ch,checks)
    table('moguca-proturjecja',ch,[r for r in checks if LABELS['contradiction'] in (r[6],r[-1])])
    table('nedostaje-ulomak',ch,[r for r in checks if r[3]=='ne'])
    table('bez-citata','Rad|Odlomak|Signal|Tekst',risks)
    table('pregled','Rad|Naslov|Izvori|Registar|S dokumentima|Veze|Ulomci|Bez ulomka|Moguća potpora|Moguće proturječje|Neodređeno|Niska sigurnost|Ostalo',counts)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('input','manuscripts','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--compare',nargs=3,type=Path,metavar=('DISCOVERY','PRIOR_AUDIT','PRIOR_DISCOVERY'))
    p.add_argument('--candidate-documents', type=Path)
    args = p.parse_args()
    if args.candidate_documents and not args.compare:
        p.error('--candidate-documents requires --compare')
    results = json.loads(args.input.read_text(encoding='utf8'))['results']
    changes = None
    if args.compare:
        discovery,previous,prior = [json.loads(path.read_text(encoding='utf8')) for path in args.compare]
        changes = compare_discovery(results,discovery,previous['results'],prior)
    candidates = None
    if args.candidate_documents:
        candidates = review_candidate_documents(results,discovery,json.loads(args.candidate_documents.read_text(encoding="utf-8")),args.manuscripts)
    report(results,args.manuscripts,args.out,changes,candidates)
