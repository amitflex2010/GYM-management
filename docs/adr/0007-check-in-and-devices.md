# 7. One check-in rule; devices are adapters around it

## Status

Accepted (Sprint 7).

## Context

Staff check members in today. QR, RFID and turnstiles are expected later and must not grow their
own eligibility rules.

## Decision

* `attendance.service.check_in` is the only way a visit is created. It takes a gym, branch and
  member, applies the repeat window and eligibility, and records the `source`.
* Eligibility lives in `attendance.service.eligibility`, which builds on
  `memberships.rules.entitlement` and `configuration.service.hours_on`.
* A device integration is an adapter that authenticates the device, turns what it read into a
  member id, calls `check_in` with `source` set to `qr`, `rfid` or `turnstile` and no user, and
  never passes an override. It opens the gate only when `check_in` returns a visit; a repeat
  within the window returns the existing visit.
* A member's own phone is one such adapter (`docs/mobile-app.md`): the signed-in member
  taps a gate tag, the tag names the branch, and `check_in` is called with source `nfc` and the
  member as the actor. A refusal is shown to the member and is never overridden.
* Check-out is optional. A missing check-out is left empty; no time is invented.
* Visits are never deleted. A mistake is cancelled with a reason and leaves the counts.

## Consequences

* Still to design with the first device: device accounts and their branch, the mapping from card
  or code to member, offline behaviour, and whether refused attempts are logged.
* A gate at the exit would call check-out; anti-passback is not covered.
