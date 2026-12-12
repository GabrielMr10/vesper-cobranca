# Vesper Cobrança: payment reminders for Asaas charges

> **Status: paused.** This project is paused and has never run in production. Every message it
> sends is simulated: WhatsApp and e-mail go through fake senders that record what would have
> been sent, and nothing leaves the machine.

Portuguese documentation, with every operational detail: [README.md](README.md). The code,
tests, ADRs and commit history are in Portuguese.

## The problem

Vesper, my own automation business, bills its customers through
[Asaas](https://www.asaas.com/), a Brazilian payment platform. Asaas can notify customers about
their charges, and each notification has a price. Its
[collection rules page](https://asaas.com/regua-de-cobranca), checked on 2026-12-12, lists these
standard (list) prices, which may differ by contract:

- R$ 0.55 per WhatsApp notification sent;
- R$ 0.99 per e-mail/SMS notification package, used on each charge;
- custom e-mail and SMS content requires the Advanced plan, at R$ 99.90 a month, for business
  accounts only.

Vesper Cobrança was built to replace these notifications with Vesper's own reminders, sent by
WhatsApp and e-mail.

There are three reminders: 3 days before the due date, on the due date and 3 days after it. The
system must never remind someone who has already paid. That is the worst error it can make,
because it annoys the customer and discredits the business.

## What it does

`vesper-cobranca` is a command-line program with these commands:

- **`planejar` (plan)** reads customers and charges from the Asaas API. Each day it decides which
  charge gets which reminder. A reminder whose day has passed is never planned late. This
  command sends nothing.
- **`enviar` (send)** sends today's planned reminders, by WhatsApp first and then by e-mail,
  both through fake senders. It runs only between 08:00 and 20:00, São Paulo time. Each reminder
  must pass a chain of gates before it goes out:
  - the customer consented to that exact number or address, and has not opted out;
  - the phone number or e-mail address is valid;
  - the charge is queried again on Asaas right before sending, so a charge that is paid,
    cancelled or rescheduled gets no reminder;
  - the invoice link is `https` on an Asaas invoice domain;
  - every message parameter passes a strict character check;
  - the reminder is reserved in the database, so it is sent at most once.
- **`autorizar-whatsapp` / `autorizar-email`** record a customer's consent, bound to the exact
  number or address that consented. The operator types it without echo, it must match what
  Asaas has, and it never appears in the output or the logs. **`revogar-*`** removes consent.
- **`agendar` (schedule)** runs `planejar` once a day at 08:05, São Paulo time. "Once" is
  guaranteed by a unique row in the database, not by memory, so a restart never runs the day
  twice.
- **`migrar`** applies the migrations and the per-role database permissions.
  **`segredos-do-banco`** generates the three production database passwords, 256 bits each.

In production mode, `enviar` refuses with exit code 2: real sending was never built. The exit
codes are 0 for success, 1 for a failure and 2 for wrong usage or configuration.

## Architecture

- **Stack:** Python 3.13, PostgreSQL 17, SQLAlchemy 2 with psycopg 3, Alembic migrations, and uv
  for dependencies.
- **Pure core, tested shell.** The reminder rules, the send gates, the validators and the text
  sanitizer are pure functions, with no database and no network. They are unit-tested and
  mutation-tested. The commands, the Asaas sync and the database layer around them are tested
  against a real PostgreSQL.
- **Idempotent and fail-closed.** Unique constraints in the database make planning and sending
  safe to repeat, and any doubt means "do not send". There is no Asaas webhook: the charge is
  queried again before every send. Five ADRs in [docs/adr](docs/adr) record these decisions.
- **Explicit time and money.** The clock is injected, every date is computed in São Paulo time,
  and money is held as integer cents parsed from `Decimal`, never as `float`.
- **Production, part 1.** A Docker image that runs as a non-root user, a Compose file with a
  pinned PostgreSQL, and a [runbook](docs/producao/runbook.md) with a check for every step. It
  was never deployed.

## Engineering practices

Every number below was measured in this repository, and each one names the commit it came from.
`c6ffde7` is the head of `main`.

| Practice | Measured result | Source |
|---|---|---|
| Test suite | 3185 passed, 1 deselected (the Asaas sandbox test, which needs a real sandbox key) | CI run on `c6ffde7` |
| Mutation proof (P1) | 154 of 154 hand-written mutants: red with the mutant, green without it | `provas/saidas/resumo.txt`, `481e332` |
| mutmut | 1657 mutants over 22 pure modules: 1636 killed and 21 survived, all 21 justified as equivalent | `provas/saidas/mutmut.txt`, `0bf8a08` |
| Secret scan | gitleaks over the whole history, 193 commits: no findings; the Asaas key rule caught 6 of 6 fake keys | CI run on `c6ffde7` |
| Dependency audit | pip-audit over the whole `uv.lock`, 55 packages, 0 accepted exceptions | CI run on `c6ffde7` |

**Tests.** The integration tests use a real PostgreSQL, pinned by digest. Asaas and the senders
are replaced by fakes. The unit tests and the repository guards (1718 tests) need no database.

**Mutation proof (P1).** Each mutant is a patch in `provas/mutantes` that brings back one specific
bug, for example:

- planning dates in UTC instead of São Paulo time;
- sending without consent;
- dropping a unique constraint;
- printing external text without sanitizing it;
- pinning a CI action by tag.

The runner applies each patch and checks two things: the tests named for that bug fail by
assertion, not by crash, and they pass again once the patch is reverted. **mutmut** adds a
generic mutation pass over the pure modules, and every survivor is explained in
`provas/saidas/mutmut-justificativas.md`.

**CI pinned by content.**

- Every GitHub Action is pinned by full commit SHA: 8 of 8 `uses:` lines.
- The PostgreSQL service and the Docker base images are pinned by digest.
- The uv and gitleaks binaries are pinned by SHA-256.
- The CI token is read-only, no `run:` step interpolates `${{ }}`, and no job or step has an
  `if:` or `continue-on-error`.
- A guard test fails if any of these locks is loosened.
- A supply-chain check confirms each pin against its official source.

**Dependency audit.** pip-audit covers every dependency group and every platform, and any known
vulnerability fails the build. An accepted risk needs an id, a justification and an expiry date
at most 90 days away. The audit runs on every push and on a weekly schedule.

**Secret scanning.** gitleaks scans the entire history, merge commits included, and its output is
redacted. A custom rule covers Asaas API keys. CI proves the rule with fake keys that are
assembled at run time, so not even a fake key is ever committed.

**Sanitized external text.** Text that comes from Asaas or from the database never reaches the
terminal, the log or a message raw. The Unicode categories Cc, Cf, Cs, Co, Cn, Zl and Zp (control
characters, bidirectional overrides, zero-width characters, line separators and others) are
handled in three ways:

- in the terminal, they are shown as `?`;
- in the log, they are written as escapes;
- in WhatsApp, a parameter that contains one is not sent.

Phone numbers and e-mail addresses never appear in output or logs. A repository guard fails if
any versioned file contains one of those characters literally.

**Least-privilege database roles.** Production uses two roles:

- **the owner** runs the migrations;
- **the system role** can only `SELECT`, `INSERT` and `UPDATE` the tables it needs, has read-only
  access to `empresas`, and can never `DELETE`, `TRUNCATE` or change the schema.

Neither role is a superuser or can create databases or roles, and `PUBLIC` loses `CONNECT` on
the maintenance databases. The command-line integration tests run as a test role with exactly
the production grants, so code that needs more permission fails in the suite.

## Running the tests

You need [uv](https://docs.astral.sh/uv/) and, for the full suite, Docker.

```bash
uv sync --frozen

# Unit tests and repository guards: no database needed.
uv run --frozen pytest tests/unit tests/guarda

# Full suite: start the local PostgreSQL first. The empty env file keeps
# Compose from reading a local .env.
docker compose --env-file <empty file> up -d --wait postgres
uv run --frozen pytest
```

The integration tests connect to the local container by default. Set
`VESPER_TEST_DATABASE_URL` to use another database. The mutation proof runs with
`uv run --frozen python provas/rodar_provas.py`, which needs the database. mutmut runs in Docker
with `provas/mutmut/rodar.sh`.

## Status

- **Paused** in December 2026. The project never ran in production, no real reminder was ever
  sent, and no real Asaas key is in the repository.
- **Why it was paused:** at Vesper's size (a handful of customers), Asaas's built-in reminders
  cost a few reais a month, so running a separate system did not pay off.
- **Never built:** real sending through the WhatsApp Business API and through an e-mail
  provider.
- **Unfinished:** the second part of the production work (scheduler retries, database timeouts
  and Postgres hardening) is on the `feat/producao-parte-2a` branch. It is not merged, and the
  branch has a status note with what was tested and what is left.
