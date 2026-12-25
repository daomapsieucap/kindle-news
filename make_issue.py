"""Collect recent articles from feeds, build a Kindle EPUB, optionally email it."""
import argparse
import calendar
import hashlib
import hmac
import html
import json
import os
import re
import smtplib
import sys
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import nh3
import requests
import trafilatura
import yaml
from ebooklib import epub

import images
from cover import make_cover
from hints import add_hints, is_vietnamese, load_hints
from topics import is_crime_story, is_religious_story

HERE = Path(__file__).parent
USER_AGENT = "Mozilla/5.0 (compatible; kindle-epub-reader/1.0)"
MIN_FULL_WORDS = 250  # shorter feed text is treated as a teaser
KEEP_SEEN_DAYS = 60
TAGS = {"p", "br", "hr", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "pre",
        "code", "em", "strong", "b", "i", "a", "sup", "sub", "img", "figure", "figcaption"}


def log(message, private=""):
    """Print progress. The private part is left out when the source list is a secret,
    because anyone can read the logs of a public repository."""
    print(message + ("" if os.environ.get("SOURCES") else private), file=sys.stderr)


def load_sources(config):
    """The sources and record key from the SOURCES secret, or else the sources in the file.
    Settings in the secret replace the ones in the file."""
    secret = os.environ.get("SOURCES", "").strip()
    if not secret:
        return config.get("sources") or [], ""
    try:
        private = yaml.safe_load(secret)
        sources, key = private["sources"], str(private["record_key"])
        if key and sources and all(s["name"] and s["url"] for s in sources):
            config["settings"].update(private.get("settings") or {})
            return sources, key
    except (yaml.YAMLError, KeyError, TypeError, ValueError):
        pass  # the error itself could print part of the secret
    sys.exit("The SOURCES secret is not readable. README.md shows what it should look like.")


def record_name(name, key):
    """How an article or source is written in seen.json: scrambled if there is a key."""
    if not key or re.fullmatch("[0-9a-f]{32}", name):
        return name
    return hmac.new(key.encode(), name.encode(), hashlib.sha256).hexdigest()[:32]


def fetch(url):
    for wait in (10, 30, None):  # a slow site often answers on a later try
        try:
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
            break
        except (requests.ConnectionError, requests.Timeout):
            if wait is None:
                raise
            time.sleep(wait)
    response.raise_for_status()
    return response.content


def clean(raw, base=""):
    """Keep readable text, simple formatting and pictures; drop scripts and embeds."""
    raw = re.sub(r"<(/?)h1\b", r"<\1h2", raw or "", flags=re.I)
    try:
        raw = images.tidy(raw, base)
    except Exception:
        raw = images.remove(raw)
    text = nh3.clean(raw, tags=TAGS, attributes={"a": {"href"}, "img": {"src", "alt"}}, link_rel=None,
                     url_schemes={"http", "https", "mailto"})
    text = images.drop_repeats(text)
    # Links within the original page have nowhere to go in the book, so keep only their text.
    text = re.sub(r'<a href="(?!https?:|mailto:)[^"]*">(.*?)</a>', r"\1", text, flags=re.S)
    text = re.sub(r"<a [^>]*>\s*</a>", "", text)  # links that only held an image
    text = re.sub(r"<p>The post <a [^>]*>[^<]*</a> appeared first on <a [^>]*>[^<]*</a>\.</p>", "", text)
    return re.sub(r"<p>(\s|&nbsp;|\u00a0)*</p>", "", text).strip()


def clean_title(raw):
    """Plain text without emoji, which the cover font cannot draw."""
    text = html.unescape(re.sub(r"<[^>]+>", "", raw))
    text = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]", "", text)
    return " ".join(text.split()) or "Untitled"


def trim(body, markers):
    """Drop shop, donation and subscribe sections that a source adds after its articles."""
    for marker in markers:
        found = body.find(marker)
        if found > 0:
            start = max(body.rfind("<p>", 0, found), body.rfind("<h2>", 0, found),
                        body.rfind("<h3>", 0, found), body.rfind("<h4>", 0, found))
            body = clean(body[:start if start > 0 else found])  # also closes open tags
    body = re.sub(r"<p>\s*(<a [^>]*>)?\s*(Leave a comment|Share|Subscribe now)\s*(</a>)?\s*</p>", "", body)
    return re.sub(r"(<hr>\s*)+$", "", body.strip())


