# Assumptions

# Scoring rule

# Idempotency

# Concurrency

# Data quality

The CSV loader checks file structure, cell formats, required values, ranges, and duplicate IDs.
Rows with any error are quarantined; valid rows remain available, and each issue includes the
physical source line. Identical duplicate IDs keep the first copy and warn on later copies.
Conflicting or otherwise invalid duplicates quarantine every row in that ID group because
choosing one would silently discard data. The loader does not decide whether an order is
routable; the routing engine applies fleet and distance rules later. `orders.csv` supplies audit
examples and test payloads only; runtime seeding uses drivers and trucks. The supplied data audit
will record the exact bad rows and fleet counts after verification.

# Restart behaviour
