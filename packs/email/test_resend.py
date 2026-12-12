"""The email pack's sender for Resend, against a stand-in.

Nothing here reaches Resend. The service is a small HTTP server on this
machine's loopback address that answers the calls the tool makes the way the
service's documentation describes, and logs every call so a test can say what
was, and what was never, asked.

  python3 -m unittest discover -s packs/email -p 'test_*.py'
"""

import glob
import http.server
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse

PACK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(PACK))
TOOL = os.path.join(PACK, "send-resend", "resend.py")
sys.path[:0] = [os.path.join(PACK, "send-resend"), os.path.join(ROOT, "engine")]
import resend  # noqa: E402
import testkit_prose as prose  # noqa: E402

KEY = "re_test_secret_value_never_printed"
PEOPLE = ["ana@customer.example", "ben@customer.example", "cy@customer.example"]


def fresh_world():
    contacts = [{"id": "c%d" % i, "email": e, "first_name": "N%d" % i, "unsubscribed": False} for i, e in enumerate(PEOPLE)]
    contacts.append({"id": "c9", "email": "gone@customer.example", "unsubscribed": True})
    return {"domains": [{"id": "d1", "name": "news.paperboat.example", "status": "verified"}],
            "segments": {"seg-1": {"id": "seg-1", "name": "Customers who agreed to news"}},
            "contacts": {"seg-1": contacts},
            "broadcasts": {}, "emails": [], "calls": [], "send_answers": [], "emails_answer": 200}


class Stand(http.server.BaseHTTPRequestHandler):
    world = None

    def log_message(self, *a):
        pass

    def reply(self, status, doc):
        raw = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def handle_any(self, method):
        w = Stand.world
        url = urllib.parse.urlparse(self.path)
        parts = url.path.strip("/").split("/")
        body = self.body() if method in ("POST", "PATCH") else None
        w["calls"].append({"method": method, "path": url.path, "query": url.query, "body": body,
                           "auth": self.headers.get("Authorization"), "agent": self.headers.get("User-Agent"),
                           "idempotency": self.headers.get("Idempotency-Key")})
        if self.headers.get("Authorization") != "Bearer " + KEY:
            return self.reply(403, {"name": "validation_error", "message": "API key is invalid"})
        if not self.headers.get("User-Agent"):
            return self.reply(403, {"name": "validation_error", "message": "no user agent"})
        if method == "GET" and parts == ["domains"]:
            return self.reply(200, {"object": "list", "has_more": False, "data": w["domains"]})
        if method == "GET" and parts[0] == "segments":
            seg = w["segments"].get(parts[1])
            return self.reply(200, dict(seg, object="segment")) if seg else self.reply(404, {"name": "not_found"})
        if method == "GET" and parts == ["contacts"]:
            q = urllib.parse.parse_qs(url.query)
            rows = w["contacts"].get(q["segment_id"][0], [])
            start = 0
            if "after" in q:
                start = [r["id"] for r in rows].index(q["after"][0]) + 1
            limit = int(q.get("limit", ["20"])[0])
            page = rows[start:start + min(limit, 2)]   # small pages, so paging is exercised
            return self.reply(200, {"object": "list", "has_more": start + len(page) < len(rows), "data": page})
        if method == "POST" and parts == ["broadcasts"]:
            ident = "b%d" % (len(w["broadcasts"]) + 1)
            b = {k: body.get(k) for k in ("name", "from", "reply_to", "subject", "html", "text", "segment_id")}
            b.update(object="broadcast", id=ident, status="draft", scheduled_at=None, sent_at=None)
            if b["text"] is None:
                b["text"] = re.sub(r"<[^>]+>", "", b["html"] or "")
            w["broadcasts"][ident] = b
            return self.reply(200, {"object": "broadcast", "id": ident})
        if parts[0] == "broadcasts" and len(parts) >= 2:
            b = w["broadcasts"].get(parts[1])
            if not b:
                return self.reply(404, {"name": "not_found", "message": "Broadcast not found"})
            if method == "GET" and len(parts) == 2:
                return self.reply(200, b)
            if method == "PATCH" and len(parts) == 2:
                for k, v in body.items():
                    b[k] = v
                return self.reply(200, {"object": "broadcast", "id": b["id"]})
            if method == "POST" and parts[2:] == ["send"]:
                answer = w["send_answers"].pop(0) if w["send_answers"] else "ok"
                if answer == "hang-up":
                    b["status"] = "queued"
                    self.close_connection = True
                    self.wfile.flush()
                    self.connection.shutdown(2)
                    return None
                if answer == "busy":
                    return self.reply(429, {"name": "rate_limit_exceeded", "message": "Too many requests"})
                b["status"] = "scheduled" if body.get("scheduled_at") else "queued"
                b["scheduled_at"] = body.get("scheduled_at")
                return self.reply(200, {"id": b["id"]})
            if method == "POST" and parts[2:] == ["cancel"]:
                b["status"] = "draft" if b["status"] == "scheduled" else "canceled"
                return self.reply(200, {"id": b["id"]})
        if method == "POST" and parts == ["emails"]:
            if w["emails_answer"] != 200:
                return self.reply(w["emails_answer"], {"name": "validation_error", "message": "refused"})
            w["emails"].append(dict(body, idempotency=self.headers.get("Idempotency-Key")))
            return self.reply(200, {"id": "e%d" % len(w["emails"])})
        return self.reply(405, {"name": "method_not_allowed"})

    def do_GET(self):
        self.handle_any("GET")

    def do_POST(self):
        self.handle_any("POST")

    def do_PATCH(self):
        self.handle_any("PATCH")