def word_count(markup):
    return len(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def article_from_page(url):
    original = trafilatura.load_html(fetch(url))
    captions = {}
    try:
        images.show_backgrounds(original)
        captions = images.page_captions(original, url)
    except Exception as error:
        log("  could not read the pictures of a page", f" {url}: {error}")
    page = trafilatura.extract(original, url=url, output_format="html", include_images=True,
                               include_comments=False, include_formatting=True) or ""
    body = re.search(r"<body>(.*)</body>", page, re.S)
    return clean(images.restore_captions(body.group(1) if body else page, captions), url)


def load_articles(source, cutoff, seen, record_key=""):
    feed = feedparser.parse(fetch(source["url"]))
    if feed.bozo and not feed.entries:
        raise ValueError("not a readable feed")
    articles = []
    for entry in feed.entries:
        link = entry.get("link", "")
        key = entry.get("id") or link
        stamp = entry.get("published_parsed") or entry.get("updated_parsed")
        if not key or not stamp or record_name(key, record_key) in seen:
            continue
        published = datetime.fromtimestamp(calendar.timegm(stamp), timezone.utc)
        if published < cutoff:
            continue
        parts = [c.get("value", "") for c in entry.get("content", [])]
        parts.append(entry.get("summary", ""))
        if any(entry.get("title", "").startswith(t) for t in source.get("skip_titles", [])):
            continue
        body = trim(max((clean(p, link) for p in parts), key=word_count), source.get("cut_at", []))
        text = html.unescape(re.sub(r"<[^>]+>", " ", body)).strip()
        if any(text.endswith(t) for t in source.get("skip_endings", [])):
            continue  # such as posts that stop at "Read more" for people who don't pay
        articles.append({
            "key": key, "link": link, "source": source["name"],
            "title": clean_title(entry.get("title", "")),
            "author": entry.get("author", ""), "published": published,
            "body": body,
        })
    return sorted(articles, key=lambda a: a["published"], reverse=True)


def drop_repeated_title(body, title):
    """Web pages often open with their own headline, which the chapter already shows."""
    first = re.match(r"\s*<h2>(.*?)</h2>", body, re.S)
    if first and html.unescape(re.sub(r"<[^>]+>", "", first[1])).strip() == title.strip():
        return body[first.end():]
    return body


def complete(article):
    """Fetch the web page when the feed only carried a teaser."""
    if word_count(article["body"]) < MIN_FULL_WORDS and article["link"].startswith("http"):
        try:
            page = article_from_page(article["link"])
            if word_count(page) > word_count(article["body"]):
                article["body"] = drop_repeated_title(page, article["title"])
                article["from_page"] = True
        except Exception as error:
            log("  could not open a page", f" for {article['title']!r}: {error}")
    article["words"] = word_count(article["body"])
    return article


def choose(by_source, budget_words, min_words, unwanted=lambda article: False, most=99):
    """Take turns between sources, newest first, skipping what does not fit."""
    queues = [list(q) for q in by_source]
    taken = [0] * len(queues)
    chosen, too_long, used = [], [], 0
    while any(queues):
        for number, queue in enumerate(queues):
            if taken[number] >= most:
                queue.clear()
            while queue:
                article = queue.pop(0)
                if any(article["key"] == other["key"] for other in chosen):
                    continue  # two feeds of the same site can carry the same article
                complete(article)
                if article["words"] < min_words:
                    continue
                if unwanted(article):
                    log("  left out by a topic filter", f": {article['title']}")
                    continue
                if used + article["words"] > budget_words:
                    if article["words"] > budget_words:
                        too_long.append(article)
                    continue
                chosen.append(article)
                used += article["words"]
                taken[number] += 1
                break
    # A quiet day with only one very long read is better than an empty issue.
    if not chosen and too_long:
        chosen = [min(too_long, key=lambda a: a["words"])]
    return chosen


def minutes(words, speed):
    return max(1, round(words / speed))


def add_page_images(article):
    """Many feeds leave out some or all of an article's pictures, so look on its page too."""
    if article.get("from_page") or not article["link"].startswith("http"):
        return
    before = article["body"].count("<img")
    try:
        article["body"] = images.add_missing(article["body"], article_from_page(article["link"]))
        log(f"  pictures in the feed: {before}, added from the page: {article['body'].count('<img') - before}")
    except Exception as error:
        log("  could not look for pictures on a page", f" for {article['title']!r}: {error}")


def add_images(articles, settings):
    """Swap the picture links for small pictures. Without them the issue still goes out."""
    files = {}
    if settings.get("images", True):
        for article in articles:
            add_page_images(article)
        try:
            bodies, files = images.place([a["body"] for a in articles], USER_AGENT)
        except Exception as error:
            log("Could not add the pictures", f": {error}")
    if not files:
        bodies = [images.remove(a["body"]) for a in articles]
    log(f"Pictures: {len(files)}, {sum(map(len, files.values())) / 1e6:.1f} MB")
    return bodies, files


def build_epub(articles, settings, now, path):
    day = f"{now:%A}, {now.day} {now:%B %Y}"
    speed = settings["words_per_minute"]
    book = epub.EpubBook()
    book.set_identifier(f"{settings['title']} {now:%Y-%m-%d}")
    book.set_title(f"{settings['title']}: {now.day} {now:%b %Y}")
    book.set_language("en")
    book.add_author(settings["title"])
    style = epub.EpubItem(uid="style", file_name="style.css", media_type="text/css", content=(
        "body{line-height:1.5} h1{font-size:1.5em;line-height:1.2} "
        ".meta{font-size:.85em;color:#555} blockquote{margin-left:1em;font-style:italic} "
        "pre{white-space:pre-wrap;font-size:.8em} li{margin-bottom:.4em} "
        "figure,figcaption{display:block;clear:both} figure{margin:1em 0;text-align:center;page-break-inside:avoid} "
        "img{display:block;max-width:100%;height:auto;margin:.7em auto} "
        ".described img{margin-bottom:0} figcaption{margin:0;padding-top:.25em;font-size:.8em;line-height:1.3;color:#333} "
        ".hinted{line-height:2} rt{font-size:.65em;color:#333}"))
    book.add_item(style)

    def chapter(title, name, body, lang="en"):
        item = epub.EpubHtml(title=title, file_name=name, lang=lang)
        item.content = f"<html><body>{body}</body></html>"
        item.add_item(style)
        book.add_item(item)
        return item

    total = minutes(sum(a["words"] for a in articles), speed)
    book.set_cover("cover.png", make_cover(now.date(), [a["title"] for a in articles]),
                   create_page=False)
    table = load_hints() if settings.get("word_hints") else {}
    bodies, files = add_images(articles, settings)
    for number, (name, data) in enumerate(files.items(), 1):
        book.add_item(epub.EpubItem(uid=f"image_{number}", file_name=name,
                                    media_type="image/jpeg", content=data))
    rows, chapters = [], []
    for number, (a, body) in enumerate(zip(articles, bodies), 1):
        name = f"article_{number:02}.xhtml"
        title, source = html.escape(a["title"]), html.escape(a["source"])
        length = f"{minutes(a['words'], speed)} min"
        byline = f"{source}, {html.escape(a['author'])}" if a["author"] else source
        lang = "vi" if is_vietnamese(body) else "en"
        if lang == "en" and table:
            hinted, count = add_hints(body, table)
            body = f'<div class="hinted">{hinted}</div>' if count else body
        rows.append(f'<li><a href="{name}">{title}</a><br/>'
                    f'<span class="meta">{source}, {length}</span></li>')
        chapters.append(chapter(a["title"], name, (
            f'<h1>{title}</h1><p class="meta">{byline}<br/>'
            f'{a["published"].astimezone(now.tzinfo):%d %b %Y}, {length}</p>{body}'
            f'<hr/><p class="meta"><a href="{html.escape(a["link"])}">Original article</a></p>'), lang))
    front = chapter("In this issue", "contents.xhtml", (
        f"<h1>{html.escape(settings['title'])}</h1><p>{day}<br/>"
        f"{len(articles)} articles, about {total} minutes</p><ol>{''.join(rows)}</ol>"))
    book.toc = [front, *chapters]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = [front, *chapters]
    path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(path), book)
    return total


