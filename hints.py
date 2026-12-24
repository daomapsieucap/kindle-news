"""Put a short hint above harder English words, using the word list in hints.txt."""
import re
from pathlib import Path

from lxml import html as lxml_html

WORD_LIST = Path(__file__).parent / "hints.txt"
SKIP_TAGS = {"a", "code", "pre", "h2", "h3", "h4", "sup", "sub", "ruby", "rt", "figcaption"}
WORD = re.compile(r"(?<![\w'\u2019-])[a-z]+(?![\w'\u2019-])")  # capitals are often names
VIETNAMESE = re.compile(r"[ăâđêôơư\u1ea0-\u1ef9]", re.I)
COLUMNS = {"english": 2, "vietnamese": 3}
IRREGULAR = {"criterion": (), "hypothesis": ("hypotheses",), "synthesis": ("syntheses",),
             "oversee": ("oversees", "oversaw", "overseen", "overseeing"),
             "withhold": ("withholds", "withheld", "withholding"),
             "withstand": ("withstands", "withstood", "withstanding"),
             "underlie": ("underlies", "underlay", "underlain", "underlying"),
             "embed": ("embeds", "embedded", "embedding"),
             "thrive": ("thrives", "thrived", "thriving", "throve")}


def is_vietnamese(markup):
    text = re.sub(r"<[^>]+>", " ", markup)
    letters = sum(c.isalpha() for c in text)
    return letters > 0 and len(VIETNAMESE.findall(text)) / letters > 0.05


def forms(word, kind):
    """The word plus its usual endings, such as deploy, deploys, deployed, deploying."""
    if word in IRREGULAR:
        return (word, *IRREGULAR[word])
    if kind == "a":
        return (word,)
    if re.search(r"[^aeiou]y$", word):
        plural, past = word[:-1] + "ies", word[:-1] + "ied"
    else:
        plural = word + ("es" if re.search(r"(s|x|z|ch|sh)$", word) else "s")
        past = word + ("d" if word.endswith("e") else "ed")
    if kind == "n":
        return word, plural
    result = [word, plural, past, (word[:-1] if word.endswith("e") else word) + "ing"]
    if re.search(r"[^aeiou][aeiou][bdglmnprt]$", word):  # curb no, compel yes: compelled
        result += [word + word[-1] + "ed", word + word[-1] + "ing"]
    return tuple(result)


def load_hints(language):
    """Map every form of every listed word to (listed word, hint)."""
    table = {}
    for line in WORD_LIST.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            columns = line.split("|")
            for form in forms(columns[0], columns[1]):
                # A word's own entry wins over another word's ending.
                if form == columns[0] or form not in table:
                    table[form] = (columns[0], columns[COLUMNS[language]])
    return table


def add_hints(markup, table):
    """Hint each listed word the first time it appears. Returns the markup and a count."""
    root = lxml_html.fragment_fromstring(markup, create_parent="div")
    used = set()

    def split(text):
        """Return the text before the first hint, and a ruby element for each hint."""
        found, start, lead = [], 0, None
        for match in WORD.finditer(text):
            base, hint = table.get(match[0], (None, None))
            if not base or base in used:
                continue
            used.add(base)
            if found:
                found[-1].tail = text[start:match.start()]
            else:
                lead = text[:match.start()]
            ruby = lxml_html.Element("ruby")
            ruby.text = match[0]
            note = lxml_html.Element("rt")
            note.text = hint
            ruby.append(note)
            found.append(ruby)
            start = match.end()
        if found:
            found[-1].tail = text[start:]
        return lead, found

    for element in list(root.iter()):
        ancestors = {e.tag for e in element.iterancestors()}
        if element.text and not SKIP_TAGS & (ancestors | {element.tag}):
            lead, found = split(element.text)
            if found:
                element.text = lead
                element[0:0] = found
        if element.tail and not SKIP_TAGS & ancestors:
            lead, found = split(element.tail)
            if found:
                parent = element.getparent()
                element.tail = lead
                index = parent.index(element) + 1
                parent[index:index] = found
    inner = lxml_html.tostring(root, encoding="unicode")
    return inner[len("<div>"):-len("</div>")], len(used)