HTML = """<!doctype html><html><head><title>Notes now sort themselves</title></head><body>
<p>Hi [[first-name|there]],</p>
<p>Your notes now sort themselves by date.</p>
<a href="https://app.paperboat.example/notes">Open your notes</a>
<p>Questions? Reply to this email.</p>
<p>You get this because you use Paperboat. <a href="[[opt-out-link]]">Stop these emails</a>.</p>
<p>[[postal-address]]</p>
</body></html>"""


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stand)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        Stand.world = self.world = fresh_world()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.cfg = os.path.join(self.dir, "email.json")
        self.write_cfg()
        self.pkg = os.path.join(self.dir, "pkg")
        os.makedirs(self.pkg)
        self.write_pkg()
        self.env = dict(os.environ, HOME=self.dir, ZUUBA_RESEND_KEY=KEY, ZUUBA_EMAIL_WAIT="0",
                        ZUUBA_RESEND_API="http://127.0.0.1:%d" % self.server.server_address[1])
        self.env.pop("ZUUBA_EMAIL_ACCESS", None)

    def write_cfg(self, **changes):
        cfg = {"project": "paperboat", "service": "resend", "from": "Paperboat <news@news.paperboat.example>",
               "reply_to": "hello@paperboat.example", "list": "seg-1", "postal_address": "1 Harbour Road, Portville"}
        cfg.update(changes)
        cfg = {k: v for k, v in cfg.items() if v is not None}
        with open(self.cfg, "w") as fh:
            json.dump(cfg, fh)

    def write_pkg(self, html=HTML, meta=None):
        with open(os.path.join(self.pkg, "email.html"), "w") as fh:
            fh.write(html)
        with open(os.path.join(self.pkg, "announcement.json"), "w") as fh:
            json.dump(meta or {"name": "notes-sort-themselves", "subject": "Notes now sort themselves"}, fh)

    def run_tool(self, *args, env=None):
        p = subprocess.run([sys.executable, TOOL] + list(args), capture_output=True, text=True, env=env or self.env)
        self.assertNotIn(KEY, p.stdout + p.stderr)
        for person in PEOPLE:
            self.assertNotIn(person, p.stdout + p.stderr, "an address on the list was printed")
        return p.returncode, json.loads(p.stdout)

    def calls(self, method=None, path=None):
        return [c for c in self.world["calls"] if (method is None or c["method"] == method)
                and (path is None or c["path"].rstrip("/").endswith(path))]

    def draft(self):
        code, doc = self.run_tool("draft", "--config", self.cfg, "--package", self.pkg)
        self.assertEqual(code, 0, doc)
        return doc