def mail_settings():
    """Read the secrets, without stray spaces or line breaks from pasting."""
    return [os.environ[name].strip()
            for name in ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "KINDLE_EMAIL")]


def check_mail():
    """Test the addresses and the Gmail sign-in without sending or printing them."""
    sender, password, kindle = mail_settings()
    log(f"Kindle address ends in @kindle.com: {kindle.lower().endswith('@kindle.com')}")
    log(f"Kindle address is one plain address: {bool(re.fullmatch(r'[^@ <>,;]+@[^@ <>,;]+', kindle))}")
    log(f"Sender is a Gmail address: {sender.lower().endswith('@gmail.com')}")
    log(f"Stray spaces in the secrets: {any(os.environ[n] != os.environ[n].strip() for n in ('GMAIL_ADDRESS', 'KINDLE_EMAIL'))}")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as server:
        server.login(sender, password)
    log("Gmail sign-in works.")


def send(path, title):
    sender, password, kindle = mail_settings()
    message = EmailMessage()
    message["From"], message["To"] = sender, kindle
    message["Subject"] = title
    message.set_content("Your issue is attached.")
    message.add_attachment(path.read_bytes(), maintype="application",
                           subtype="epub+zip", filename=path.name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as server:
        server.login(sender, password)
        server.send_message(message)


def check_pictures(sources, record_key):
    """Try the newest articles of each source and count the pictures that load."""
    for number, source in enumerate(sources, 1):
        try:
            newest = load_articles(source, datetime.now(timezone.utc) - timedelta(days=30), {}, record_key)[:4]
            log(f"Source {number}: trying {len(newest)} articles", f" from {source['name']}")
            for article in map(complete, newest):
                add_page_images(article)
                linked = article["body"].count("<img")
                bodies, files = images.place([article["body"]], USER_AGENT)
                log(f"  {article['words']} words, {'page' if article.get('from_page') else 'feed'} text, "
                    f"{linked} pictures linked, {len(files)} usable, "
                    f"{bodies[0].count('<figcaption')} with a description")
        except Exception as error:
            log(f"Source {number}: FAILED, {type(error).__name__}", f" from {source['name']}: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=HERE / "sources.yml")
    parser.add_argument("--state", type=Path, default=HERE / "seen.json")
    parser.add_argument("--out", type=Path, default=HERE / "out")
    parser.add_argument("--send", action="store_true", help="email the issue to the Kindle")
    parser.add_argument("--once-a-day", action="store_true",
                        help="do nothing if an issue was already sent today")
    parser.add_argument("--check", action="store_true",
                        help="test the sources and email details without sending anything")
    args = parser.parse_args()
    config = yaml.safe_load(args.sources.read_text(encoding="utf-8"))
    settings = config["settings"]
    sources, record_key = load_sources(config)
    if not sources:
        sys.exit("No sources yet. Add some to sources.yml.")
    now = datetime.now(ZoneInfo(settings["timezone"]))
    today = f"{now:%Y-%m-%d}"
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    # Entries from before there was a key are scrambled here too.
    seen, last_sent = ({record_name(k, record_key): v for k, v in state.get(part, {}).items()}
                       for part in ("seen", "last_sent"))
    if args.check:
        known = sum(record_name(s["name"], record_key) in last_sent for s in sources)
        log(f"Private source list: {bool(record_key)}. Sources: {len(sources)}, "
            f"of which {known} are in the record of what was sent.")
        check_pictures(sources, record_key)
        check_mail()
        return
    if args.once_a_day and today in last_sent.values():
        log("Today's issue was already sent.")
        return
    # Whoever has waited longest goes first, so rare writers are not crowded out.
    sources = sorted(sources, key=lambda s: last_sent.get(record_name(s["name"], record_key), ""))

    by_source, failed = [], []
    for number, source in enumerate(sources, 1):
        try:
            found = load_articles(source, now - timedelta(days=settings["max_age_days"]),
                                  seen, record_key)
            log(f"Source {number}: {len(found)} new", f" from {source['name']}")
            by_source.append(found)
        except Exception as error:
            failed.append(source["name"])
            log(f"Source {number}: FAILED, {type(error).__name__}", f" from {source['name']}: {error}")
    if len(failed) == len(sources):
        sys.exit("Every source failed, so no issue was made.")

    unwanted = [is_about for setting, is_about in
                (("skip_crime", is_crime_story), ("skip_religion", is_religious_story))
                if settings.get(setting)]
    articles = choose(by_source, settings["max_minutes"] * settings["words_per_minute"],
                      settings["min_words"],
                      lambda article: any(is_about(article) for is_about in unwanted),
                      settings.get("max_per_source", 99))
    if not articles:
        log("Nothing new this time.")
        return
    path = args.out / f"kindle-news-{today}.epub"
    total = build_epub(articles, settings, now, path)
    log(f"Made {path}: {len(articles)} articles, about {total} minutes")

    if args.send:
        send(path, f"{settings['title']} {today}")
        log("Sent to Kindle.")
        # Only remember articles once they were really delivered.
        oldest = f"{now - timedelta(days=KEEP_SEEN_DAYS):%Y-%m-%d}"
        seen = {k: v for k, v in seen.items() if v >= oldest}
        seen.update({record_name(a["key"], record_key): today for a in articles})
        last_sent.update({record_name(a["source"], record_key): today for a in articles})
        args.state.write_text(json.dumps({"seen": seen, "last_sent": last_sent}, indent=1,
                                         sort_keys=True, ensure_ascii=False) + "\n",
                              encoding="utf-8")


if __name__ == "__main__":
    main()
