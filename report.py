import csv
import json
from collections import Counter
from html import escape
from pathlib import Path



def export(directory, rows, history, mode):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory/"review.json").write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding="utf-8")
    def table(filename, fields, records):
        with (directory/filename).open("w",encoding="utf-8-sig",newline="") as f:
            writer = csv.writer(f)
            writer.writerow(fields)
            for values in records:
                writer.writerow(["'"+x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x for x in values])
    table("recruiters.csv",["recruiter_name","recruiter_email","role","post_url","job_description","published_at","decision"],
          ([r.get("author"),", ".join(r["emails"]),r.get("title"),r.get("url"),r.get("text"),r.get("published_at"),r["reason"]] for r in rows))
    fields = ["candidate","email","step","status","at","subject","message_id","replied"]
    table("email_sent_history.csv",fields,([h[f] for f in fields] for h in history))
    e = lambda value: escape(str(value or ""))
    eligible = [r for r in rows if r["eligible"]]
    count = Counter(r["reason"] for r in rows if not r["eligible"])
    sent = sum(h["status"]=="sent" for h in history)
    title = "Recruiter review"
    demo = mode == "Sample posts"
    cards = "".join(f'<div><small>{k}</small><b>{v}</b></div>' for k,v in [
        ("Posts reviewed",len(rows)),("Eligible contacts",len(eligible)),("Set aside",len(rows)-len(eligible)),
        ("Local SMTP receipts" if demo else "Accepted by SMTP",sent)])
    contacts = "".join(f'<tr><td><strong>{e(r["author"] or "Recruiter")}</strong><br>{e(r["email"])}</td><td>{e(r["title"])}</td><td>{e(r["location"])}</td></tr>' for r in eligible)
    reasons = "".join(f'<li>{e(reason)} <b>{n}</b></li>' for reason,n in count.most_common())
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#111e28;color:#edf5f5;font:16px/1.5 'Segoe UI',sans-serif}}main{{max-width:1260px;margin:auto;padding:48px 5vw}}
header{{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #3a4e5a;padding-bottom:16px}}header strong{{letter-spacing:2px;font-size:14px}}header span,small{{color:#a6c2c4}}
h1{{font:normal clamp(38px,5vw,64px) Georgia;margin:28px 0 6px}}p{{color:#b8cbd1;margin:0 0 26px}}.stats,.grid{{display:grid;gap:16px}}.stats{{grid-template-columns:repeat(4,1fr)}}.stats div,section{{background:#192d39;border:1px solid #395260;border-radius:12px;padding:20px}}.stats b{{display:block;color:#a0ebce;font-size:40px;line-height:1.15}}.grid{{grid-template-columns:3fr 2fr;margin-top:20px}}h2{{font:normal 25px Georgia;margin:0 0 12px}}table{{border-collapse:collapse;width:100%}}td,th,li{{text-align:left;padding:8px 0;border-bottom:1px solid #324955;font-size:14px}}th{{color:#9fb8c2}}td{{padding-right:10px}}ul{{list-style:none;padding:0;margin:0}}li b{{float:right;color:#a0ebce}}@media(max-width:760px){{.grid{{grid-template-columns:1fr}}.stats{{grid-template-columns:1fr 1fr}}main{{padding:22px 14px}}}}</style>
<main><header><strong>C2C / OUTREACH</strong><span>{e(mode)}</span></header><h1>{title}</h1><p>Java contracts · United States · Rolling 24 hours</p>
<div class="stats">{cards}</div><div class="grid"><section><h2>Eligible contacts</h2><table><tr><th>Contact</th><th>Opening</th><th>Location</th></tr>{contacts}</table></section>
<section><h2>Filter decisions</h2><ul>{reasons}</ul></section></div></main></html>"""
    (directory/"report.html").write_text(html,encoding="utf-8")
