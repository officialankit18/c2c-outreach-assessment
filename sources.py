"""Two live inputs: LinkedIn content search and the approved author Posts API."""
import json
import os
import re
import secrets
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from assessment import utcnow

SEARCH = "https://www.linkedin.com/search/results/content/?"
QUERY = '"Java Developer" AND C2C NOT (Bench OR Sales OR W2 OR "Full-Time" OR Hotlist)'
# A second, less restrictive pass retains mixed offers such as "W2 or C2C".
QUERIES = (QUERY, '"Java Developer" AND C2C')


def normalized(identifier, text, author, date, url):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    title = next((re.sub(r"^(?:job title|role|position|title)\s*[:\-]\s*", "", s, flags=re.I)
                  for s in lines if re.match(r"^(?:job title|role|position|title)\s*[:\-]", s, re.I)), "")
    if not title:
        title = next((s for s in lines if re.search(r"\b(developer|engineer|tester|architect)\b", s, re.I)), "")
    location = next((re.split(r"\s*[:\-]\s*", s, maxsplit=1)[-1] for s in lines
                     if re.match(r"^(?:job location|location|worksite)\s*[:\-]", s, re.I)), "")
    if not location:
        # A client's or recruiter's address in a signature is insufficient evidence.
        spot = re.search(r"\b(?:based in|onsite in|hybrid in|role in|contract in|remote in|opening in|position in|location is)\s+([^.;\n]{2,70})", text, re.I)
        location = spot[1].strip() if spot else ""
    if not location:
        for line in lines:
            if re.search(r"\b(?:hiring|opening|position|role|contract|developer|engineer)\b",line,re.I):
                spot = re.search(r"\bin\s+([A-Z][a-zA-Z .-]+,\s*[A-Z]{2}\b)",line)
                if spot:
                    location = spot[1]
                    break
    return dict(id=identifier, title=title, text=text, author=author, location=location,
                published_at=date, url=url)


def browser_source(profile, login_only=False):
    from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
    by_id = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch_persistent_context(str(profile), headless=False,
            channel=os.environ.get("C2C_BROWSER_CHANNEL") or None)
        try:
            page = browser.pages[0] if browser.pages else browser.new_page()
            page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
            if "/feed" not in page.url or not page.locator("nav.global-nav, #global-nav").count():
                print("Complete LinkedIn sign-in in the project browser. Waiting for your feed.", flush=True)
                page.locator("nav.global-nav, #global-nav").first.wait_for(timeout=180000)
            if login_only:
                return []
            for query in QUERIES:
                page.goto(SEARCH + urlencode({"keywords": query, "sortBy": '"date_posted"',
                          "datePosted": '"past-24h"', "geoUrn": '["103644278"]'}), wait_until="domcontentloaded")
                cards = page.locator('div.feed-shared-update-v2, div[data-urn^="urn:li:activity:"]')
                page.locator('div.feed-shared-update-v2, div[data-urn^="urn:li:activity:"], .search-reusables__no-results, .search-reusables__no-results-message').first.wait_for(timeout=30000)
                for _ in range(7):
                    for card in cards.all():
                        urn = card.get_attribute("data-urn") or ""
                        match = re.fullmatch(r"urn:li:activity:(\d+)", urn)
                        if not match or urn in by_id:
                            continue
                        more = card.get_by_role("button", name=re.compile(r"see more|…more", re.I))
                        if more.count() and more.first.is_visible():
                            more.first.click(timeout=3000)
                        body = card.locator(".update-components-text, .feed-shared-update-v2__description")
                        if not body.count():
                            continue
                        author = card.locator(".update-components-actor__title span[aria-hidden=true], .update-components-actor__name span[aria-hidden=true]")
                        # LinkedIn activity IDs encode a Unix millisecond timestamp in the high bits.
                        stamp = datetime.fromtimestamp((int(match[1]) >> 22) / 1000, timezone.utc)
                        by_id[urn] = normalized(urn, body.first.inner_text(),
                            author.first.inner_text().strip() if author.count() else "",
                            stamp.isoformat(), "https://www.linkedin.com/feed/update/" + urn + "/")
                    before = cards.count()
                    page.mouse.wheel(0, 1600)
                    try:
                        cards.nth(before).wait_for(state="attached", timeout=2000)
                    except BrowserTimeout:
                        break
        finally:
            browser.close()
    return list(by_id.values())


def authorize():
    import keyring
    import requests
    client, secret = os.environ["LINKEDIN_CLIENT_ID"], os.environ["LINKEDIN_CLIENT_SECRET"]
    scopes = os.environ.get("LINKEDIN_SCOPES", "r_organization_social")
    key = client + "/" + scopes
    cached = json.loads(keyring.get_password("C2C Assessment", key) or "{}")
    if cached.get("expires", 0) > time.time() + 60:
        return cached["token"]
    state = secrets.token_urlsafe(32)
    redirect = "http://127.0.0.1:8765/callback"
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            q = parse_qs(parts.query)
            if parts.path != "/callback" or q.get("state") != [state]:
                self.send_error(400)
                return
            result.update(q)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Return to the assessment terminal.")

    with HTTPServer(("127.0.0.1", 8765), Callback) as server:
        server.timeout = 1
        webbrowser.open("https://www.linkedin.com/oauth/v2/authorization?" + urlencode({
            "response_type":"code", "client_id":client, "redirect_uri":redirect, "state":state, "scope":scopes}))
        end = time.monotonic() + 180
        while not result and time.monotonic() < end:
            server.handle_request()
    if "code" not in result:
        raise ValueError("LinkedIn authorization timed out or was declined.")
    response = requests.post("https://www.linkedin.com/oauth/v2/accessToken", timeout=20, data={
        "grant_type":"authorization_code", "code":result["code"][0], "client_id":client,
        "client_secret":secret, "redirect_uri":redirect})
    response.raise_for_status()
    data = response.json()
    keyring.set_password("C2C Assessment", key, json.dumps({"token": data["access_token"], "expires":time.time()+data["expires_in"]}))
    return data["access_token"]


def api_source():
    import requests
    authors = os.environ["LINKEDIN_AUTHORS"].split(",")
    version = os.environ["LINKEDIN_VERSION"]
    token = os.environ.get("LINKEDIN_ACCESS_TOKEN") or authorize()
    headers = {"Authorization":"Bearer " + token, "LinkedIn-Version":version, "X-Restli-Protocol-Version":"2.0.0"}
    rows = []
    for author in map(str.strip, authors):
        start = 0
        while True:
            response = requests.get("https://api.linkedin.com/rest/posts", headers=headers, timeout=20,
                params={"q":"author", "author":author, "sortBy":"CREATED", "count":50, "start":start})
            response.raise_for_status()
            page = response.json()
            old = False
            for item in page["elements"]:
                stamp = item.get("publishedAt")
                if not stamp or item.get("lifecycleState") != "PUBLISHED":
                    continue
                date = datetime.fromtimestamp(stamp/1000, timezone.utc)
                if (utcnow()-date).total_seconds() > 86400:
                    old = True
                    continue
                urn = item["id"]
                row = normalized(urn, item.get("commentary",""), "", date.isoformat(),
                    "https://www.linkedin.com/feed/update/" + urn + "/")
                row["author_urn"] = item.get("author",author)
                rows.append(row)
            if old or not any(x.get("rel") == "next" for x in page.get("paging",{}).get("links",[])):
                break
            start += 50
    return rows
