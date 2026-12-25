"""Runs the shell steps of a workflow on this machine.

Not a copy of GitHub Actions: `uses:` steps, services and conditions are
skipped, and an expression has to be given a value by the test. What is tested
is the script that is in the YAML file, with the environment written there.
"""

import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")


def load(path):
    with open(path) as f:
        data = yaml.safe_load(f)
    if True in data:  # YAML 1.1 reads the key "on" as true
        data["on"] = data.pop(True)
    return data


def template(name):
    return load(ROOT / "templates" / name)


class Result:
    def __init__(self, process, outputs, summary, env, path):
        self.status = process.returncode
        self.log = process.stdout
        self.outputs, self.summary, self.env, self.path = outputs, summary, env, path


def run(workflow, cwd, values=None, env=None, only=None):
    """Run all shell steps of the only job, or the one called `only`.

    Stops at the first step that fails, like GitHub does."""
    (job,) = workflow["jobs"].values()
    values = values or {}

    def fill(text):
        def value(match):
            if match[1] not in values:
                raise KeyError(f"the test gives no value for {match[0]}")
            return str(values[match[1]])

        return EXPRESSION.sub(value, str(text))

    base = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "GIT_"))}
    base |= {"CI": "true", "GIT_CONFIG_GLOBAL": "/dev/null", **(env or {})}
    base |= {k: fill(v) for k, v in job.get("env", {}).items() if k not in (env or {})}
    files = {}
    for name in ("OUTPUT", "SUMMARY", "ENV", "PATH"):
        files[name] = Path(cwd).parent / f"github_{name.lower()}"
        files[name].write_text("")
        base["GITHUB_STEP_SUMMARY" if name == "SUMMARY" else f"GITHUB_{name}"] = str(files[name])

    log, status, found = "", 0, False
    for step in job["steps"]:
        if "run" not in step or (only and step.get("name") != only):
            continue
        found = True
        # The commands GitHub documents for no shell and for "shell: bash".
        shell = ["bash", "--noprofile", "--norc", "-eo", "pipefail"] if step.get("shell") == "bash" else ["bash", "-e"]
        script = Path(cwd).parent / "step.sh"
        script.write_text(fill(step["run"]))
        process = subprocess.run(
            [*shell, script], cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=base | {k: fill(v) for k, v in step.get("env", {}).items()},
        )
        log += process.stdout
        status = process.returncode
        if status:
            break
    assert found, f"no step {only!r}"
    process.stdout = log
    outputs = dict(line.split("=", 1) for line in files["OUTPUT"].read_text().splitlines())
    return Result(process, outputs, *(files[n].read_text() for n in ("SUMMARY", "ENV", "PATH")))
