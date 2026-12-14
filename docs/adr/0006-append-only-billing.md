# 6. Financial records are only added; balances are calculated

## Status

Accepted (Sprint 6).

## Context

Money records must be explainable months later, and a payment gateway will be added without
replacing manual payments.

## Decision

* Invoices, credit notes, payments and refunds are never edited or deleted. The only change to an
  invoice is marking it void, with a reason.
* `allocations` rows say which payment covers which invoice. Taking money back off an invoice is
  a negative row.
* Due amounts, statuses and member credit are calculated from those rows. No balance is stored.
* All money is `Decimal` with two places; halves round up; tax is calculated once per invoice.
* Every billing write holds the gym lock, which keeps numbering gap-free and balances consistent.
* **Gateway boundary:** `billing.service.record_payment` is the only way money enters. A gateway
  adapter verifies its own callback, then calls it with the provider's transaction id as
  `reference` and a stable `request_key`, so a repeated callback records once. Card data never
  reaches this application; the provider's hosted page or SDK collects it.

## Consequences

* History is complete, and corrections are visible instead of silent.
* Lists and reports calculate on read. If that becomes slow, add a cached balance that can be
  rebuilt from these rows.
* A gateway still needs its own work: pending and failed payment states, webhook signature
  checks, and provider refunds.
