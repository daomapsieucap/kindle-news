"""Keep the pictures in articles, sized for a black and white e-reader.

A picture that is missing, broken or only decoration is left out, never a reason to fail."""
import copy
import html
import io
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

import requests
from lxml import html as lxml_html
from PIL import Image, ImageOps

MAX_WIDTH, MAX_HEIGHT = 1072, 1300  # pixels, enough to fill a Paperwhite page
MAX_PER_ARTICLE = 12
MAX_ISSUE_BYTES = 10_000_000  # Gmail stops at 25 MB, and email makes files a third larger
MAX_DOWNLOAD_BYTES = 15_000_000
Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse absurdly large pictures
CREDIT = re.compile(r"\b(?:photos?|photographs?|images?|illustrations?|artwork|graphic|map|chart|credit|courtesy)\b"
                    r"\s*(?::|by\b|courtesy\b|via\b|of the\b|/)|\u00a9|getty images|shutterstock|wikimedia|unsplash|flickr|AP Photo", re.I)
LAZY = ("data-src", "data-lazy-src", "data-original")


def address(image, base):
    """Where the picture really is. Many pages first show a placeholder and load it later."""
    options = [image.get(name) for name in LAZY] + [image.get("src")]
    sized = re.findall(r"(\S+)\s+(\d+)w", image.get("data-srcset") or image.get("srcset") or "")
    if sized:  # the smallest one that is still large enough
        sized = sorted((int(width), url.lstrip(",")) for url, width in sized)
        options.insert(0, next((url for width, url in sized if width >= MAX_WIDTH), sized[-1][1]))
    for option in options:
        if option and not option.startswith("data:"):
            return urljoin(base, option.strip())
    return ""


def caption_of(figure):
    note = figure.find(".//figcaption")
    if note is None:
        note = next(iter(figure.xpath(".//*[contains(@class, 'caption') or contains(@class, 'credit')]")), None)
    return " ".join(note.text_content().split()) if note is not None else ""


def show_backgrounds(root):
    """Some sites paint wide photos behind an element, where a book would lose them."""
    for element in list(root.xpath(".//*[contains(@style, 'background-image')]")):
        found = re.search(r"background-image:\s*url\(\s*['\"]?(.*?)['\"]?\s*\)", element.get("style"))
        if found and element.find(".//img") is None:
            image = lxml_html.Element("img", src=found[1])
            image.tail, element.text = element.text, None
            element.insert(0, image)


def looks_like_caption(element):
    """Whether the text after a picture describes it: named so by the site, all in small or
    slanted letters, or a short line with a photo credit."""
    if re.search(r"caption|credit", element.get("class") or "", re.I):
        return True
    text = " ".join(element.text_content().split())
    if element.tag not in ("p", "div", "small", "em", "i") or not text or len(text.split()) > 40:
        return False
    styled = " ".join(" ".join(e.text_content() for e in element.xpath(
        "descendant-or-self::*[self::em or self::i or self::small][not(ancestor::em or ancestor::i or ancestor::small)]")).split())
    return styled == text or bool(CREDIT.search(text))


def mark_captions(root):
    """Turn pictures with a description that is not marked as one into proper figures."""
    for image in list(root.iter("img")):
        if any(e.tag == "figure" for e in image.iterancestors()):
            continue
        block, note = image, None
        for _ in range(5):
            inside = [e for e in block.iterdescendants() if re.search(r"caption", str(e.get("class")), re.I)
                      and e.find(".//img") is None and e.text_content().strip()]
            words = " ".join(block.text_content().split())
            if inside and words == " ".join(inside[0].text_content().split()):
                note = inside[0]
                break
            if words or (block.tail or "").strip():
                break  # the picture sits inside running text
            below = block.getnext()
            if below is not None:
                if isinstance(below.tag, str) and below.find(".//img") is None and looks_like_caption(below):
                    note = below
                break
            block = block.getparent()
            if block is None or block is root or block.tag in ("body", "article", "main"):
                break
        if note is None:
            continue
        text = " ".join(note.text_content().split())
        note.drop_tree()
        figure = lxml_html.Element("figure")
        parent, tail = block.getparent(), block.tail
        parent.replace(block, figure)
        figure.tail, block.tail = tail, None
        figure.append(block)
        caption = lxml_html.Element("figcaption")
        caption.text = text
        figure.append(caption)


