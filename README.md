# C2C recruiter outreach

## Interactive web demo

Open the [live workspace](https://c2c-outreach-assessment.vercel.app) or browse the [GitHub repository](https://github.com/officialankit18/c2c-outreach-assessment).

Run `python webserver.py` and open `http://127.0.0.1:8766`. The web workspace uses the same Python review rules as the CLI. You can filter and search results, import posts as JSON, export a CSV and download an email draft with the sample PDF attached. The walkthrough and source download are available on the page.

Vercel serves `public` and the stateless Python function in `api/index.py`. The web endpoint reviews posts and prepares sample drafts. Live LinkedIn browser sessions, Word conversion, the persistent outreach ledger and Gmail operations run through the local Python commands below. Git pushes can trigger Vercel deployments once the repository is connected.

Find recent US Java contract openings, review the evidence, and prepare one email per candidate and recruiter. The command line follows the workflow in the hiring walkthrough. The HTML report and CSV exports let an operator inspect each run.

## Run the demo on Windows

Open PowerShell in the folder containing this README. Use Python 3.10 or later. The first two commands set up a fresh copy.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py demo
.\.venv\Scripts\python -m unittest -v
```

Each demo run creates a timestamped folder under `runs`. Open its `report.html` and a message under `mail`. The demo sends ten fictional posts to the review API and delivers two MIME messages to a loopback SMTP server. It needs no accounts. The fictional candidate, sample template and PDF are in `examples`. A second delivery attempt in the same run demonstrates duplicate suppression.

| Sample | Decision | Evidence |
|---|---|---|
| Austin payments contract | Eligible | US worksite, Java developer role, C2C and one published email |
| US remote Java backend opening | Eligible | W2 or C2C accepted |
| Second post from the Austin recruiter | Duplicate | Latest eligible post wins |
| Toronto opening for a US client | Set aside | The worksite is in Canada |
| Bench sales hotlist | Set aside | Consultant availability advertisement |
| Full-time, W2 only | Set aside | Explicit restriction on contract type |
| Post published 26 hours ago | Set aside | Outside the rolling 24-hour window |

## Collect posts

**Browser search.** Install Chromium once and sign in on LinkedIn’s own page. The project reuses its dedicated profile under `runs/linkedin-profile` until LinkedIn requires another sign-in.

```powershell
.\.venv\Scripts\python -m playwright install chromium
.\.venv\Scripts\python main.py login
.\.venv\Scripts\python main.py collect --source browser
```

For installed Chrome, set `$env:C2C_BROWSER_CHANNEL='chrome'` instead of installing Chromium. The search requests recent posts, US geography and the last 24 hours. The first query excludes Bench, Sales, W2, Full-Time and Hotlist. A second Java Developer + C2C query recovers mixed offers. The collector merges results by activity ID, expands visible text and reads the published author and URL. Cards without an activity ID or readable body are skipped. Browser mode derives activity time from the ID. This route depends on the signed-in account and current LinkedIn layout.

**LinkedIn Posts API.** Run `main.py collect --source linkedin-api` with the environment variables below. This route pages through posts from permitted authors and applies local keyword and eligibility filters. It retains the author URN when a name is unavailable.

| Variable | Value |
|---|---|
| LINKEDIN_AUTHORS | Comma-separated organization or member URNs the application can read |
| LINKEDIN_VERSION | Currently supported YYYYMM API version |
| LINKEDIN_ACCESS_TOKEN | Existing authorized token, or use the sign-in flow below |
| LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET | Credentials for the authorization-code flow |
| LINKEDIN_SCOPES | App-approved read scopes for the configured authors |

For browser-based OAuth consent, register `http://127.0.0.1:8765/callback` if supported by the app configuration. Successful authorization caches the token with its expiry in the system keyring. Organization and member read access require different permissions. [LinkedIn Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api) · [Authorization-code flow](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow)

**Team feed.** Run `main.py collect --source json --file posts.json` to review an exported post array or an object containing a `posts` array.

## Review API

Run `main.py serve` for the loopback service on port 8764. `GET /health` checks readiness. `POST /v1/review` returns a decision, matched terms and published addresses for each post. The endpoint performs review only.

```json
{"posts":[{"id":"post-01","author":"Morgan Lee","title":"Java Developer","location":"Austin, TX","published_at":"2026-12-17T03:00:00Z","text":"Hiring a Java Developer on C2C. Contact morgan@example.com."}]}
```

Replace the timestamp with a recent one when trying the example. For the demo request in full, see the generated `request.json`. A time-zone offset is required. The time window includes exactly 24 hours ago. Future timestamps, unknown job locations and ambiguous contact lists stay out of the queue. The rules favor explicit job titles and locations and can miss qualifying posts with unusual wording.

## Prepare outreach

Create a private client profile following `examples/profile.json`. Supply a distinct candidate name, verified skills, sender name, PDF résumé, and the intended CC and BCC recipients. Paths are relative to the profile file. Enter the team's exact wording in a separate JSON file with keys `subject`, `body` and `followup`. Available placeholders are `{first_name}`, `{location}`, `{title}`, `{candidate}`, `{sender_name}`, `{hook}` and `{post_url}`.

Set `GMAIL_EMAIL` in the local environment for previews and `GMAIL_APP_PASSWORD` for live Gmail SMTP and IMAP. Keep credentials, client résumés, browser profiles and live output private. Run the following commands with the project Python interpreter.

```powershell
.\.venv\Scripts\python main.py outreach --profile clients/profile.json --template clients/team.json
.\.venv\Scripts\python main.py outreach --profile clients/profile.json --template clients/team.json --dispatch
.\.venv\Scripts\python main.py batch --profiles clients/a.json clients/b.json --template clients/team.json --limit 20
.\.venv\Scripts\python main.py sync
.\.venv\Scripts\python main.py followup --profile clients/profile.json --template clients/team.json --days 7 --dispatch
.\.venv\Scripts\python main.py report
```

The preview writes EML files. Dispatch shows each envelope and body and asks for `SEND`. SQLite reserves each candidate, recipient and outreach step before transmission. The daily UTC cap spans all candidates. An uncertain SMTP result keeps its reservation. Check the Message-ID in Sent mail before reconciling a `check delivery`, `partial` or `reserved` record.

Reply sync reads Gmail headers in batches and matches sender plus thread reference. Follow-ups first sync replies and then select unanswered messages at least seven days old by default. Each follow-up carries the original Message-ID and is limited to one per candidate/contact pair.

**Résumé customization.** A PDF profile attaches the supplied original. Add `resume_docx` to rank existing Word list bullets within each contiguous bullet group and export a tailored PDF with Microsoft Word. Keep separate projects in separate groups. The default ranker uses word overlap. Set `use_ai` to true and configure `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` for AI ranking. In that mode the provider receives the job text and existing bullets. The app accepts only a valid permutation of the original bullet indexes. Moving complete paragraphs preserves formatting and the candidate’s original statements. Tailoring requires a DOCX master and desktop Word.

## Discussion notes

* The worksite determines US eligibility. A US client mentioned in a Canadian job description is insufficient.
* Multiple addresses require review. Guessing which one belongs to the recruiter would risk contacting the wrong person.
* The latest matching post wins within a run. The SQLite ledger prevents repeat sends across runs and reserves the send before SMTP so an uncertain delivery can be reconciled.
* `recruiters.csv` records each decision. `email_sent_history.csv` records recipients, candidates, Message-IDs, delivery and reply state. The HTML report summarizes the current collection and the ledger for its run.
* The local demo exercises HTTP review, filtering, message construction, SMTP acceptance and attachments. Unit tests also cover API pagination with mocked responses, uncertain delivery, time boundaries and threaded replies. Local Chromium fixtures verified both search passes and card extraction. A desktop Word test verified bullet order, retained bold formatting and PDF export. Live LinkedIn, Gmail and cloud ranking still need validation with the team’s accounts.

Project references include the [blueprint](https://drive.google.com/file/d/12jGC3sTEwse_EEKPrAwMIJeX7As6IWQM/view) and [hiring walkthrough](https://youtu.be/CGZ1gUukQm8).
