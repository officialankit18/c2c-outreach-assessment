"""Rules shared by the command line, the JSON API and the demo."""
import re
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr


KEYWORDS = ("Java Developer", "C2C", "Bench", "Sales", "W2", "Full-Time", "Hotlist")
EMAIL = re.compile(r"(?<![\w.+%-])[A-Z0-9._%+-]+@(?:[A-Z0-9-]+\.)+[A-Z]{2,63}\b", re.I)
STATE = r"AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY"
ROLE = re.compile(r"\bjava\s+(?:(?:backend|back[- ]end|full[- ]stack|software|senior)\s+)*(?:developer|engineer)s?\b", re.I)
C2C = r"(?:c2c|corp[- ]to[- ]corp|corporation[- ]to[- ]corporation)"


def utcnow():
    return datetime.now(timezone.utc)


def parse_time(raw):
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def us_location(location, country):
    if country:
        return country.strip().upper() in {"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}
    if re.search(r"\b(India|Canada|Germany|UK|United Kingdom|Mexico|Toronto|Pune|Noida|Bengaluru)\b", location, re.I):
        return False
    return bool(re.search(r"\b(?:United States|USA)\b", location, re.I)
                or re.search(r"\bUS\b|\bU\.S\.(?:A\.)?", location)
                or re.search(r"\b[A-Za-z][A-Za-z .-]+,\s*(?:" + STATE + r")\b", location))


def assess(post, now):
    body = post.get("text", "")
    title = post.get("title", "").strip()
    place = post.get("location", "")
    keywords = [word for word in KEYWORDS if re.search(r"\b" + word.replace("-", "[- ]?") + r"\b", body, re.I)]
    published = parse_time(post.get("published_at"))
    emails = sorted({match.lower() for match in EMAIL.findall(body)})
    eligible = False
    if not published:
        reason = "Missing publication time"
    elif not timedelta(0) <= now - published <= timedelta(hours=24):
        reason = "Outside 24-hour window"
    elif not us_location(place, post.get("country", "")):
        reason = "US job location unconfirmed"
    elif re.search(r"\b(hot[- ]?list|bench sales|on (?:my|our) bench|available consultants?|candidate available|marketing my consultant|open to work|seeking (?:a |new )?(?:role|opportunit(?:y|ies)))\b", body, re.I):
        reason = "Consultant marketing"
    elif not ROLE.search(title or body) or re.search(r"\b(QA|SDET|DevOps|Salesforce|tester|test automation)\b", title, re.I):
        reason = "Role mismatch"
    elif (not re.search(r"\b" + C2C + r"\b", body, re.I)
          or re.search(r"\b(?:no|without|except|not open to|not accepting|cannot accept|no support for)\s+" + C2C
                       + r"\b|\b" + C2C + r"\s*[:=-]?\s*(?:not\s+(?:allowed|accepted|supported)|unavailable|no\b)"
                       + r"|\b(?:w[- ]?2|full[- ]?time)[-\s]+only\b", body, re.I)):
        reason = "C2C unavailable"
    elif not emails:
        reason = "No published email"
    elif len(emails) > 1:
        reason = "Multiple addresses to review"
    else:
        reason, eligible = "Eligible", True
    return {**post, "eligible": eligible, "reason": reason, "keywords": keywords,
            "emails": emails, "email": emails[0] if eligible else ""}


def review(posts, now=None):
    now = now or utcnow()
    rows = [assess(post, now) for post in posts]
    # Prefer the freshest opportunity when one contact advertises the same role twice.
    rows.sort(key=lambda r: parse_time(r.get("published_at")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    seen = set()
    for row in rows:
        if row["eligible"]:
            if row["email"] in seen:
                row.update(eligible=False, reason="Duplicate contact")
            seen.add(row["email"])
    return rows


def valid_mailbox(value):
    return isinstance(value, str) and EMAIL.fullmatch(value) and parseaddr(value)[1] == value
