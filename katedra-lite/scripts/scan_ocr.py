"""Local page OCR for empty PDF pages. Never send a manuscript to a remote service."""
import hashlib
import json
import os
import re
import subprocess
import sys
import time

MAX_BYTES = 32 * 1024 * 1024
MAX_PAGES = 30
MAX_SECONDS = 150
MIN_CONFIDENCE = 78


def call(args, data, end):
    remaining = end - time.monotonic()
    if remaining < 0.1:
        raise TimeoutError("OCR time budget exhausted")
    return subprocess.run(args, input=data, capture_output=True, check=True,
                          timeout=min(remaining, 30), env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout


def decode(raw):
    lines, scores = {}, []
    for row in raw.decode("utf8").splitlines()[1:]:
        cols = row.split("\t", 11)
        if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
            continue
        scores.append(float(cols[10]))
        lines.setdefault(tuple(cols[2:5]), []).append(cols[11])
    text = ""
    last = None
    for key, words in lines.items():
        text += ("\n\n" if last != key[:2] else "\n") + " ".join(words)
        last = key[:2]
    return text.strip(), round(sum(scores)/max(len(scores), 1), 2)


def printed_run(pages):
    """The OCR reading order can move a footer above the body. Never fill gaps."""
    if len(pages)<3:
        return None
    numbers=[]
    for page in pages:
        lines=[s.strip() for s in page.splitlines() if s.strip()]
        options={int(s) for s in lines[:2]+lines[-2:] if re.fullmatch(r"[1-9]\d{0,2}",s)}
        if len(options)!=1:
            return None
        numbers.append(options.pop())
    if numbers==list(range(numbers[0],numbers[0]+len(numbers))):
        return list(map(str,numbers))
    return None


def recognize(data, number, end):
    image = call(["pdftoppm", "-singlefile", "-f", str(number), "-l", str(number),
                  "-scale-to", "3000", "-gray", "-"], data, end)
    if not image.startswith(b"P5") or len(image) > 10_000_000:
        raise ValueError("invalid rendered page")
    raw = call(["tesseract", "stdin", "stdout", "-l", "hrv+eng", "--psm", "3",
                "-c", "tessedit_create_tsv=1"], image, end)
    return decode(raw)


def alternate_header(data, end):
    """Second rendering for thin display fonts. Never substitute it into the body."""
    from io import BytesIO
    from PIL import Image, ImageFilter
    raw = call(["pdftoppm", "-singlefile", "-f", "1", "-l", "1",
                "-scale-to", "1400", "-gray", "-"], data, end)
    with Image.open(BytesIO(raw)) as im:
        heading = im.crop((0,0,im.width,int(.42*im.height))).filter(ImageFilter.MinFilter(5))
        buf = BytesIO()
        heading.save(buf,"PNG")
    return call(["tesseract","stdin","stdout","-l","hrv+eng","--psm","3"],
                buf.getvalue(),end).decode("utf8")[:1800]


def recover(data, pages, *, force=False):
    """Preserve native text and physical positions even on failed mixed scans."""
    if not force and os.getenv("KATEDRA_OCR") != "1":
        return {}
    if not data.startswith(b"%PDF-") or len(data)>MAX_BYTES:
        raise ValueError("invalid PDF input")
    missing = [i for i,t in enumerate(pages) if not t.strip()]
    if not missing:
        return {}
    end = time.monotonic()+MAX_SECONDS
    report = {"engine":"tesseract", "languages":"hrv+eng", "pages":[], "skipped":missing[MAX_PAGES:]}
    report["skipped"] = [i+1 for i in report["skipped"]]
    for i in missing[:MAX_PAGES]:
        row = {"page":i+1, "accepted":False}
        report["pages"].append(row)
        try:
            text, confidence = recognize(data, i+1, end)
            row["confidence"] = confidence
            if (confidence >= MIN_CONFIDENCE and len(re.findall(r"[^\W\d_]",text)) >= 60
                    and len(text)<=100000 and "\f" not in text):
                row.update(accepted=True, textSha256=hashlib.sha256(text.encode()).hexdigest())
                pages[i] = text
            else:
                row["reason"] = "review_required"
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as err:
            row["reason"] = type(err).__name__
            if isinstance(err, (OSError, TimeoutError, subprocess.TimeoutExpired)):
                report["skipped"] += [j+1 for j in missing[:MAX_PAGES] if j>i]
                break
    if report["pages"][0]["page"]==1 and report["pages"][0]["accepted"]:
        try:
            report["alternateHeader"] = alternate_header(data,end)
        except (ImportError, OSError, ValueError, subprocess.SubprocessError):
            pass
    return report


if __name__ == "__main__":
    data = sys.stdin.buffer.read(MAX_BYTES+1)
    if not data.startswith(b"%PDF-") or len(data)>MAX_BYTES:
        raise SystemExit(2)
    raw = call(["pdfinfo","-"],data,time.monotonic()+10)
    size = int(re.search(rb"^Pages:\s*(\d+)",raw,re.M)[1])
    if not 0<size<=1000:
        raise SystemExit(2)
    chosen = set(map(int,sys.argv[1:]))
    if not chosen or not chosen.issubset(range(1,size+1)) or len(chosen)>MAX_PAGES:
        raise SystemExit(2)
    texts = ["" if i+1 in chosen else "-" for i in range(size)]
    result = recover(data,texts,force=True)
    for page in result["pages"]:
        if page["accepted"]:
            page["text"]=texts[page["page"]-1]
    result.update(pageCount=size, sha256=hashlib.sha256(data).hexdigest())
    print(json.dumps(result,ensure_ascii=False))
