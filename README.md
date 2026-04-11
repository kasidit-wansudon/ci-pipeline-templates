# ci-pipeline-templates

Reusable GitHub Actions workflows for PHP/Laravel, Go, Node.js, and Docker deployments. Copy, reference, or call as reusable workflows.

[![GitHub Actions](https://img.shields.io/badge/GitHub-Actions-blue)](https://github.com/features/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Available Templates

| Template | File | Triggers |
|----------|------|---------|
| Laravel Test | `laravel/test.yml` | push, PR |
| Laravel Deploy | `laravel/deploy.yml` | push to main |
| Go Test & Build | `go/test.yml` | push, PR |
| Go Docker Push | `go/docker.yml` | push to main |
| Node.js Test | `nodejs/test.yml` | push, PR |
| Notify Slack | `shared/notify-slack.yml` | reusable |
| Semver Tag | `shared/semver-tag.yml` | push to main |

## Usage

```yaml
# In your project's .github/workflows/ci.yml
name: CI

on: [push, pull_request]

jobs:
  test:
    uses: kasidit-wansudon/ci-pipeline-templates/.github/workflows/laravel/test.yml@main
    with:
      php-version: "8.3"
      mysql-version: "8.0"
    secrets:
      DB_PASSWORD: ${{ secrets.DB_PASSWORD }}
```

## Laravel Test Workflow

```yaml
# templates/laravel/test.yml
name: Laravel Tests

on:
  workflow_call:
    inputs:
      php-version:
        type: string
        default: "8.3"

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      mysql:
        image: mysql:8.0
        env:
          MYSQL_ROOT_PASSWORD: root
          MYSQL_DATABASE: test_db
        options: --health-cmd="mysqladmin ping"
    steps:
      - uses: actions/checkout@v4

      - name: Setup PHP
        uses: shivammathur/setup-php@v2
        with:
          php-version: ${{ inputs.php-version }}
          extensions: mbstring, pdo_mysql, redis

      - name: Install dependencies
        run: composer install --no-progress --prefer-dist

      - name: Copy .env
        run: cp .env.example .env && php artisan key:generate

      - name: Run migrations
        run: php artisan migrate --env=testing

      - name: Run PHPUnit
        run: php artisan test --parallel --coverage-clover coverage.xml

      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: coverage.xml
```

## Go Test & Build Workflow

```yaml
# templates/go/test.yml
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-go@v5
        with:
          go-version: "1.21"

      - name: Lint
        uses: golangci/golangci-lint-action@v4

      - name: Test
        run: go test -race -coverprofile=coverage.out ./...

      - name: Build
        run: go build -v ./...
```

## Docker Build & Push Workflow

```yaml
# templates/go/docker.yml
jobs:
  docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/login-action@v3
        with:
          registry: ${{ inputs.registry }}
          username: ${{ secrets.REGISTRY_USER }}
          password: ${{ secrets.REGISTRY_PASSWORD }}
      - uses: docker/build-push-action@v5
        with:
          push: true
          tags: ${{ inputs.registry }}/${{ inputs.image }}:${{ github.sha }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
```

## Shared: Slack Notification

```yaml
# templates/shared/notify-slack.yml
on:
  workflow_call:
    inputs:
      status: { type: string, required: true }
      environment: { type: string }
    secrets:
      SLACK_WEBHOOK: { required: true }

jobs:
  notify:
    runs-on: ubuntu-latest
    steps:
      - name: Notify
        uses: 8398a7/action-slack@v3
        with:
          status: ${{ inputs.status }}
          webhook_url: ${{ secrets.SLACK_WEBHOOK }}
```

## Related Projects

- [deploy-kit](https://github.com/kasidit-wansudon/deploy-kit)
- [k8s-helm-charts](https://github.com/kasidit-wansudon/k8s-helm-charts)

## License

MIT