def tidy(markup, base):
    """Reduce every picture to a plain figure with its caption, ready for cleaning."""
    if not re.search("<img|<figure|background-image", markup):
        return markup
    root = lxml_html.fragment_fromstring(markup, create_parent="div")
    show_backgrounds(root)
    mark_captions(root)
    for figure in list(root.iter("figure")):
        if figure.find(".//img") is None:  # a video, or a table or quote, which may stay
            for note in figure.findall(".//figcaption"):
                note.drop_tree()
            figure.drop_tag()
            continue
        if figure.find(".//figure") is not None:  # a gallery: its inner figures are handled alone
            figure.drop_tag()
            continue
        images, caption = list(figure.iter("img")), caption_of(figure)
        tail = figure.tail
        for child in list(figure):
            figure.remove(child)
        figure.text = None
        for image in images:
            image.tail = None
            figure.append(image)
        if caption:
            note = lxml_html.Element("figcaption")
            note.text = caption
            figure.append(note)
        figure.tail = tail
    for image in list(root.iter("img")):
        source = address(image, base)
        tiny = any((image.get(side) or "").strip() in ("0", "1") for side in ("width", "height"))
        alt = html.unescape(image.get("alt") or "")
        if tiny or not source.startswith("http"):  # an invisible counter, or nothing to load
            image.drop_tree()
            continue
        image.attrib.clear()
        image.set("src", source)
        image.set("alt", alt.replace('"', "").strip())
    for link in list(root.iter("a")):
        if link.find(".//img") is not None:
            link.drop_tag()
    return lxml_html.tostring(root, encoding="unicode")[len("<div>"):-len("</div>")]


def page_captions(page, base):
    """Captions by picture address, because extracting an article from its page loses them."""
    captions = {}
    page = copy.deepcopy(page)
    mark_captions(page)
    for figure in page.iter("figure"):
        caption = caption_of(figure)
        for image in figure.iter("img"):
            if caption:
                captions[address(image, base)] = caption
                for name in ("src", *LAZY):
                    captions[urljoin(base, image.get(name) or "")] = caption
    return captions


def restore_captions(markup, captions):
    """Put the captions back below their pictures, once each."""
    def figure(match):
        source = re.search(r'src="([^"]*)"', match[0])
        caption = captions.get(html.unescape(source[1])) if source else None
        if not caption:
            return match[0]
        return f"<figure>{match[0]}<figcaption>{html.escape(caption)}</figcaption></figure>"

    markup = re.sub(r"<img\b[^>]*>", figure, markup)
    return markup


def drop_repeats(markup):
    """Remove paragraphs that repeat the caption above them, and photo credits left without a photo."""
    def plain(text):
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())

    def after_picture(match):
        caption, rest = plain(match[1]), match[2]
        for paragraph in re.findall(r"\s*<p>(?:(?!</p>).)*</p>", rest, re.S):
            if plain(paragraph) not in caption:
                break
            rest = rest[len(paragraph):]
        return match[0][:match.start(2) - match.start()] + rest

    markup = re.sub(r"<figcaption>((?:(?!</figcaption>).)*)</figcaption></figure>((?:\s*<p>(?:(?!</p>).)*</p>){1,3})",
                    after_picture, markup, flags=re.S)
    return re.sub(r"(?<!</figure>)(?<!\">)<p>(?:\s|<br/?>)*(?:Photo|Photograph|Image) (?:by|courtesy of) [^<.]{3,80}</p>", "", markup)


def add_missing(body, page):
    """Copy pictures that only the web page has into the text from the feed. Each goes above the
    paragraph it stands above on the page, so pictures from menus and other articles stay out."""
    def key(block):
        return re.sub(r"\W+", "", html.unescape(re.sub(r"<[^>]+>", "", block))).lower()[:60]

    def name(source):
        file = html.unescape(source).split("?")[0].rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return re.sub(r"(-scaled|-\d+x\d+)+$", "", file)

    text = r"<(p|h2|h3|h4)>(?:(?!</\1>).)*</\1>"
    places = {}
    for block in re.finditer(text, body, re.S):
        places.setdefault(key(block[0]), block.start())
    present = {name(s) for s in re.findall(r'<img [^>]*?src="([^"]*)"', body)}
    blocks = [b[0] for b in re.finditer(rf"<figure>.*?</figure>|<img\b[^>]*>|{text}", page, re.S)]
    added = []
    for number, block in enumerate(blocks):
        source = re.search(r'<img [^>]*?src="([^"]*)"', block)
        if not source or name(source[1]) in present:
            continue
        below = [key(b) for b in blocks[number + 1:number + 5] if "<img" not in b]
        spot = next((places[k] for k in below if k and k in places), None)
        if spot is not None:
            present.add(name(source[1]))
            picture = block if block.startswith("<figure>") else re.search(r"<img\b[^>]*>", block)[0]
            added.append((spot, picture))
    for spot, picture in sorted(added, key=lambda a: a[0], reverse=True):
        body = body[:spot] + picture + body[spot:]
    return body


