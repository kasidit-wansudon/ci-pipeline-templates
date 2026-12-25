"""Asks GitHub whether the pinned actions are what the comment says, whether
they know the inputs we give them, and whether there is a newer release.

    python tests/check_actions.py

Needs the network, so it is not part of the unit tests."""

import re
import subprocess
import sys
import urllib.request
from collections import defaultdict

import yaml

from runner import ROOT, load

PIN = re.compile(r"uses: ([\w.-]+/[\w.-]+)@([0-9a-f]{40}) # (\S+)")


def tags(repo):
    out = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/{repo}"],
                         check=True, capture_output=True, text=True).stdout
    found = {}
    for line in out.splitlines():
        sha, ref = line.split("\t")
        name = ref.removeprefix("refs/tags/")
        if name.endswith("^{}") or name not in found:  # an annotated tag points to its commit
            found[name.removesuffix("^{}")] = sha
    return found


def main():
    pins, given = set(), defaultdict(set)
    for path in sorted((ROOT / "templates").glob("*/*.yml")):
        pins.update(PIN.findall(path.read_text()))
        for job in load(path)["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    given[step["uses"]].update(step.get("with", {}))
    wrong = False
    for repo, sha, tag in sorted(pins):
        known = tags(repo)
        url = f"https://raw.githubusercontent.com/{repo}/{sha}/action.yml"
        with urllib.request.urlopen(url, timeout=20) as answer:
            inputs = {k.lower() for k in yaml.safe_load(answer.read())["inputs"]}
        problems = []
        if known.get(tag) != sha:
            problems.append(f"{tag} is {known.get(tag)}, not {sha}")
        if unknown := given[f"{repo}@{sha}"] - inputs:
            problems.append(f"unknown inputs: {', '.join(sorted(unknown))}")
        versions = [t for t in known if re.fullmatch(r"v?\d+\.\d+\.\d+", t)]
        newest = max(versions, key=lambda t: [int(n) for n in t.lstrip("v").split(".")])
        wrong |= bool(problems)
        print(f"{repo} {tag}:", "; ".join(problems) or "ok", "" if newest == tag else f"(newest: {newest})")
    return wrong


if __name__ == "__main__":
    sys.exit(main())
