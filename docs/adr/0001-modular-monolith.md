# 0001 Modular monolith

**Status:** accepted (roadmap section 4)

**Decision:** one deployable backend, split into modules with clear boundaries.

**Why:** one team, unproven load, and business workflows that share transactions
(subscription, invoice, payment).

**Consequences:** boundaries are kept by convention and review. Revisit when scale, team
ownership or deployment needs justify separate services.