class Check(Base):
    def test_a_verified_domain_and_a_list_with_people_pass_and_people_are_counted_not_named(self):
        code, doc = self.run_tool("check", "--config", self.cfg)
        self.assertEqual(code, 0, doc)
        self.assertEqual(doc["list"], {"id": "seg-1", "name": "Customers who agreed to news", "people": 3, "opted-out": 1})
        self.assertGreater(len(self.calls("GET", "contacts")), 1, "the list is read to its end, page by page")

    def test_replies_must_reach_a_person(self):
        for reply in ("news@news.paperboat.example", "no-reply@paperboat.example", "team@news.paperboat.example"):
            self.write_cfg(reply_to=reply)
            code, doc = self.run_tool("check", "--config", self.cfg)
            self.assertEqual((code, doc["fault"]), (3, "reply-to"), reply)
        self.assertEqual(self.world["calls"], [], "a wrong reply address is refused before the service is asked")

    def test_a_domain_that_is_not_verified_is_refused(self):
        self.world["domains"][0]["status"] = "temporary_failure"
        code, doc = self.run_tool("check", "--config", self.cfg)
        self.assertEqual((code, doc["fault"]), (3, "domain"))
        self.assertIn("temporary_failure", doc["error"])

    def test_an_empty_list_is_refused(self):
        self.world["contacts"]["seg-1"] = []
        code, doc = self.run_tool("check", "--config", self.cfg)
        self.assertEqual((code, doc["fault"]), (3, "empty-list"))

    def test_a_setting_the_pack_does_not_know_or_a_missing_one_is_refused(self):
        self.write_cfg(postal_address=None, colour="blue")
        code, doc = self.run_tool("check", "--config", self.cfg)
        self.assertEqual(code, 2)
        self.assertIn("postal_address: needed", doc["error"])
        self.assertIn("colour", doc["error"])


class Draft(Base):
    def test_the_draft_is_made_in_the_service_and_a_test_copy_goes_to_the_reply_mailbox(self):
        doc = self.draft()
        b = self.world["broadcasts"][doc["broadcast"]]
        self.assertEqual(b["status"], "draft")
        self.assertIn("{{{contact.first_name|there}}}", b["html"])
        self.assertIn("{{{RESEND_UNSUBSCRIBE_URL}}}", b["html"])
        self.assertIn("1 Harbour Road, Portville", b["html"])
        self.assertNotIn("[[", b["html"])
        self.assertEqual(b["segment_id"], "seg-1")
        created = self.calls("POST", "broadcasts")[0]["body"]
        self.assertIs(created["send"], False, "a draft is made with send false")
        test, = self.world["emails"]
        self.assertEqual(test["to"], ["hello@paperboat.example"])
        self.assertEqual(test["subject"], b["subject"])
        self.assertNotIn("{{{", test["html"], "the test copy has its placeholders filled")
        self.assertIn("Hi there,", test["html"])
        self.assertTrue(test["idempotency"].endswith(doc["fingerprint"]))
        self.assertEqual(doc["list"]["people"], 3)
        self.assertEqual(doc["fingerprint"], resend.fingerprint(b))

    def test_nothing_is_ever_sent_to_the_list_while_drafting(self):
        self.draft()
        self.assertEqual(self.calls("POST", "send"), [])
        for email in self.world["emails"]:
            for person in PEOPLE:
                self.assertNotIn(person, email["to"])

    def test_a_draft_whose_test_copy_was_refused_has_no_fingerprint(self):
        self.world["emails_answer"] = 422
        code, doc = self.run_tool("draft", "--config", self.cfg, "--package", self.pkg)
        self.assertEqual((code, doc["fault"]), (1, "test-failed"))
        self.assertNotIn("fingerprint", doc)
        self.assertIn("broadcast", doc, "the draft that was made is named, so it can be found")

    def test_a_package_without_its_guards_is_refused_before_the_service_is_asked(self):
        bad = {
            "no opt-out": HTML.replace('<a href="[[opt-out-link]]">Stop these emails</a>', ""),
            "no postal address": HTML.replace("[[postal-address]]", ""),
            "a customer's address": HTML.replace("sort themselves", "sort themselves, as ana@customer.example asked"),
            "a bare web address": HTML.replace("Open your notes", "https://app.paperboat.example/notes"),
            "a picture on this machine": HTML.replace("<p>Hi", '<img src="hero-1200x630.jpg"><p>Hi'),
            "an unknown marker": HTML.replace("[[first-name|there]]", "[[last-name]]"),
        }
        for why, page in bad.items():
            self.write_pkg(page)
            code, doc = self.run_tool("draft", "--config", self.cfg, "--package", self.pkg)
            self.assertEqual((code, doc["fault"]), (3, "bad-package"), why)
        self.assertEqual(self.world["calls"], [])

    def test_a_draft_is_changed_in_place_only_while_it_is_a_draft(self):
        first = self.draft()
        self.write_pkg(HTML.replace("by date", "by date and by name"))
        code, second = self.run_tool("draft", "--config", self.cfg, "--package", self.pkg, "--broadcast", first["broadcast"])
        self.assertEqual(code, 0, second)
        self.assertEqual(second["broadcast"], first["broadcast"])
        self.assertNotEqual(second["fingerprint"], first["fingerprint"])
        self.assertEqual(len(self.world["emails"]), 2, "every new version gets its own test copy")
        self.world["broadcasts"][first["broadcast"]]["status"] = "sent"
        code, doc = self.run_tool("draft", "--config", self.cfg, "--package", self.pkg, "--broadcast", first["broadcast"])
        self.assertEqual((code, doc["fault"]), (3, "not-a-draft"))
        self.assertEqual(self.calls("PATCH"), self.calls("PATCH")[:1])


