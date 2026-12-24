"""Spot stories that are mainly about violent crime, so the issue can leave them out."""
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
