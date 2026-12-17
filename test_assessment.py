from datetime import timedelta
from email import message_from_bytes,policy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

from assessment import assess, review, utcnow
from demo import run
from outreach import build_message, due, ledger, load_json, match_reply, send_once
from service import validate
from sources import api_source, normalized
from tailor import rank_bullets

EX = Path(__file__).resolve().parent/"examples"


class Rules(TestCase):
    def setUp(self):
        self.now = utcnow()
        self.post = dict(id="p", title="Java Developer", text="Java Developer C2C. dev@example.org",
                         location="Austin, TX",published_at=self.now.isoformat())

    def check(self, **updates):
        return assess(dict(self.post,**updates),self.now)

    def test_inclusive_boundary(self):
        for delta, ok in [(timedelta(hours=-24),True),(timedelta(hours=-24,microseconds=-1),False),(timedelta(seconds=1),False)]:
            self.assertEqual(self.check(published_at=(self.now+delta).isoformat())["eligible"],ok)
        self.assertFalse(self.check(published_at="2026-12-17")["eligible"])

    def test_country_context(self):
        self.assertFalse(self.check(location="Remote",text="US client Java Developer C2C dev@example.org")["eligible"])
        self.assertFalse(self.check(country="CA")["eligible"])
        self.assertTrue(self.check(country="US")["eligible"])

    def test_multiple_addresses_and_negation(self):
        for suffix in [" and second@example.org", " No C2C.", " W2 only", " C2C not accepted", " C2C: No", " W2-only", " Not open to C2C"]:
            self.assertFalse(self.check(text=self.post["text"]+suffix)["eligible"])
        self.assertTrue(self.check(text=self.post["text"]+" W2 or C2C")["eligible"])

    def test_source_validation(self):
        for malformed in [None,{},[{}],[dict(self.post,author=7)]]:
            with self.assertRaises(ValueError):
                validate(malformed)

    def test_normalize_post(self):
        row=normalized("1","Title: Java Developer\nLocation: Boston, MA\nC2C | Contact dev@example.org","",self.now.isoformat(),"")
        self.assertTrue(assess(row,self.now)["eligible"])
        self.assertEqual(row["title"],"Java Developer")

    def test_api_pagination_and_headers(self):
        stamp=int(self.now.timestamp()*1000)
        def page(number, links):
            response=Mock()
            response.json.return_value={"elements":[{"id":f"urn:li:share:{number}","publishedAt":stamp,
                "lifecycleState":"PUBLISHED","commentary":"Java Developer"}],"paging":{"links":links}}
            return response
        env={"LINKEDIN_AUTHORS":"urn:li:organization:123","LINKEDIN_VERSION":"202611","LINKEDIN_ACCESS_TOKEN":"sample"}
        with patch.dict("os.environ",env), patch("requests.get",side_effect=[page(1,[{"rel":"next"}]),page(2,[])]) as get:
            self.assertEqual(len(api_source()),2)
            self.assertEqual(get.call_args.kwargs["params"]["start"],50)
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"],"Bearer sample")

    def test_preserve_resume_evidence(self):
        bullets=["Built a Kafka consumer.","Built a PostgreSQL report."]
        self.assertEqual(rank_bullets(bullets,"PostgreSQL report"),[1,0])


class Delivery(TestCase):
    def test_capture_and_retry(self):
        with TemporaryDirectory() as tmp:
            folder=run(Path(tmp))
            mail=list((folder/"mail").glob("*.eml"))
            self.assertEqual(len(mail),2)
            for file in mail:
                msg=message_from_bytes(file.read_bytes(),policy=policy.default)
                self.assertTrue(next(msg.iter_attachments()).get_payload(decode=True).startswith(b"%PDF-"))
                self.assertTrue(msg["Message-ID"])
            self.assertEqual(sum(row["eligible"] for row in load_json(folder/"review.json")),2)

    def test_reply_thread_and_ambiguous_delivery(self):
        profile=load_json(EX/"profile.json")
        profile["bcc"]=["audit@example.net"]
        row=load_json(EX/"posts.json")[0] | {"email":"morgan@example.com"}
        template=load_json(EX/"template.json")
        msg,envelope=build_message(row,profile,template,"desk@example.org",resume=EX/profile["resume"])
        self.assertIn("audit@example.net",envelope)
        self.assertNotIn("Bcc",msg)
        candidate=profile["candidate"]
        with ledger(":memory:") as db:
            smtp=Mock()
            smtp.send_message.side_effect=OSError("lost response")
            with self.assertRaises(OSError):
                send_once(db,smtp,msg,envelope,row,candidate)
            self.assertEqual(send_once(db,smtp,msg,envelope,row,candidate),"Duplicate skipped")
            self.assertEqual(db.execute("SELECT status FROM history").fetchone()[0],"check delivery")
            db.execute("UPDATE history SET status='sent', at=?",((utcnow()-timedelta(days=8)).isoformat(),))
            record=due(db,candidate,7)[0]
            follow,_=build_message(row,profile,template,"desk@example.org",record,EX/profile["resume"])
            self.assertEqual(follow["In-Reply-To"],msg["Message-ID"])
            def reply(sender):
                return f'From: {sender}\r\nIn-Reply-To: {msg["Message-ID"]}\r\n\r\n'.encode()
            self.assertEqual(match_reply(db,reply("other@example.org")),0)
            self.assertEqual(match_reply(db,reply(row["email"])),1)
            self.assertEqual(due(db,candidate,7),[])


if __name__=="__main__":
    main()
