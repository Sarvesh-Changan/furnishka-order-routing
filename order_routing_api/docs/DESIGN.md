# Assumptions

| ID | Decision |
| --- | --- |
| U1 | Drivers and trucks are treated as returned to their home depot after delivery; relocation is not modeled. The trip estimate excludes a return leg. |
| U2 | A delivery's depot must be within 100 km of pickup. |
| U3 | Exactly 9.0 estimated hours is allowed; HMV is required only above 7,500 kg GVW. |
| U4 | Trip hours are `(depot-to-pickup + pickup-to-drop) / 40 + 0.5`; haversine uses a 6,371 km Earth radius. |
| U5 | Driver hours never reset automatically; a completed assignment adds its estimate once. |
| U6 | Cancellation frees the driver and truck without adding hours. |
| U7 | `orders.csv` is for audit and sample requests; runtime seeding loads drivers and trucks only. |
| U8 | Each fleet table is seeded only when that table is empty. |
| U9 | Invalid CSV rows are quarantined; identical duplicate IDs keep the first row and conflicting groups are quarantined. |
| U10 | API order JSON fields mirror the `orders.csv` names, including pickup/drop coordinates. |
| U11 | Cancellation and completion run as serialized SQLite transactions. |
| U12 | Completion adds estimated hours to the driver's accumulated hours exactly once. |
| U13 | Unroutable attempts are not stored, so the same ID may be retried later. |
| U14 | Assignment history remains queryable after cancellation or completion. |

The return-to-depot assumption affects the next dispatch location only. The specified trip-hours
formula remains depot-to-pickup plus pickup-to-drop and does not include return distance.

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
examples and test payloads only; runtime seeding uses drivers and trucks. The verified sample
contains 30 drivers (30 loaded), 32 trucks (32 loaded), and 30 orders (27 loaded, 3 quarantined).
The two O0001 rows on physical lines 2 and 31 conflict and are both quarantined. O0028 on line 29
has zero weight and volume, so it is quarantined for both OUT_OF_RANGE issues. All supplied driver
and truck rows pass. No other data-quality trap was found by the audit.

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
