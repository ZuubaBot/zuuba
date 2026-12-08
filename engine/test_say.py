"""Saying something to the user: the manager writes Markdown, the user reads it
formatted on the chat channel.

The contract: headings, bold, italics, code, links, lists, quotes and tables
come out in the channel's own formatting and nothing inside code is read as
formatting; snake_case and arithmetic stay as written; a message too long for
one goes in parts cut between blocks; a part the channel refuses as formatted
goes again as the plain text it was written as; only the first part answers the
user's message; with no token or no paired phone nothing is sent and the answer
says why.

  python3 -m unittest discover -s engine -p 'test_*.py'
"""

import http.server
import json
import os
import ssl
import sys
import threading
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import context  # noqa: E402
from testkit import T0, World  # noqa: E402

chat = context.load_driver("telegram", "chat_channel")


def html(text):
    return "\n\n".join(h for h, _ in chat.format_message(text))


class Formatting(unittest.TestCase):
    def test_markdown_becomes_the_channels_own_formatting(self):
        self.assertEqual(html("## Morning report"), "<b>Morning report</b>")
        self.assertEqual(html("**Shipped:** #42, *maca*, _now_, ~~old~~"),
                         "<b>Shipped:</b> #42, <i>maca</i>, <i>now</i>, <s>old</s>")
        self.assertEqual(html("- one\n* two\n  + three"), "1. one\n\n2. two\n\n  1. three")
        self.assertEqual(html("> held _back_"), "<blockquote>held <i>back</i></blockquote>")
        self.assertEqual(html("see [the PR](https://x.test/p?a=1&b=2)"),
                         'see <a href="https://x.test/p?a=1&amp;b=2">the PR</a>')

    def test_lists_keep_numbers_on_retry_and_restart_at_each_heading(self):
        source = "**Open**\n- First\n\n- Second\n  • Detail\n- Third\n**Next**\n- Act\n7) Original\n- Last"
        rich, plain = chat.format_message(source)[0]
        points = "1. First\n\n2. Second\n\n  1. Detail\n\n3. Third"
        self.assertEqual(rich, "<b>Open</b>\n\n" + points + "\n\n<b>Next</b>\n\n1. Act\n\n7. Original\n\n8. Last")
        self.assertIn(points, plain)
        self.assertIn("7. Original\n\n8. Last", plain)
        self.assertEqual(html("```\n- literal\n```"), "<pre><code>- literal</code></pre>")

    def test_what_is_not_formatting_stays_as_written_and_is_escaped(self):
        self.assertEqual(html("fix_login_flow v1.2.3: 3 * 4 < 5 & a_b_c"),
                         "fix_login_flow v1.2.3: 3 * 4 &lt; 5 &amp; a_b_c")
        self.assertEqual(html("run `zuuba up && **not bold**`"),
                         "run <code>zuuba up &amp;&amp; **not bold**</code>")
        self.assertEqual(html("```sh\necho <x> *y*\n```"),
                         '<pre><code class="language-sh">echo &lt;x&gt; *y*</code></pre>')

    def test_session_heading_repeats_on_every_part_and_plain_fallback(self):
        title = "**Finished - A < B**"
        body = "## Results\n- First\n\n\n- Second\n**Next**\nRead the report."
        rich, plain = chat.format_message(title + "\n" + body)[0]
        self.assertEqual(rich, "<b>Finished - A &lt; B</b>\n\n<b>Results</b>\n\n1. First\n\n2. Second\n\n<b>Next</b>\nRead the report.")
        self.assertIn("1. First\n\n2. Second\n\n**Next**", plain)
        parts = chat.format_message(title + "\n" + "x" * 8000 + "\n- Last")
        self.assertGreater(len(parts), 1)
        for rich, plain in parts:
            self.assertTrue(plain.startswith("Finished - A < B\n\n"))
            self.assertLessEqual(len(plain), chat.LIMIT)
            if rich:
                self.assertTrue(rich.startswith("<b>Finished - A &lt; B</b>\n\n"))
                self.assertLessEqual(len(rich), chat.LIMIT)

    def test_a_table_stacks_labeled_fields_for_a_phone(self):
        self.assertEqual(html("| Item | Phase |\n|---|:--|\n| #12 **auth** | review |\n| #3 | build |"),
                         "1. <b>Item</b>  #12 <b>auth</b>\n<b>Phase</b>  review\n\n2. <b>Item</b>  #3\n<b>Phase</b>  build")

    def test_a_long_message_goes_in_parts_cut_between_blocks(self):
        line = "word " * 150
        parts = chat.format_message("\n".join([line] * 12))
        self.assertGreater(len(parts), 1)
        for rendered, plain in parts:
            self.assertLessEqual(len(rendered), chat.LIMIT)
            self.assertTrue(all(x.strip() == line.strip() for x in plain.split("\n")))
        huge = chat.format_message("x" * (chat.LIMIT + 10))
        self.assertEqual([(h, len(p)) for h, p in huge], [(None, chat.LIMIT), (None, 10)])


