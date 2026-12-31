#!/usr/bin/env python3
"""Read FPZG thesis PDFs locally. No OCR, lookup, review labels or invented fields.

python fpzg_manuscript.py input_dir output_dir

The adjacent output_dir-stats.json records extraction gaps, not verification.
The original reference lines are kept in the literature section even when no
author, year, title or identifier can be recovered. The four body roles group
original chapters for the manuscript reader and are not author annotations.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from statistics import median
import unicodedata


ROLES = (
    ('Uvod', 'uvod'), ('Teorijski okvir', 'teorija'), ('Analiza', 'analiza'),
    ('Zaključak', 'zakljucak'), ('Literatura', 'literatura'), ('Sažetak', 'sazetak'),
    ('Ključne riječi', 'kljucne_rijeci'), ('Summary', 'summary'),
)
HEADINGS = {
    'uvod': r'uvod(?:ne napomene)?',
    'zakljucak': r'(?:[\w ,–-]{1,60} i )?zaključ(?:ak|ci|na razmatranja|ne riječi|ne napomene)',
    'literatura': r'(?:(?:popis|pregled) )?(?:(?:korištene|upotrijebljene) )?'
                  r'(?:literatur[ae](?: i izvor[ai])?|(?:korištenih |korišteni )?izvor[ai](?: i literatur[ae])?|'
                  r'[A-Z][.)] (?:knjige(?: i znanstveni članci)?|internet|dokumenti|članci|izvori)|primarni izvori|sekundarni izvori|internetski izvori|mrežni izvori|bibliografija|references)',
    'sazetak': r'sažetak(?: rada| na hrvatskom jeziku)?',
    'summary': r'abstract|summary|sažetak na engleskom jeziku',
    'appendix': r'prilozi|prilog(?: [A-Z0-9]+(?:[.:)] .+)?)?|dodaci|dodatak(?:\s*:\s*.+)?|anketni upitnik|zahvale?',
}
PART = re.compile(r'^(?:(?:\d+(?:\.\d+)*[.)]?\s*|[IVXL]+[.)]\s*|[IVXL]+\s+))?(.+?)\s*[:.]?$', re.I)
CHAPTER = re.compile(r'^([1-9]\d?)[.)]\s*([A-ZŠČĆŽĐ].*)')
KEYWORDS = re.compile(r'^ključne\s+riječi\s*[:–-]?\s*(.*)$', re.I)
YEAR = re.compile(r'\(\s*(?:(?:[12]?\d|3[01])\.\s*(?:0?[1-9]|1[0-2])\.\s*)?((?:1[5-9]|20)\d{2}[a-z]?|b\.\s*g\.|n\.\s*d\.)'
                  r'(?:\s*[,;]\s*[^)]{1,36})?\s*\.?\s*\)', re.I)
BARE_YEAR = re.compile(r'(?:,\s*|\.\s+)((?:1[5-9]|20)\d\d[a-z]?)\s*[.:,]\s+', re.I)
# A wrapped date ("18. kolovoza 2021.") is not a new numbered source.
MONTH = r'(?:siječnja|veljače|ožujka|travnja|svibnja|lipnja|srpnja|kolovoza|rujna|listopada|studenoga|prosinca)'
PREFIX = re.compile(r'^(?!(?:[12]?\d|3[01])\.\s*(?i:' + MONTH + r'\b|\d{1,2}\.\s*\d{4}))'
                    r'(?:(?:\[\d+\]|\d{1,3}[.)])(?:\s+|(?=[A-ZČĆĐŠŽ]))|[•●▪-]\s+)')
URL = re.compile(r'(?:https?://|\bwww\.)[^\s<>"“”]+', re.I)
DOI = re.compile(r'(?<!\w)10\.\d{4,9}/[-._;()/:A-Z0-9]+', re.I)


def compact(text):
    return ' '.join(text.split())


def clean_page(page):
    # Some older Croatian fonts map ž onto ţ in the text layer.
    page = unicodedata.normalize('NFC', page).replace('\u00ad', '').translate(
        str.maketrans({'ţ':'ž', 'Ţ':'Ž'}))
    lines = page.strip().splitlines()
    for pos in (-1, 0):
        if lines and re.fullmatch(r'\s*[-–]?\s*(?:\d{1,3}|[ivxIVX]{1,6})\s*[-–]?\s*', lines[pos]):
            lines.pop(pos)
    return '\n'.join(lines).strip()


def heading(line):
    if not line or len(line) > 110 or re.search(r'…|\.{2,}', line):
        return None
    match = PART.fullmatch(line)
    if match:
        for role, pattern in HEADINGS.items():
            if re.fullmatch(pattern, match[1], re.I):
                return role
    return None


def join_lines(lines):
    # Preserve ordinary hyphens, including those inside split URLs.
    out = ''
    for line in lines:
        if not line:
            continue
        glue = bool(re.search(r'[-/=?&#_]$|\b10\.\d{4,9}/$', out)) or out.endswith('://')
        if URL.search(out) and (re.search(r'%[\da-fA-F]?$',out) or
                                re.match(r'(?:%[\da-fA-F]{2}|\w+%[\da-fA-F]{2})',line)
                                or ('#:~:text=' in out and re.match(r'\w+\.(?: |$)',line))):
            glue = True
        if re.match(r'(?i)\(?(?:pristupljeno|preuzeto|accessed|retrieved)\b',line):
            glue = False
        out += ('' if not out or glue else ' ') + line
    return out


def paragraphs(lines):
    result, acc = [], []
    width = median([len(line) for line in lines if len(line)>50] or [0])
    def flush():
        if acc:
            result.append(join_lines(acc))
            acc.clear()
    for line in lines:
        if not line:
            flush()
        elif CHAPTER.match(line) or (line.isupper() and len(line)<120):
            flush()
            result.append(line)
        else:
            # Infer a paragraph break only after a short, sentence-final
            # typeset line. No heuristic splitting inside the bibliography.
            if (acc and len(acc[-1]) < .8*width and re.search(r'[.!?][”»)]?$',acc[-1])
                    and line[0].isupper()):
                flush()
            acc.append(line)
    flush()
    return '\n\n'.join(result)


# Author names followed by a colon in older book lists.
NAME_COLON = re.compile(r"^([A-ZČĆĐŠŽ][\w.'’-]*(?:,? [A-ZČĆĐŠŽ][\w.'’-]*){1,8})\s*:\s*(?=[A-ZČĆĐŠŽ])")


def split_entries(lines):
    """Use item starts, not page boundaries. Keep unresolved blocks visible."""
    # Some PDFs have a page range and next author's name on the same line.
    lines = [part for line in lines for part in re.split(
        r'(?<=\d\.)(?<!^\d\.)(?<!^\d\d\.)(?<!^\d\d\d\.)(?=[A-ZČĆĐŠŽ][\w-]+, [^()]{1,130}\(\d{4}[a-z]?\))', line)]
    lines = ['' if line in ('INTERNET','KNJIGE','ČLANCI') else line for line in lines]
    indices = [i for i,line in enumerate(lines) if line]
    starts = set()
    numbered = False
    for j,i in enumerate(indices):
        line = lines[i]
        if PREFIX.match(line):
            numbered = True
            starts.add(i)
            continue
        if not j or not lines[i-1]:
            numbered = False
        if numbered:
            # Numbered entries can repeat dates in a journal or URL suffix.
            continue
        if NAME_COLON.match(line) and j and re.search(r'(?:19|20)\d\d\.?$',lines[indices[j-1]]):
            starts.add(i)
            continue
        if URL.match(line) and j and any(URL.search(l) for l in lines[max(starts,default=0):i]):
            starts.add(i)
            continue
        # A Chicago title can continue after a blank layout line. Require
        # an unfinished byline and a lower-case continuation ending in a year.
        if (j and not lines[i-1] and line[0].islower() and NAME_COLON.match(lines[indices[j-1]])
                and not re.search(r'[.!?]$',lines[indices[j-1]])
                and re.search(r'[,;] *(?:19|20)\d\d\.?$',line) and not URL.search(line)):
            continue
        # A long list of authors can wrap just before the parenthesised year.
        test = line
        if j+1 < len(indices) and indices[j+1] == i+1:
            nxt = lines[i+1]
            if YEAR.match(nxt) or (line.endswith((',', ' i', '&')) and YEAR.search(nxt)):
                test += ' '+nxt
        m = YEAR.search(test) or BARE_YEAR.search(test)
        if m and m.start() and not URL.search(test[:m.start()]) and not re.match(r'^\d',line):
            starts.add(i)
        elif (not j or not lines[i-1]) and not re.match(r'^\d',line):
            # A blank-separated entry without a date still counts. A line
            # at the top of a new page may continue the previous citation.
            starts.add(i)
    result, acc = [], []
    for i in indices:
        if i in starts and acc:
            result.append(join_lines(acc))
            acc = []
        acc.append(lines[i])
    if acc:
        result.append(join_lines(acc))
    return result


def trim_identifier(token):
    token = token.rstrip('.,;:»”')
    while token.endswith((')',']')) and token.count(token[-1]) > token.count('(' if token[-1]==')' else '['):
        token = token[:-1]
    return token


def parse_entry(raw, number):
    text = PREFIX.sub('',raw)
    text = re.sub(r'(?i)[,;](?=pristupljeno|accessed)', ' ', text)
    url = URL.search(text)
    doi = DOI.search(text)
    identifier = ''
    if doi:
        identifier = 'https://doi.org/'+trim_identifier(doi[0])
    elif url:
        identifier = trim_identifier(url[0])
        if identifier.lower().startswith('www.'):
            identifier = 'https://'+identifier
    body = text[:min([m.start() for m in (url,doi) if m] or [len(text)])]
    body = re.sub(r'(?i)\bdoi\s*:\s*$', '', body).strip()
    # Publication year at the end of a Chicago-style reference is
    # distinct from an access date or a year in a URL slug.
    trailing = re.search(r'[,;]\s*((?:1[5-9]|20)\d\d[a-z]?)\.?(?:,\s*\w+)?$',body)
    match = YEAR.search(body) or BARE_YEAR.search(body)
    author = year = title = venue = ''
    if trailing and not match:
        # Fused given and family names in a scanned byline. Keep a single
        # internal capital and require a title, publisher and terminal date.
        body = re.sub(r"^([A-ZČĆĐŠŽ][a-zčćđšž]{2,})([A-ZČĆĐŠŽ][a-zčćđšžäöü]{3,})(?=:\s+[A-ZČĆĐŠŽ][^,]+,\s*[^,]+,)",
                      r"\1 \2", body)
    name = NAME_COLON.match(body)
    final_year = re.search(r'[, ]((?:1[5-9]|20)\d\d)\.?$',body)
    if name and final_year and not YEAR.search(body) and not re.search(r'\w\w\.',name[1]):
        author,year = name[1],final_year[1]
        title,_,venue = body[name.end():final_year.start()].partition(', ')
    elif trailing and not YEAR.search(body):
        year = trailing[1]
        entry = body[:trailing.start()]
        byline = re.match(r'^(.{2,145}?)\.\s*(?=[„“\"A-ZŠČĆŽĐ])(.+)$',entry)
        if byline and ',' in byline[1]:
            author,title = byline.groups()
            title = title.strip()
            quoted = re.match(r'^[„“\"](.+?)[“”\"](?:,|\s|$)',title)
            if quoted:
                venue = title[quoted.end():].strip(' ,')
                title = quoted[1]
            elif '. ' in title:
                title, venue = title.split('. ',1)
        else:
            title = entry
    elif match and match.start():
        author = body[:match.start()].strip(' ,;')
        if ',' not in author and not re.search(r'\b[A-Z]\.$', author):
            author = author.rstrip('.')
        year = compact(match[1])
        title = body[match.end():].lstrip('. ,:–-')
        # Separate the first complete title from journal/publisher details.
        # Preserve internal years, initials, abbreviations and question marks.
        for end in re.finditer(r'([.?!])\s+(?=[A-ZŠČŽĆĐÜÖÄÉ])', title):
            before = title[:end.start()]
            if re.search(r'\b(?:[A-Z]|dr|prof|br|sv|ur|str|izd|st|\d{4})$',before):
                continue
            venue = title[end.end():].strip()
            title = title[:end.start()+(end[1]!='.')]
            break
        title = title.rstrip(' .')
    elif url:
        # Keep printed outlet names and article descriptions. A bare URL
        # supplies neither a publication date nor a named author.
        heading_text = body.strip(' ,')
        outlet = re.fullmatch(r'([\w-]+(?:\.[\w-]+)+)(?:\s+(.+))?',heading_text)
        if outlet:
            author = outlet[1]
            title = outlet[2] or ''
        else:
            title = heading_text
        tail = re.split(r'(?i)pristupljeno|accessed|retrieved',text[url.end():],1)[0].strip('., ')
        if tail and (post := YEAR.search(tail)):
            year = post[1]
            if tail[:post.start()].strip():
                author = tail[:post.start()].strip()
    source = dict(id=f'src-{number}', authors=author, title=title, year=year, urlOrDoi=identifier)
    if venue:
        source['venue'] = venue
    return source


def split_body(lines, warnings, contents=()):
    candidates = []
    for i,line in enumerate(lines):
        if not line or len(line)>135 or re.search(r'…|\.{2,}',line):
            continue
        m = CHAPTER.match(line)
        if m or line in contents or (line.isupper() and len(line)>8 and (not i or not lines[i-1])):
            candidates.append((i,m[2] if m else line))
    if not candidates:
        warnings.append('body_chapters_unresolved')
        return [lines, [], []]
    theory = candidates[0][0]
    analysis = next((i for i,h in candidates if re.search(
        r'^(?:dizajn istraživanja|metodolog|metode\b|empirij|analiz|rezultati|istraživanj|studija slučaja|'
        r'komparativna analiz)', h, re.I)), None)
    if analysis is None and len(candidates)>1:
        analysis = candidates[1][0]
        warnings.append('analysis_boundary_inferred')
    if analysis is None:
        analysis = len(lines)
    return [lines[:theory], lines[theory:analysis], lines[analysis:]]


def extract(text, fallback_title=''):
    pages = [clean_page(p) for p in text.rstrip('\f').split('\f')]
    if not any(pages):
        raise ValueError('no text layer, OCR required')
    warnings = []
    title = fallback_title
    if re.search(r"(?i)degree grantor|trajna poveznica|master.s thesis",pages[0]):
        header = re.split(r"(?im)^(?:master.s thesis|bachelor.s thesis|degree grantor|trajna poveznica)",pages[0],1)[0].strip()
        title = compact(re.split(r'\n\s*\n',header,1)[0]) or fallback_title
    else:
        warnings.append('title_from_filename')
    lines = []
    for page in pages:
        if not page:
            continue
        if lines and re.search(r'[.!?][”»)]?$',lines[-1]):
            lines.append('')
        lines.extend(compact(line) for line in page.splitlines())
    markers = [(i,kind) for i,line in enumerate(lines) if (kind := heading(line))]
    # A bibliography subheading in the main text can also be called "Izvori".
    # Prefer the rear bibliography when a conclusion exists.
    conclusion = next((i for i,role in markers if role=='zakljucak'),None)
    if conclusion is not None and any(i>conclusion and r=='literatura' for i,r in markers):
        markers = [(i,r) for i,r in markers if r!='literatura' or i>conclusion]
    # A contents page can repeat all chapter names without dotted leaders.
    # A second introduction after a bibliography marker restarts the body.
    intros = [i for i,role in markers if role=='uvod']
    start = intros[0] if intros else None
    if len(intros)>1:
        for index in intros[1:]:
            if (any(start<i<index and r in ('zakljucak','literatura') for i,r in markers)
                    and any(i>index and r in ('zakljucak','literatura') for i,r in markers)):
                start = index
                warnings.append('skipped_contents')
        if start != intros[0]:
            markers = [(i,r) for i,r in markers if i>=start]

    if start is None:
        warnings.append('missing_intro')
        start = -1
    end = next((i for i,role in markers if i>start and role in
                ('zakljucak','literatura','sazetak','summary','appendix')),len(lines))
    contents = {m[1].strip() for line in lines[:max(0,start)]
                if (m := re.fullmatch(r'(.{4,130}?)(?:\.{3,}|…+)\s*\d+',line))}
    parts = dict(zip(('uvod','teorija','analiza'), split_body(lines[start+1:end],warnings,contents)))
    for (i,role),(j,_) in zip(markers,markers[1:]+[(len(lines),None)]):
        if role in ('uvod','appendix') or (i<start and role not in ('sazetak','summary')):
            continue
        block = lines[i+1:j]
        if role=='sazetak':
            kw = next((n for n,l in enumerate(block) if KEYWORDS.match(l)),None)
            if kw is not None:
                parts['kljucne_rijeci'] = [KEYWORDS.match(block[kw])[1],*block[kw+1:]]
                block = block[:kw]
        group = parts.setdefault(role,[])
        if group:
            group.append('')
        group.extend(block)
    entries = split_entries(parts.get('literatura',[]))
    sources = [parse_entry(raw,i) for i,raw in enumerate(entries,1)]
    sections = []
    for h,role in ROLES:
        content = '\n\n'.join(entries) if role=='literatura' else paragraphs(parts.get(role,[]))
        if not content:
            warnings.append('empty_'+role)
        sections.append(dict(title=h,role=role,text=content))
    manuscript = dict(title=title,researchQuestion='',thesis='',sections=sections,sources=sources)
    incomplete = {s['id']:[k for k in ('authors','title','year','urlOrDoi') if not s[k]] for s in sources}
    stats = dict(pages=len(pages),warnings=warnings,sections={s['role']:len(s['text'].split()) for s in sections},
                 sources=len(entries), parsed=sum(bool(s['year'] and s['authors'] and s['title']) for s in sources),
                 identifiers=sum(bool(s['urlOrDoi']) for s in sources),
                 dois=sum(s['urlOrDoi'].startswith('https://doi.org/') for s in sources),
                 missing={k:v for k,v in incomplete.items() if v},
                 markers=[dict(role=r,line=lines[i]) for i,r in markers])
    return manuscript,stats


def body_digest(text):
    """Repository cover sheets change with the download date and repository ID."""
    first, separator, body = text.partition('\f')
    if not separator or not re.search(r'Trajna poveznica|Permanent link',first,re.I):
        body=text
    normalized=unicodedata.normalize('NFKC',compact(body)).casefold()
    if not normalized:
        raise ValueError('no text after repository cover')
    return hashlib.sha256(normalized.encode('utf8')).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputdir',type=Path)
    parser.add_argument('outputdir',type=Path)
    args = parser.parse_args()
    inputs = sorted(p for p in args.inputdir.iterdir() if p.is_file() and p.suffix.lower()=='.pdf')
    if not inputs:
        parser.error('no PDF files found')
    out = args.outputdir.resolve()
    if len({p.stem for p in inputs}) != len(inputs):
        parser.error('duplicate PDF stems')
    out.mkdir(parents=True,exist_ok=True)
    stats = {}
    seen = {}
    failed = False
    for pdf in inputs:
        try:
            result = subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(pdf.resolve()),'-'],
                                    capture_output=True,check=True,timeout=90)
            text=result.stdout.decode('utf-8')
            digest=body_digest(text)
            manuscript,metrics = extract(text,pdf.stem)
            metrics['bodySha256']=digest
            if digest in seen:
                metrics['duplicateBody']=seen[digest]
                metrics['warnings'].append('duplicate_body')
                stats[seen[digest]]['warnings'].append('duplicate_body')
                failed=True
            else:
                seen[digest]=pdf.name
            (out/(pdf.stem+'.json')).write_text(json.dumps(manuscript,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            stats[pdf.name] = metrics
        except (ValueError,OSError,subprocess.SubprocessError) as err:
            stats[pdf.name] = {'error':str(err)}
            failed = True
    stats_path = out.with_name(out.name+'-stats.json')
    stats_path.write_text(json.dumps(stats,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(stats_path)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