class Send(Base):
    def send(self, doc, *more, people=None):
        return self.run_tool("send", "--config", self.cfg, "--broadcast", doc["broadcast"], "--fingerprint",
                             doc["fingerprint"], "--people", str(people if people is not None else doc["list"]["people"]), *more)

    def test_the_approved_draft_is_sent_once_and_never_again(self):
        doc = self.draft()
        code, sent = self.send(doc)
        self.assertEqual(code, 0, sent)
        self.assertEqual(sent["status"], "queued")
        code, again = self.send(doc)
        self.assertEqual((code, again["fault"]), (3, "not-a-draft"))
        self.assertEqual(len(self.calls("POST", "send")), 1)

    def test_a_draft_changed_after_approval_is_not_sent(self):
        doc = self.draft()
        self.world["broadcasts"][doc["broadcast"]]["subject"] = "Something else"
        code, out = self.send(doc)
        self.assertEqual((code, out["fault"]), (3, "not-what-was-approved"))
        self.assertEqual(self.calls("POST", "send"), [])

    def test_a_list_that_grew_since_approval_is_asked_again(self):
        doc = self.draft()
        self.world["contacts"]["seg-1"].append({"id": "c10", "email": "new@customer.example", "unsubscribed": False})
        code, out = self.send(doc)
        self.assertEqual((code, out["fault"]), (3, "more-people"))
        self.assertEqual(self.calls("POST", "send"), [])
        code, out = self.send(doc, people=2)
        self.assertEqual(out["fault"], "more-people")

    def test_a_send_with_no_answer_is_may_have_gone_and_is_not_retried(self):
        doc = self.draft()
        self.world["send_answers"] = ["hang-up"]
        code, out = self.send(doc)
        self.assertEqual((code, out["fault"]), (1, "may-have-gone"))
        self.assertEqual(len(self.calls("POST", "send")), 1)
        code, out = self.send(doc)
        self.assertEqual(out["fault"], "not-a-draft", "the service holds it as gone, so it is never sent again")

    def test_a_send_the_service_turned_away_changed_nothing_and_is_not_retried_by_itself(self):
        doc = self.draft()
        self.world["send_answers"] = ["busy"]
        code, out = self.send(doc)
        self.assertEqual((code, out["fault"]), (3, "refused"))
        self.assertEqual(len(self.calls("POST", "send")), 1)

    def test_a_time_given_schedules_it_and_only_a_scheduled_or_queued_one_can_be_stopped(self):
        doc = self.draft()
        code, out = self.run_tool("cancel", "--config", self.cfg, "--broadcast", doc["broadcast"])
        self.assertEqual((code, out["fault"]), (3, "cannot-cancel"))
        code, out = self.send(doc, "--at", "2026-12-03T09:00:00Z")
        self.assertEqual((code, out["status"]), (0, "scheduled"))
        code, out = self.run_tool("cancel", "--config", self.cfg, "--broadcast", doc["broadcast"])
        self.assertEqual((code, out["status"]), (0, "draft"))

    def test_status_never_hands_out_a_fingerprint(self):
        doc = self.draft()
        code, out = self.run_tool("status", "--config", self.cfg, "--broadcast", doc["broadcast"])
        self.assertEqual(code, 0)
        self.assertNotIn("fingerprint", out)
        self.assertNotIn(doc["fingerprint"], json.dumps(out))


