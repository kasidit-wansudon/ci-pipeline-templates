# ci-pipeline-templates

Reusable GitHub Actions workflows for Laravel, Go, Node.js and Docker images. They are files to copy into your project: read them, change them, they are yours.

## Start

GitHub runs workflows only from `.github/workflows`, without subdirectories. So copy the ones you need under the name in their first line, and the example that calls them as `ci.yml`. For a Go service:

```bash
git clone https://github.com/kasidit-wansudon/ci-pipeline-templates /tmp/ci
mkdir -p .github/workflows
cp /tmp/ci/templates/go/test.yml          .github/workflows/go-test.yml
cp /tmp/ci/templates/go/docker.yml        .github/workflows/go-docker.yml
cp /tmp/ci/templates/shared/semver-tag.yml .github/workflows/semver-tag.yml
cp /tmp/ci/examples/go.yml                .github/workflows/ci.yml
```

Your `ci.yml` then says what happens when:

```yaml
on:
  push: { branches: [main] }
  pull_request:

jobs:
  test:
    uses: ./.github/workflows/go-test.yml
    with:
      min-coverage: 70
```

A template cannot have more rights than its caller. `semver-tag.yml` needs `contents: write` and `go-docker.yml` needs `packages: write`; the examples show where to put that.

To share them between projects, commit the copies to one repository of yours and call `uses: you/ci/.github/workflows/go-test.yml@<commit>`. That does not work with this repository, because the files are not in the directory that GitHub wants.

## Templates

| Template | What it does | Inputs, secrets, outputs |
|---|---|---|
| [`laravel/test.yml`](templates/laravel/test.yml) | Composer, migrations up, down and up again on a real MySQL, Pint, `artisan test` | `php-version`, `mysql-version`, `extensions`, `min-coverage` |
| [`laravel/deploy.yml`](templates/laravel/deploy.yml) | [deploy-kit](https://github.com/kasidit-wansudon/deploy-kit) over ssh, with exactly the commit that was tested | `environment`, `deploy-kit-version`; `SSH_PRIVATE_KEY`, `SSH_KNOWN_HOSTS`, `SLACK_WEBHOOK` |
| [`go/test.yml`](templates/go/test.yml) | Tidy `go.mod`, build, golangci-lint, tests with race detector and coverage limit | `min-coverage`, `golangci-lint-version` |
| [`go/docker.yml`](templates/go/docker.yml) | Build an image; publish it unless it is a pull request | `registry`, `image`, `version`, `platforms`; `REGISTRY_USER`, `REGISTRY_PASSWORD`; `digest` |
| [`nodejs/test.yml`](templates/nodejs/test.yml) | `npm ci`, then `lint`, `typecheck`, `build` if they exist, and `test` | `node-versions` |
| [`shared/semver-tag.yml`](templates/shared/semver-tag.yml) | Next version from conventional commits | `tag` |
| [`shared/notify-slack.yml`](templates/shared/notify-slack.yml) | Result of a job to a Slack webhook | `status`, `environment`; `SLACK_WEBHOOK` |

Complete callers: [laravel](examples/laravel.yml) (test, deploy), [go](examples/go.yml) (test, tag, image), [nodejs](examples/nodejs.yml) (test on three versions, notify).

### How a version is chosen

`semver-tag` looks at the commits since the last `vX.Y.Z` tag that is part of the branch.

| Commit | 1.2.3 becomes | 0.4.1 becomes |
|---|---|---|
| `feat!: …`, or `BREAKING CHANGE: …` in the text | 2.0.0 | 0.5.0 |
| `feat: …` | 1.3.0 | 0.5.0 |
| `fix: …`, `perf: …`, `revert: …` | 1.2.4 | 0.4.2 |
| anything else | no tag | no tag |

The first tag is `v0.1.0`. Go from 0.x to `v1.0.0` by tagging it yourself. A tag that a workflow pushes does not start other workflows, so use the output `tag` in the same run, as the Go example does.

## Decisions

- Actions are pinned to a commit, with the version as a comment. A tag can be moved to other code, a commit cannot. Dependabot updates both.
- No `${{ }}` inside a script. A commit message is text from strangers and reaches the shell only as a variable.
- Every workflow asks for the smallest permissions that work, and has a time limit.
- A deploy is never cancelled by a newer one, it waits. If a third push arrives, GitHub drops the one that was waiting. The Laravel example treats whole runs like this, so that a slow test cannot put an older commit live after a newer one.
- Slack being down gives a warning, not a red build.

## Tests

```bash
python3 -m venv .venv && .venv/bin/pip install pyyaml
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tests/check_actions.py   # needs the network
```

The unit tests take the shell steps out of the YAML files and run them: versions are counted in real git repositories, a local server plays Slack, the Go and Node.js steps run in small projects, and the ssh files of the deploy are read back by `ssh`. Others check the rules above. With [actionlint](https://github.com/rhysd/actionlint) in the `PATH` the examples are checked together with the templates they call. `check_actions.py` compares every pin with its tag on GitHub.

The Laravel steps need a project, a MySQL with an empty database and the pcov extension. They were last run with a new Laravel 13 project, PHP 8.5 and MySQL 9.6:

```bash
LARAVEL_APP=~/my-app DB_HOST=127.0.0.1 DB_PORT=3306 DB_DATABASE=testing DB_USERNAME=root DB_PASSWORD=... \
  .venv/bin/python tests/test_stacks.py Laravel
```

**Not tested:** the workflows as a whole on GitHub. The third-party actions, the MySQL service, and pushing an image have only been checked by reading and linting, not by running. The deploy was run once with deploy-kit against an ssh server on the same machine.

## License

MIT
