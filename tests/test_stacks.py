"""The build and deploy templates, run against small projects."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from runner import ROOT, run, template

FIXTURES = ROOT / "tests" / "fixtures"


class Stack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cwd = self.tmp / "work"

    def fixture(self, name):
        shutil.copytree(FIXTURES / name, self.cwd)

    def command(self, name, script):
        """Put a stand-in in front of the real program."""
        path = self.tmp / "bin" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"#!/bin/sh\n{script}\n")
        path.chmod(0o755)


@unittest.skipUnless(shutil.which("go"), "needs go")
class Go(Stack):
    def test_coverage_is_a_limit(self):
        self.fixture("go")  # one of two functions is tested
        for minimum, status in [("0", 0), ("50", 0), ("50.5", 1), ("9", 0), ("100", 1)]:
            with self.subTest(minimum):
                result = run(template("go/test.yml"), self.cwd, {"inputs.min-coverage": minimum})
                self.assertEqual(result.status, status, result.log)
                self.assertIn("Coverage: 50%", result.summary)

    def test_forgotten_go_mod_tidy(self):
        self.fixture("go")
        with open(self.cwd / "go.mod", "a") as f:
            f.write("\nrequire golang.org/x/text v0.3.0\n")
        result = run(template("go/test.yml"), self.cwd, only="go.mod is tidy")
        self.assertNotEqual(result.status, 0)


@unittest.skipUnless(shutil.which("npm"), "needs npm")
class Node(Stack):
    def test_scripts_that_are_missing(self):
        self.fixture("node")  # has build and test, but no lint and no typecheck
        result = run(template("nodejs/test.yml"), self.cwd)
        self.assertEqual(result.status, 0, result.log)

    def test_no_test_script_is_an_error(self):
        self.fixture("node")
        package = self.cwd / "package.json"
        package.write_text(package.read_text().replace('"test":', '"tset":'))
        result = run(template("nodejs/test.yml"), self.cwd)
        self.assertNotEqual(result.status, 0)
        self.assertIn('Missing script: "test"', result.log)


class DockerLogin(Stack):
    def test_other_registry_needs_its_own_login(self):
        self.cwd.mkdir()
        for registry, user, password, status in [
            ("ghcr.io", "", "", 0),
            ("registry.example.com", "me", "pw", 0),
            ("registry.example.com", "", "", 1),
            ("registry.example.com", "me", "", 1),
        ]:
            with self.subTest(registry=registry, user=user):
                result = run(template("go/docker.yml"), self.cwd, {
                    "inputs.registry": registry, "secrets.REGISTRY_USER": user, "secrets.REGISTRY_PASSWORD": password,
                })
                self.assertEqual(result.status, status, result.log)


@unittest.skipUnless(shutil.which("ssh-keygen"), "needs ssh-keygen")
class Deploy(Stack):
    def deploy(self, key, workflow=None):
        self.cwd.mkdir(exist_ok=True)
        self.command("go", 'echo "$GOBIN $*" > "$RUNNER_TEMP/go.log"')
        self.command("deploy", 'echo "$*" > "$RUNNER_TEMP/deploy.log"')
        return run(
            workflow or template("laravel/deploy.yml"), self.cwd,
            {"inputs.environment": "staging; touch pwned", "inputs.deploy-kit-version": "abc123",
             "secrets.SSH_PRIVATE_KEY": key, "secrets.SSH_KNOWN_HOSTS": "web1 ssh-ed25519 AAAA",
             "secrets.SLACK_WEBHOOK": ""},
            {"RUNNER_TEMP": str(self.tmp), "GITHUB_SHA": "0123abc", "PATH": f"{self.tmp}/bin:{os.environ['PATH']}"},
        )

    def key(self, passphrase=""):
        path = self.tmp / "generated"
        path.unlink(missing_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", passphrase, "-f", path], check=True)
        return path.read_text()

    def test_deploys_the_tested_commit(self):
        result = self.deploy(self.key().replace("\n", "\r\n"))  # pasted on Windows
        self.assertEqual(result.status, 0, result.log)
        self.assertEqual((self.tmp / "deploy.log").read_text(), "run --env staging; touch pwned --commit 0123abc\n")
        self.assertEqual(list(self.cwd.iterdir()), [])
        self.assertIn("/cmd/deploy@abc123", (self.tmp / "go.log").read_text())
        self.assertIn(f"DEPLOY_SSH_COMMAND=ssh -F {self.tmp}/ssh/config", result.env.replace("/private", ""))
        self.assertFalse((self.tmp / "ssh").exists(), "the key is still there")

    def test_ssh_understands_the_files(self):
        workflow = template("laravel/deploy.yml")
        workflow["jobs"]["deploy"]["steps"].pop()  # the one that removes them
        self.assertEqual(self.deploy(self.key(), workflow).status, 0)
        shown = subprocess.run(
            ["ssh", "-G", "-F", self.tmp / "ssh" / "config", "web1"], check=True, capture_output=True, text=True
        ).stdout
        self.assertIn("stricthostkeychecking true", shown)
        self.assertRegex(shown, r"identityfile \S+/ssh/key\n")
        self.assertRegex(shown, r"userknownhostsfile \S+/ssh/known_hosts\n")
        self.assertEqual((self.tmp / "ssh" / "key").stat().st_mode & 0o777, 0o600)

    def test_unusable_key_is_said_early(self):
        for key in ["", "nonsense", self.key("passphrase")]:
            result = self.deploy(key)
            self.assertNotEqual(result.status, 0)
            self.assertIn("::error::SSH_PRIVATE_KEY", result.log)
            self.assertFalse((self.tmp / "deploy.log").exists())


@unittest.skipUnless(os.environ.get("LARAVEL_APP"), "needs LARAVEL_APP=/path/to/project and a MySQL in DB_*")
class Laravel(Stack):
    def test_steps(self):
        shutil.copytree(os.environ["LARAVEL_APP"], self.cwd, symlinks=True)
        given = {k: v for k, v in os.environ.items() if k.startswith("DB_")}
        result = run(template("laravel/test.yml"), self.cwd, {"inputs.min-coverage": "0"}, given)
        self.assertEqual(result.status, 0, result.log)
        self.assertRegex(result.log, r"Total: +\d+")


if __name__ == "__main__":
    unittest.main()
