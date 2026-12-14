# ADR 0010: reminders, with n8n as the scheduler

Status: accepted (Sprint 13)

## Context

Members should be reminded about expiry, dues and classes. Reminders must not cross gyms, repeat
without limit or make the business depend on the automation platform.

## Decision

* GymFlow selects recipients, writes the messages, records them in its own table and sends them
  over SMTP.
* n8n only triggers runs, with a shared secret, and reports failed runs.
* A unique key per occasion prevents duplicates; a message is claimed and committed before it is
  sent.

## Consequences

* The rules are tested code, and member data stays in GymFlow and its mail provider.
* n8n workflows stay trivial; replacing n8n with cron would be easy.
* Changing message wording needs a code change. Per-gym templates can come later.
* Delivery is at most once around crashes: a person decides whether to resend.
