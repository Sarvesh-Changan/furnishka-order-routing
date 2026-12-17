# Assumptions

- U2: A delivery uses a depot only when the pickup is within 100 km of it.
- U3: A driver may reach exactly 9.0 estimated driving hours; GVW 7500 kg does not require HMV.
- Trip hours = (depot-to-pickup km + pickup-to-drop km) / 40 km/h + 0.5 handling hours.
- Haversine distance uses a spherical Earth radius of exactly 6371.0 km.
- U10: API order JSON uses the same field names as `orders.csv`, including pickup/drop coordinates.

HTTP errors use `{ "error": { "code", "message", "details" } }`. Request validation is 422,
unroutable and order-ID conflicts are 409, missing resources are 404, SQLite lock timeouts are
503 with `Retry-After: 1`, and unexpected server errors are a generic 500 without traceback text.
Successful route creation returns 201; an idempotent replay returns 200.

| Assignment state | Allowed transition | Effect |
| --- | --- | --- |
| active | cancelled | Release driver and truck; keep history |
| active | completed | Add estimated hours once; release driver and truck |
| cancelled | cancelled | Idempotent no-op |
| completed | completed | Idempotent no-op |
| completed | cancelled | Rejected with 409 |
| cancelled | completed | Rejected with 409 |

U11: cancellation and completion are serialized transactions; U12: completed work increments the
driver's daily hours exactly once; U14: assignment history remains queryable after cancellation.

Batch routing orders valid first occurrences by express priority, then hazmat/temperature flags,
then descending weight, then input position. Scarce certified drivers and specialist trucks get
first choice, while express requests get priority. The response stays in input order. All valid
first occurrences share one `BEGIN IMMEDIATE` transaction, and each outcome is independent, so an
unroutable order does not undo successful siblings. A database failure still rolls back the batch.

| Status | Meaning |
| --- | --- |
| 200 | Replay or successful read |
| 201 | New active assignment |
| 404 | Unknown route or assignment |
| 405 | Unsupported HTTP method |
| 409 | Unroutable request, ID conflict, or invalid lifecycle transition |
| 422 | Invalid request values |
| 500 | Unexpected internal failure |
| 503 | SQLite writer lock timeout |

# Scoring rule

Valid pairs use a lower-is-better lexicographic score. First, minimize unused scarce
capabilities (refrigeration, hazmat approval/certification, and HMV licence on a light truck).
This can trade a better driver rating for preserving specialist equipment. Second, choose the
tighter capacity fit using one minus the larger weight/volume utilization ratio. Third, express
orders prefer higher rating then less remaining headroom; standard orders prefer less headroom.
Finally, truck ID and driver ID provide a stable tie-break. Float components are rounded to six
decimals before comparison. Explanations include all score tiers and fit ratios.

# Idempotency

The canonical JSON payload hash includes every order field, sorts keys, and converts numeric
values to floats before SHA-256 hashing. A matching active or completed order ID replays its
stored assignment; a changed payload conflicts. An unroutable request creates no history row,
so the same ID can be evaluated again later. A cancelled assignment stops blocking that ID.

# Concurrency

Each route operation takes a SQLite `BEGIN IMMEDIATE` write lock before reading fleet state.
SQLite serializes writers, so a later request sees reservations created by the earlier one.
Partial unique indexes on active driver/truck use and active/completed order IDs provide a second
integrity barrier. The configured busy timeout controls lock waiting; exhausted waits become a
database-busy domain error for the API to report as 503.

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

Assignments and driver hours live in SQLite and survive application restarts. Startup seeds
drivers and trucks only when their respective table is empty, so changed state is not overwritten.
To reset the sample fleet, stop the app and delete the configured database file (and SQLite
sidecar files if present).

Concurrency tests line up service and HTTP calls with barriers. They verify that three scarce
pairs produce only three active reservations, same-ID retries return one assignment, and mixed
route/cancel/complete activity preserves active-resource uniqueness and exact completed-hour
totals. Restart tests use the same database file and confirm assignments, driver hours, and manual
fleet edits survive startup seeding. These tests establish single-process SQLite behavior; they do
not claim multi-process throughput.
