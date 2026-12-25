import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from runner import run, template


class FakeSlack(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(b"no_service" if self.server.status != 200 else b"ok")

    def log_message(self, *_):
        pass


class NotifySlack(unittest.TestCase):
    def setUp(self):
        self.slack = HTTPServer(("127.0.0.1", 0), FakeSlack)
        self.slack.got, self.slack.status = [], 200
        threading.Thread(target=self.slack.serve_forever, daemon=True).start()
        self.addCleanup(self.slack.server_close)
        self.addCleanup(self.slack.shutdown)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name, "work")
        self.cwd.mkdir()

    def send(self, status="success", environment="", message="fix: x"):
        message_expression = "github.event.head_commit.message || github.event.pull_request.title"
        result = run(
            template("shared/notify-slack.yml"), self.cwd,
            {"inputs.status": status, "inputs.environment": environment, message_expression: message,
             "secrets.SLACK_WEBHOOK": f"http://127.0.0.1:{self.slack.server_port}/s3cret"},
            {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "me/shop", "GITHUB_RUN_ID": "7",
             "GITHUB_WORKFLOW": "CI", "GITHUB_REF_NAME": "main", "GITHUB_SHA": "0123456789abcdef",
             "PATH": os.environ["PATH"]},
        )
        self.assertEqual(result.status, 0, result.log)
        self.assertNotIn("s3cret", result.log)
        return result

    def test_message(self):
        self.send("failure", "production", "fix: a\n\nmore")
        (message,) = self.slack.got[0]["attachments"]
        self.assertEqual(message, {
            "color": "#e01e5a",
            "fallback": "CI failed on production",
            "text": "*<https://github.com/me/shop/actions/runs/7|CI failed on production>*\n"
                    "me/shop@main `0123456` fix: a",
        })
        self.send("cancelled")
        self.assertEqual(self.slack.got[1]["attachments"][0]["fallback"], "CI cancelled")

    def test_hostile_commit_message(self):
        self.send(message='"; touch pwned; $(touch pwned) `touch pwned` <!channel> \\ " é')
        self.assertEqual(list(self.cwd.iterdir()), [])
        text = self.slack.got[0]["attachments"][0]["text"]
        self.assertIn('"; touch pwned; $(touch pwned) `touch pwned` &lt;!channel&gt; \\ " é', text)

    def test_no_commit_message(self):
        self.send(message="")  # for example a scheduled run
        self.assertTrue(self.slack.got[0]["attachments"][0]["text"].endswith("`0123456` "))

    def test_slack_that_refuses_does_not_break_the_build(self):
        self.slack.status = 404
        self.assertIn("::warning::", self.send().log)

    def test_slack_that_cannot_be_reached(self):
        self.slack.server_close()
        self.assertIn("::warning::Slack did not take the message:  000", self.send().log)


if __name__ == "__main__":
    unittest.main()
