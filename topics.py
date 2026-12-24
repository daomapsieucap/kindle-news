"""Spot stories that are mainly about violent crime or religion, so the issue can leave them out."""
import html
import re

STRONG = re.compile(
    r"\b(murder(s|ed|er|ers|ous)?|homicides?|serial killers?|killers?|manslaughter|"
    r"stabb(ed|ing|ings)|strangl(ed|ing)|rap(e|ed|ist|ists)|sexual(ly)? (assault(s|ed)?|abuse[ds]?)|"
    r"kidnapp(ed|er|ers|ing|ings)|abduct(ed|ion|ions)|femicides?|crime scenes?|true crime|"
    r"mass shootings?|gang violence|drug cartels?|human trafficking)\b"
    r"|án mạng|giết người|sát nhân|sát hại|hung thủ|hiếp dâm|bắt cóc|cướp của|"
    r"thảm sát|trọng án|hiện trường vụ án|buôn người", re.I)


def is_crime_story(article, per_thousand=4):
    """True when the headline names a violent crime, or the text keeps coming back to one."""
    if STRONG.search(article["title"]):
        return True
    text = html.unescape(re.sub(r"<[^>]+>", " ", article["body"]))
    hits = len(STRONG.findall(text))
    return hits >= 3 and hits * 1000 / max(1, len(text.split())) >= per_thousand


RELIGION = re.compile(
    r"\b(gods?|goddess(es)?|jesus|christ|christian(s|ity)?|catholic(s|ism)?|evangelicals?|church(es)?|"
    r"bible|biblical|gospels?|popes?|priests?|pastors?|clergy|sermons?|pray(s|ed|ing|ers?)?|"
    r"worship(ped|ping|pers?)?|religions?|religious|spiritual(ity|ly)?|theolog\w+|islam(ic)?|muslims?|"
    r"quran|mosques?|hindu(s|ism)?|judaism|rabbis?|synagogues?|torah|buddh\w*|zen|dharma|karma|nirvana|"
    r"monks?|nuns?|monaster\w+|reincarnat\w+|astrolog\w+|tarot|ego-?less\w*)\b"
    r"|đức phật|phật giáo|phật pháp|thiên chúa|đức chúa|chúa giê|kinh thánh|nhà thờ|nhà chùa|"
    r"tôn giáo|tâm linh|cầu nguyện|thiền sư|giáo hội|tín đồ", re.I)
# These also have everyday meanings, so they count for less.
MAYBE_RELIGION = re.compile(
    r"\b(faith|sacred|divine|holy|saints?|heaven|angels?|souls?|temples?|meditat\w+|mindful\w*)\b", re.I)


def is_religious_story(article):
    """True if the title is about religion or spirituality, or the text keeps coming back to it.

    Ordinary news that only mentions a church or a faith stays in."""
    if RELIGION.search(article["title"]):
        return True
    text = html.unescape(re.sub(r"<[^>]+>", " ", article["body"]))
    score = len(RELIGION.findall(text)) + len(MAYBE_RELIGION.findall(text)) / 3
    return score >= 4 and score / max(1, len(text.split())) >= 0.004
