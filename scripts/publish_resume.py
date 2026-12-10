"""publish my resume to the site without my phone number.

usage:
    python scripts/publish_resume.py                 # newest "*resume*.pdf" in ~/Downloads
    python scripts/publish_resume.py path/to/cv.pdf  # a specific file

the raw resume never enters the repo: only the redacted copy is written to
assets/Mazen-Talsam-Resume.pdf. then commit + push as usual.
needs: pip install pymupdf
"""
import re
import sys
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parent.parent / "assets" / "Mazen-Talsam-Resume.pdf"
FONTS = Path(__file__).resolve().parent / "fonts"  # full copies of the resume's fonts (OFL), named like the pdf's font
# north american numbers: 437-249-0174, (437) 249 0174, +1 437.249.0174
PHONE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")


def pick_source():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    pdfs = sorted(Path.home().joinpath("Downloads").glob("*[Rr]esume*.pdf"), key=lambda p: p.stat().st_mtime)
    if not pdfs:
        sys.exit("no *resume*.pdf in Downloads; pass a path instead")
    return pdfs[-1]


def rewrite_line(doc, page, line, number):
    """drop the phone from a one-span line and redraw it centred in its own embedded font,
    so the header has no gap. returns False if the line can't be handled this way."""
    if len(line["spans"]) != 1:
        return False
    span = line["spans"][0]
    old = span["text"]
    new = re.sub(r"\s*\|\s*" + re.escape(number) + r"|" + re.escape(number) + r"\s*\|\s*", "", old, count=1)
    if new == old:
        return False
    # the pdf only embeds a subset of its font (no char map), so new text needs the full font file
    font_file = FONTS / f"{span['font']}.ttf"
    if not font_file.exists():
        return False
    buf = font_file.read_bytes()
    font, size, box = pymupdf.Font(fontbuffer=buf), span["size"], pymupdf.Rect(line["bbox"])
    # remember the links on this line by their text, then wipe the line (links included)
    links = [(l, page.get_textbox(l["from"]).strip()) for l in page.get_links() if pymupdf.Rect(l["from"]).intersects(box)]
    for l, _ in links:
        page.delete_link(l)
    page.add_redact_annot(box, fill=(1, 1, 1))
    page.apply_redactions()
    x0 = (page.rect.width - font.text_length(new, size)) / 2
    page.insert_font(fontname="resumefont", fontbuffer=buf)
    page.insert_text((x0, span["origin"][1]), new, fontname="resumefont", fontsize=size, color=pymupdf.sRGB_to_pdf(span["color"]))
    for l, text in links:  # put each link back over its text's new position
        i = new.find(text)
        if text and i >= 0:
            a = x0 + font.text_length(new[:i], size)
            l["from"] = pymupdf.Rect(a, box.y0, a + font.text_length(text, size), box.y1)
            page.insert_link(l)
    return True


def redact(src):
    doc = pymupdf.open(src)
    removed = 0
    for page in doc:
        for line in [l for b in page.get_text("dict")["blocks"] for l in b.get("lines", [])]:
            text = "".join(s["text"] for s in line["spans"])
            for number in set(PHONE.findall(text)):
                if rewrite_line(doc, page, line, number):
                    removed += 1
        for number in set(PHONE.findall(page.get_text())):  # anything the clean rewrite couldn't handle
            # take the " | " separator with it so the contact line doesn't start with a dangling bar
            hits = page.search_for(number + " |") or page.search_for(number)
            for rect in hits:
                page.add_redact_annot(rect, fill=(1, 1, 1))
                removed += 1
        page.apply_redactions()
    leftover = [n for page in doc for n in PHONE.findall(page.get_text())]
    if leftover:  # never publish if anything slipped through
        sys.exit(f"refusing to publish: phone-like text still present {leftover}")
    return doc, removed


if __name__ == "__main__":
    src = pick_source()
    doc, removed = redact(src)
    doc.save(OUT, garbage=4, deflate=True)
    print(f"source:   {src}\nremoved:  {removed} phone number(s)\nwrote:    {OUT}\nnext:     git add assets/Mazen-Talsam-Resume.pdf && git commit -m 'update resume' && git push")