def shrink(data):
    """Return the picture as a grayscale JPEG with its size, or None if it is only decoration."""
    with Image.open(io.BytesIO(data)) as picture:
        width, height = picture.size
        if min(width, height) < 80 or max(width, height) < 200 or width > 5 * height:
            return None
        picture.draft("L", (MAX_WIDTH, MAX_HEIGHT))
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            picture = picture.convert("RGBA")
            paper = Image.new("RGBA", picture.size, "white")
            picture = Image.alpha_composite(paper, picture)
        picture = ImageOps.exif_transpose(picture).convert("L")
        picture.thumbnail((MAX_WIDTH, MAX_HEIGHT), Image.LANCZOS)
        output = io.BytesIO()
        picture.save(output, "JPEG", quality=72, optimize=True)
        return output.getvalue()


def download(url, user_agent):
    """One picture, or None. A picture gets a single, short try so it cannot delay the issue."""
    try:
        with requests.get(url, headers={"User-Agent": user_agent}, timeout=15, stream=True) as response:
            response.raise_for_status()
            data = b""
            for chunk in response.iter_content(65536):
                data += chunk
                if len(data) > MAX_DOWNLOAD_BYTES:
                    return None
        return shrink(data)
    except Exception:
        return None


def width_style(data):
    """Keep upright pictures small enough to share a page with their caption."""
    with Image.open(io.BytesIO(data)) as picture:
        shape = picture.height / picture.width
    return f' style="width:{min(60, round(85 / shape))}%"' if shape > 1.05 else ""


def place(bodies, user_agent):
    """Return the article bodies with working pictures only, and those pictures by file name."""
    # A last heading with only pictures below it is a list of other articles.
    ending = r"<h([234])>(?:(?!</h\1>).)*</h\1>(?:\s|</?p>|<img[^>]*>)*$"
    bodies = [re.sub(ending, "", body, flags=re.S) for body in bodies]
    wanted = []
    for body in bodies:
        sources = Counter(html.unescape(s) for s in re.findall(r'<img [^>]*?src="([^"]*)"', body))
        # The same picture twice in one article is a divider or a logo.
        wanted.append([s for s, times in sources.items() if times == 1][:MAX_PER_ARTICLE])
    with ThreadPoolExecutor(8) as pool:
        unique = list(dict.fromkeys(s for sources in wanted for s in sources))
        found = dict(zip(unique, pool.map(lambda s: download(s, user_agent), unique)))

    files, names, total = {}, {}, 0
    for source, data in found.items():
        if data and total + len(data) <= MAX_ISSUE_BYTES:
            total += len(data)
            names[source] = f"images/{len(files) + 1}.jpg"
            files[names[source]] = data

    results = []
    for body, sources in zip(bodies, wanted):
        def picture(match):
            source = html.unescape(re.search(r'src="([^"]*)"', match[0])[1])
            alt = re.search(r'alt="([^"]*)"', match[0])
            if source not in names or source not in sources:
                return ""
            style = width_style(files[names[source]])
            return f'<img src="{names[source]}" alt="{alt[1] if alt else ""}"{style}/>'

        body = re.sub(r"<img\b[^>]*>", picture, body)
        # In a block of its own, so that no reader puts the caption beside the picture.
        body = re.sub(r"<figure>((?:\s*<img\b[^>]*>)+)", r"<figure><div>\1</div>", body)
        body = re.sub(r"<figure>(?=<div>(?:(?!</figure>).)*<figcaption>)", '<figure class="described">', body, flags=re.S)
        # A caption without its picture would only confuse.
        body = re.sub(r"<figure>(?:(?!<img|</figure>).)*</figure>", "", body, flags=re.S)
        body = re.sub(r"<p>(\s|&nbsp;|\u00a0)*</p>", "", body)
        results.append(body)
    return results, files


def remove(body):
    """The article without any pictures or captions."""
    body = re.sub(r"<figcaption\b.*?</figcaption>|</?figure\b[^>]*>|<img\b[^>]*>", "", body, flags=re.I | re.S)
    return re.sub(r"<p>(\s|&nbsp;|\u00a0)*</p>", "", body)
