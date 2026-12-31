"""Build offline evidence from an operator-selected, hash-pinned local download manifest."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.title = False
        self.parts, self.heading, self.meta = [], [], {}

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript', 'template'):
            self.skip += 1
        if tag == 'title':
            self.title = True
        if tag == 'meta':
            data = dict(attrs)
            key = (data.get('name') or data.get('property') or '').lower()
            value = data.get('content')
            if key and value:
                self.meta[key] = (self.meta[key] + '; ' if key in self.meta else '') + value
        if tag in ('p','br','div','li','tr','h1','h2','h3','article'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript', 'template'):
            self.skip = max(0, self.skip - 1)
        if tag == 'title':
            self.title = False

    def handle_data(self, data):
        if not self.skip:
            (self.heading if self.title else self.parts).append(data)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def extract(root, url, record):
    path = (root / record['file']).resolve()
    if not path.is_relative_to(root.resolve()) or path.stat().st_size > 32*1024*1024:
        raise ValueError('invalid snapshot path or size')
    if urlsplit(url).scheme != 'https' or record.get('status') != 200:
        raise ValueError('invalid origin or response')
    data = path.read_bytes()
    if digest(data) != record['sha256']:
        raise ValueError('changed bytes')
    pages = []
    ocr = {}
    if data.startswith(b'%PDF-'):
        kind = 'PDF'
        def run(*cmd):
            return subprocess.run([*cmd,'-'],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  check=True,timeout=50).stdout.decode('utf-8','replace')
        meta = {k.strip().lower(): v.strip() for k,v in re.findall(r'^([^:\n]+):(.*)$',run('pdfinfo'),re.M)}
        title = meta.get('title','')
        raw = subprocess.run(['pdftotext','-layout','-','-'],input=data,capture_output=True,check=True,timeout=90)
        pages = raw.stdout.decode('utf8','replace').removesuffix('\f').split('\f')
        from scan_ocr import recover
        ocr = recover(data,pages)
        text = '\f'.join(pages)
    elif record['kind']=='HTML':
        kind = 'HTML'
        parser = VisibleText()
        try:
            html = data.decode('utf-8')
        except UnicodeDecodeError:
            charset = re.search(rb'charset=["\x27 ]*([a-z0-9-]+)',data[:5000],re.I)
            enc = charset[1].decode().lower() if charset else ''
            html = data.decode(enc if enc in ('windows-1250','iso-8859-2','windows-1251') else 'cp1252','replace')
        parser.feed(html)
        title = ' '.join(' '.join(parser.heading).split())
        text = '\n'.join(' '.join(line.split()) for line in ' '.join(parser.parts).splitlines() if line.strip())
        meta = parser.meta
    else:
        raise ValueError('unknown format')
    if not text.strip() or len(text)>12_000_000:
        raise ValueError('missing or oversized text')
    return dict(url=url,title=title,kind=kind,metadata=meta,pages=pages,text=text,**({'ocr':ocr} if ocr else {}),
                sha256=digest(data),textSha256=digest(text.encode()),checkedAt=record['checkedAt'])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest',type=Path)
    p.add_argument('output',type=Path)
    args = p.parse_args()
    docs = {}
    for key, record in json.loads(args.manifest.read_text(encoding='utf8')).items():
        docs[key] = extract(args.manifest.parent, record.get('url',key),record)
    args.output.write_text(json.dumps(docs,ensure_ascii=False),encoding='utf8')
