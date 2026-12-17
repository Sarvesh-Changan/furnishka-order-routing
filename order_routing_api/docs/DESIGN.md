# Assumptions

- U2: A delivery uses a depot only when the pickup is within 100 km of it.
- U3: A driver may reach exactly 9.0 estimated driving hours; GVW 7500 kg does not require HMV.
- Trip hours = (depot-to-pickup km + pickup-to-drop km) / 40 km/h + 0.5 handling hours.
- Haversine distance uses a spherical Earth radius of exactly 6371.0 km.

# Scoring rule

Valid pairs use a lower-is-better lexicographic score. First, minimize unused scarce
capabilities (refrigeration, hazmat approval/certification, and HMV licence on a light truck).
This can trade a better driver rating for preserving specialist equipment. Second, choose the
tighter capacity fit using one minus the larger weight/volume utilization ratio. Third, express
orders prefer higher rating then less remaining headroom; standard orders prefer less headroom.
Finally, truck ID and driver ID provide a stable tie-break. Float components are rounded to six
decimals before comparison. Explanations include all score tiers and fit ratios.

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
