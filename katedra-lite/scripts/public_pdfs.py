"""Opt-in public PDF and article retrieval on explicitly approved HTTPS hosts only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, Request
from crossref_snapshot import NoRedirect
from source_snapshot import extract, VisibleText

LIMIT = 32 * 1024 * 1024


class ArticleBody(VisibleText):
    """Keep the primary article separate from navigation and related stories."""
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.bodies = []

    def handle_starttag(self, tag, attrs):
        if tag == 'article':
            if not self.depth:
                self.parts = []
            self.depth += 1
        if tag in ('aside', 'nav', 'footer'):
            self.skip += 1
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in ('aside', 'nav', 'footer'):
            self.skip = max(0, self.skip-1)
        if tag == 'article' and self.depth:
            self.depth -= 1
            if not self.depth:
                self.bodies.append('\n'.join(' '.join(line.split()) for line in
                                             ' '.join(self.parts).splitlines() if line.strip()))
        super().handle_endtag(tag)


def isolate_article(doc, data):
    if doc.get('kind') != 'HTML' or hashlib.sha256(data).hexdigest() != doc['sha256']:
        raise ValueError("invalid article bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeError:
        return doc
    parser = ArticleBody()
    parser.feed(text)
    title = doc['metadata'].get('og:title') or doc['title']
    tokens = set(re.findall(r"\w{4,}", title.lower()))
    for body in sorted(parser.bodies, key=len, reverse=True):
        if len(body) >= 900 and len(tokens) >= 3 and sum(w in body[:1500].lower() for w in tokens) >= .7*len(tokens):
            return dict(doc, text=body, textSha256=hashlib.sha256(body.encode()).hexdigest(),
                        extraction="article")
    return doc


def allowed(url, hosts, article=False):
    try:
        p = urlsplit(url)
        return bool(p.scheme == "https" and p.netloc == p.hostname and p.hostname in hosts
                    and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", p.hostname)
                    and (len(p.path) > 8 and not p.path.lower().endswith(".pdf") and not p.query
                         if article else p.path.lower().endswith(".pdf"))
                    and not p.fragment
                    and not re.search(r"[\\\x00-\x20]", url))
    except (ValueError, TypeError):
        return False


def fetch(url, root, hosts, article=False):
    if not allowed(url, hosts, article):
        raise ValueError("unapproved")
    addresses = socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("address")
    key = hashlib.sha256(url.encode()).hexdigest()
    request = Request(url, headers={"Accept": "text/html" if article else "application/pdf", "User-Agent": "Katedra-Lite/1.0"})
    with build_opener(NoRedirect()).open(request, timeout=16) as response:
        if response.status != 200:
            raise ValueError("http")
        if article and response.headers.get_content_type() != "text/html":
            raise ValueError("not HTML")
        data = response.read(LIMIT+1)
    if (not article and not data.startswith(b"%PDF-")) or len(data) > LIMIT:
        raise ValueError("invalid PDF")
    if article and (not re.search(rb"<article\b|og:type.{1,30}article|article:published_time", data, re.I)
                    or re.search(rb'isAccessibleForFree.{1,12}false|captcha challenge|verify you are human', data, re.I)):
        raise ValueError("not public article")
    path = root / (key+(".html" if article else ".pdf"))
    with path.open("xb") as f:
        f.write(data)
    record = dict(file=path.name, checkedAt=datetime.now(timezone.utc).isoformat(), kind="HTML" if article else "PDF",
                  status=200, sha256=hashlib.sha256(data).hexdigest())
    doc = extract(root, url, record)
    if article and (len(doc["text"]) < 900 or not doc["title"]):
        raise ValueError("insufficient article text")
    return isolate_article(doc, data) if article else doc


def run(directory, out, hosts, skip, articles=None):
    articles = articles or set()
    out.mkdir(parents=True, exist_ok=False)
    groups = {}
    for path in sorted(directory.glob("*.json")):
        for s in json.loads(path.read_text(encoding="utf-8"))["sources"]:
            url = s.get("urlOrDoi") or s.get("url") or ""
            if url not in skip and (allowed(url, hosts) or allowed(url, articles, True)):
                groups.setdefault(urlsplit(url).hostname, set()).add(url)

    def download(urls):
        done = {}
        for i, url in enumerate(sorted(urls)):
            if i:
                time.sleep(1.2)
            try:
                is_article = not allowed(url, hosts)
                done[url] = fetch(url, out, articles if is_article else hosts, is_article)
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                done[url] = str(getattr(e, "code", type(e).__name__))
                if done[url] in ("429", "503", "403"):
                    break
        return {url:done.get(url,"deferred") for url in urls}

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = {u:v for batch in pool.map(download, groups.values()) for u,v in batch.items()}
    docs = {u:v for u,v in results.items() if isinstance(v, dict)}
    (out/"docs.json").write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
    (out/"log.json").write_text(json.dumps({u:"ok" if u in docs else v for u,v in results.items()}), encoding="utf-8")
    return len(docs)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("approved_hosts", type=Path)
    p.add_argument("--skip", type=Path)
    p.add_argument("--article-hosts", type=Path)
    args = p.parse_args()
    print(run(args.directory, args.out, set(args.approved_hosts.read_text(encoding="utf-8").split()),
              json.loads(args.skip.read_text(encoding="utf-8")) if args.skip else {},
              set(args.article_hosts.read_text(encoding="utf-8").split()) if args.article_hosts else set()))