class Trust(unittest.TestCase):
    def test_a_python_with_an_empty_certificate_store_trusts_the_systems(self):
        bundle = next((p for p in chat.SYSTEM_CERTIFICATES if os.path.isfile(p)), None)
        if not bundle:
            self.skipTest("this machine keeps no system certificate bundle where the driver looks")
        saved = {key: os.environ.get(key) for key in ("SSL_CERT_FILE", "SSL_CERT_DIR")}
        try:
            os.environ["SSL_CERT_FILE"] = os.environ["SSL_CERT_DIR"] = os.path.join(os.sep, "nowhere")
            self.assertEqual(ssl.create_default_context().cert_store_stats()["x509_ca"], 0)   # the broken Python
            self.assertGreater(chat._tls().cert_store_stats()["x509_ca"], 0)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class Channel(http.server.BaseHTTPRequestHandler):
    got, refuse_formatted = [], False

    def do_POST(self):
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        form = {key: value[0] for key, value in form.items()}
        Channel.got.append(form)
        if Channel.refuse_formatted and "parse_mode" in form:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"ok":false,"description":"Bad Request: can\'t parse entities"}')
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"ok": True, "result": {"message_id": len(Channel.got)}}).encode())

    def log_message(self, *_args):
        pass


class Say(unittest.TestCase):
    def setUp(self):
        Channel.got, Channel.refuse_formatted = [], False
        server = http.server.HTTPServer(("127.0.0.1", 0), Channel)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.real = dict(ZUUBA_NO_NOTIFY=None, ZUUBA_TELEGRAM_API="http://127.0.0.1:%d" % server.server_address[1])
        self.a = World(self).machine("maca")
        self.a.at(T0)
        self.folder = os.path.join(self.a.dir, "telegram")
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, "access.json"), "w") as fh:
            json.dump({"allowFrom": ["777"]}, fh)
        with open(os.path.join(self.folder, ".env"), "w") as fh:
            fh.write("TELEGRAM_BOT_TOKEN=123:abc\n")

    def test_the_user_reads_it_formatted_as_an_answer_to_their_message(self):
        r = self.a.run("say", "**Shipped:** #42", "--reply-to", "9", **self.real)
        self.assertEqual((r.status, r.json["ok"], r.json["sent"], r.json["plain"]), (0, True, [1], 0), r)
        got = Channel.got[0]
        self.assertEqual((got["chat_id"], got["parse_mode"], got["text"]), ("777", "HTML", "<b>Update - zuuba-demo</b>\n\n<b>Shipped:</b> #42"))
        self.assertEqual(json.loads(got["reply_parameters"])["message_id"], 9)

    def test_a_part_refused_as_formatted_goes_again_as_written(self):
        Channel.refuse_formatted = True
        r = self.a.run("say", "**Shipped:** #42", **self.real)
        self.assertEqual((r.json["ok"], r.json["plain"]), (True, 1), r)
        self.assertEqual([("parse_mode" in g, g["text"]) for g in Channel.got],
                         [(True, "<b>Update - zuuba-demo</b>\n\n<b>Shipped:</b> #42"), (False, "Update - zuuba-demo\n\n**Shipped:** #42")])

    def test_only_the_first_part_answers_the_users_message(self):
        env = dict(os.environ)
        try:
            os.environ.pop("ZUUBA_NO_NOTIFY", None)
            os.environ["ZUUBA_TELEGRAM_API"] = self.real["ZUUBA_TELEGRAM_API"]
            r = chat.send("\n".join(["word " * 150] * 12), "777", self.folder, reply_to="9")
        finally:
            os.environ.clear()
            os.environ.update(env)
        self.assertTrue(r["ok"], r)
        self.assertGreater(len(Channel.got), 1)
        self.assertEqual(["reply_parameters" in g for g in Channel.got], [True] + [False] * (len(Channel.got) - 1))

    def test_with_no_token_nothing_is_sent_and_the_answer_says_why(self):
        os.remove(os.path.join(self.folder, ".env"))
        r = self.a.run("say", "hello", **self.real)
        self.assertEqual((r.status, r.json["ok"]), (0, False), r)
        self.assertRegex(r.json["error"], "no bot token")
        self.assertEqual(Channel.got, [])

    def test_an_empty_message_is_bad_usage(self):
        self.assertEqual(self.a.run("say", "  ", **self.real).status, 2)


if __name__ == "__main__":
    unittest.main()
