import subprocess
import tempfile
import unittest
from pathlib import Path

from runner import run, template


class SemverTag(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.origin, self.repo = Path(tmp.name, "origin.git"), Path(tmp.name, "repo")
        subprocess.run(["git", "init", "-q", "--bare", self.origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        self.git("remote", "add", "origin", str(self.origin))

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        return subprocess.run(
            ["git", *identity, *args], cwd=self.repo, check=True, text=True, capture_output=True
        ).stdout.strip()

    def commit(self, *messages):
        for m in messages:
            self.git("commit", "-q", "--allow-empty", "-m", m)

    def tag(self):
        """Run the step and return the new tag, which must be on origin too."""
        result = run(template("shared/semver-tag.yml"), self.repo)
        self.assertEqual(result.status, 0, result.log)
        new = result.outputs.get("tag")
        if new:
            there = subprocess.run(["git", "rev-parse", new], cwd=self.origin, text=True, capture_output=True)
            self.assertEqual(there.stdout.strip(), self.git("rev-parse", "HEAD"))
        return new

    def test_bumps(self):
        for previous, messages, want in [
            (None, ["feat: first"], "v0.1.0"),
            (None, ["docs: readme"], None),
            ("v1.2.3", ["fix: a", "docs: b"], "v1.2.4"),
            ("v1.2.3", ["fix: a", "feat(api): b", "fix: c"], "v1.3.0"),
            ("v1.2.3", ["feat: a", "refactor(db)!: b"], "v2.0.0"),
            ("v1.2.3", ["fix: a\n\nlong text\n\nBREAKING CHANGE: b"], "v2.0.0"),
            ("v0.4.1", ["feat!: a"], "v0.5.0"),
            ("v1.2.3", ["chore: a", "Merge branch 'feat: x'", "feature: b", "fix it"], None),
            ("v1.9.9", ["fix: a"], "v1.9.10"),
        ]:
            with self.subTest(previous=previous, messages=messages):
                self.setUp()
                if previous:
                    self.commit("feat!: old")
                    self.git("tag", previous)
                self.commit(*messages)
                self.assertEqual(self.tag(), want)

    def test_order_of_versions_is_not_alphabetical(self):
        for v in ["v1.9.0", "v1.10.0", "v1.10.1-rc.1", "v2", "v1.11.08", "very-old"]:
            self.commit("chore: x")
            self.git("tag", v)
        self.commit("fix: x")
        self.assertEqual(self.tag(), "v1.10.1")

    def test_tag_of_another_branch_does_not_count(self):
        self.commit("feat: x")
        self.git("tag", "v1.0.0")
        self.git("checkout", "-q", "-b", "next")
        self.commit("feat!: y")
        self.git("tag", "v2.0.0")
        self.git("checkout", "-q", "main")
        self.commit("fix: z")
        self.assertEqual(self.tag(), "v1.0.1")

    def test_second_run_does_nothing(self):
        self.commit("feat: x")
        self.assertEqual(self.tag(), "v0.1.0")
        self.assertIsNone(self.tag())

    def test_older_commit_after_a_newer_one_was_released(self):
        self.commit("feat: x")
        self.assertEqual(self.tag(), "v0.1.0")
        self.commit("fix: y")
        older = self.git("rev-parse", "HEAD")
        self.commit("feat: z")
        self.assertEqual(self.tag(), "v0.2.0")
        self.git("checkout", "-q", older)
        self.assertIsNone(self.tag())

    def test_long_history(self):
        # "git log | grep -q" fails here: grep stops at the first hit and git
        # dies from the closed pipe.
        self.commit("feat: x")
        parent = self.git("rev-parse", "HEAD")
        stream = "".join(
            f"commit refs/heads/main\ncommitter t <t@example.com> {1700000000 + i} +0000\n"
            f"data 206\nfix: {i:0200d}\n" + (f"from {parent}\n" if i == 0 else "") + "\n"
            for i in range(3000)
        )
        subprocess.run(["git", "fast-import", "--quiet", "--force"], cwd=self.repo, input=stream, text=True, check=True)
        self.git("tag", "v1.0.0", parent)
        self.commit("feat: newest")
        self.assertEqual(self.tag(), "v1.1.0")


if __name__ == "__main__":
    unittest.main()
