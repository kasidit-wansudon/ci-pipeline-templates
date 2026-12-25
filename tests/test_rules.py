"""Rules that every template has to follow."""

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from runner import ROOT, load

TEMPLATES = sorted((ROOT / "templates").glob("*/*.yml"))
EXAMPLES = sorted((ROOT / "examples").glob("*.yml"))


def installed_name(path):
    """templates/go/test.yml -> go-test.yml: GitHub reads no subdirectories."""
    group = path.parent.name
    return path.name if group == "shared" else f"{group}-{path.name}"


def for_every_template(check):
    def test(self):
        self.assertEqual(len(TEMPLATES), 7)
        for path in TEMPLATES:
            with self.subTest(str(path.relative_to(ROOT))):
                workflow = load(path)
                check(self, path, workflow, [s for j in workflow["jobs"].values() for s in j["steps"]])

    return test


class Rules(unittest.TestCase):
    @for_every_template
    def test_says_where_to_copy_it(self, path, workflow, steps):
        first = path.read_text().splitlines()[0]
        self.assertEqual(first, f"# Copy to .github/workflows/{installed_name(path)}")

    @for_every_template
    def test_is_only_reusable(self, path, workflow, steps):
        # With "push" next to "workflow_call" all inputs would be empty on a
        # push, defaults included.
        self.assertEqual(list(workflow["on"]), ["workflow_call"])

    @for_every_template
    def test_permissions_are_the_least(self, path, workflow, steps):
        more = {
            "semver-tag.yml": {"contents": "write"},
            "go-docker.yml": {"contents": "read", "packages": "write"},
            "notify-slack.yml": {},
        }
        self.assertEqual(workflow["permissions"], more.get(installed_name(path), {"contents": "read"}))

    @for_every_template
    def test_jobs_have_a_time_limit(self, path, workflow, steps):
        for job in workflow["jobs"].values():
            self.assertLessEqual(job["timeout-minutes"], 60)

    @for_every_template
    def test_no_expression_inside_a_script(self, path, workflow, steps):
        # ${{ }} in "run" is pasted before the shell sees it: a commit message
        # could then be a command.
        for step in steps:
            self.assertNotIn("${{", step.get("run", ""))

    @for_every_template
    def test_actions_are_pinned_to_a_commit(self, path, workflow, steps):
        for line in path.read_text().splitlines():
            if re.match(r"\s*(- )?uses:", line):
                self.assertRegex(line, r"uses: [\w./-]+@[0-9a-f]{40} # v?\d+\.\d+\.\d+$")

    @for_every_template
    def test_token_stays_only_where_it_is_needed(self, path, workflow, steps):
        for step in steps:
            if step.get("uses", "").startswith("actions/checkout@") and path.stem != "semver-tag":
                self.assertIs(step["with"]["persist-credentials"], False)

    @for_every_template
    def test_readme_lists_the_interface(self, path, workflow, steps):
        readme = (ROOT / "README.md").read_text()
        row = next((l for l in readme.splitlines() if f"]({path.relative_to(ROOT)})" in l), "")
        call = workflow["on"]["workflow_call"] or {}
        for name in [*call.get("inputs", {}), *call.get("secrets", {}), *call.get("outputs", {})]:
            self.assertIn(f"`{name}`", row)


class Examples(unittest.TestCase):
    def test_callers_grant_what_the_templates_need(self):
        # GitHub refuses the whole run otherwise, and actionlint does not see it.
        templates = {installed_name(path): load(path) for path in TEMPLATES}
        level = {"none": 0, "read": 1, "write": 2}
        for example in EXAMPLES:
            workflow = load(example)
            for name, job in workflow["jobs"].items():
                granted = job.get("permissions", workflow["permissions"])
                for scope, needed in templates[Path(job["uses"]).name]["permissions"].items():
                    with self.subTest(example=example.name, job=name, scope=scope):
                        self.assertGreaterEqual(level[granted.get(scope, "none")], level[needed])


class Actionlint(unittest.TestCase):
    @unittest.skipUnless(shutil.which("actionlint"), "needs actionlint")
    def test_examples_with_their_templates(self):
        """Also checks that callers and templates agree on inputs and secrets."""
        for example in EXAMPLES:
            with self.subTest(example.name), tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp, ".github/workflows")
                target.mkdir(parents=True)
                Path(tmp, ".git").mkdir()
                for path in TEMPLATES:
                    shutil.copy(path, target / installed_name(path))
                shutil.copy(example, target / "ci.yml")
                lint = subprocess.run(["actionlint", "-no-color"], cwd=tmp, capture_output=True, text=True)
                self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)


if __name__ == "__main__":
    unittest.main()