class Access(Base):
    def test_the_key_comes_from_the_access_file_and_one_others_can_read_is_refused(self):
        env = dict(self.env)
        env.pop("ZUUBA_RESEND_KEY")
        folder = os.path.join(self.dir, ".zuuba", "paperboat")
        os.makedirs(folder)
        path = os.path.join(folder, "email.env")
        with open(path, "w") as fh:
            fh.write("ZUUBA_RESEND_KEY=%s\n" % KEY)
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        code, doc = self.run_tool("check", "--config", self.cfg, env=env)
        self.assertEqual(code, 0, doc)
        os.chmod(path, 0o644)
        code, doc = self.run_tool("check", "--config", self.cfg, env=env)
        self.assertEqual((code, doc["fault"]), (1, "no-access"))

    def test_no_key_is_no_call(self):
        env = dict(self.env)
        env.pop("ZUUBA_RESEND_KEY")
        code, doc = self.run_tool("check", "--config", self.cfg, env=env)
        self.assertEqual((code, doc["fault"]), (1, "no-access"))
        self.assertEqual(self.world["calls"], [])

    def test_every_call_carries_the_key_and_a_name_and_is_one_the_tool_lists(self):
        doc = self.draft()
        self.run_tool("send", "--config", self.cfg, "--broadcast", doc["broadcast"], "--fingerprint", doc["fingerprint"],
                      "--people", "3")
        for c in self.world["calls"]:
            self.assertEqual(c["auth"], "Bearer " + KEY)
            self.assertTrue(c["agent"])
            parts = c["path"].strip("/").split("/")
            kind = parts[0] + ("/" + parts[2] if len(parts) > 2 else "")
            self.assertIn((c["method"], kind), resend.Service.CALLS)

    def test_a_stand_in_must_be_on_this_machine(self):
        env = dict(self.env, ZUUBA_RESEND_API="http://example.org")
        code, doc = self.run_tool("check", "--config", self.cfg, env=env)
        self.assertEqual((code, doc["fault"]), (2, "bad-address"))

    def test_the_key_is_never_an_argument(self):
        with open(TOOL) as fh:
            text = fh.read()
        for option in re.findall(r'add_argument\("(--[a-z-]+)"', text):
            self.assertNotRegex(option, r"token|key|secret|password")
        self.assertNotRegex(text, r"open\([^)]*[\"'][wax]\+?b?[\"']", "the tool writes no file")


class Pages(unittest.TestCase):
    PAGES = [os.path.join(PACK, "README.md")] + sorted(glob.glob(os.path.join(PACK, "*", "SKILL.md")))

    def test_the_sender_is_a_skill_with_its_tool_beside_it(self):
        prose.check_skill_format(self, os.path.join(PACK, "send-resend"))
        with open(os.path.join(PACK, "send-resend", "SKILL.md")) as fh:
            self.assertIn("`resend.py`", fh.read())

    def test_they_hold_no_projects_facts_and_name_no_ai_tool(self):
        prose.check_no_project_facts(self, self.PAGES)
        prose.check_plain_words(self, self.PAGES)
        prose.check_commands(self, self.PAGES)
        prose.check_settings(self, self.PAGES)
        prose.check_keys(self, self.PAGES)

    def test_the_page_lists_every_fault_the_tool_can_give(self):
        with open(TOOL) as fh:
            raised = set(re.findall(r'Stop\(\s*"([a-z-]+)"', fh.read())) | {"tool-broke"}
        with open(os.path.join(PACK, "send-resend", "SKILL.md")) as fh:
            page = fh.read()
        listed = set(re.findall(r"^\| `([a-z-]+)` \|", page, re.M)) - {"fault"}   # the table's heading
        self.assertEqual(raised, listed)

    def test_the_example_configuration_is_one_the_tool_accepts(self):
        cfg = resend.load_config(os.path.join(PACK, "email.example.json"))
        resend.check_addresses(cfg)

    def test_the_day_the_documentation_was_read_is_written(self):
        with open(os.path.join(PACK, "send-resend", "SKILL.md")) as fh:
            self.assertRegex(fh.read(), r"Read on \d{4}-\d{2}-\d{2}")


if __name__ == "__main__":
    unittest.main()
