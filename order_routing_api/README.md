# Order Routing API

A FastAPI service that assigns an available driver and truck to a delivery order. It validates
fleet, capacity, qualification, depot, distance, and driving-hour constraints; stores reservations
and assignment history in SQLite; and explains both choices and routing failures.

The sample CSVs are synthetic. The runtime loads drivers and trucks from `data/` when the
corresponding database tables are empty. `orders.csv` is used for data auditing and examples,
not to create reservations.

## Requirements and setup

Python 3.11 or newer is required. From the repository directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
.\.venv\Scripts\python.exe -m pytest
```

Calling the virtual environment's Python directly in PowerShell avoids script execution policy
issues with `Activate.ps1`. On macOS or Linux, use:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --reload
python -m pytest
```

Run the server command from the project directory and stop it with Ctrl+C.

The API listens at `http://127.0.0.1:8000`; interactive OpenAPI documentation is at
`http://127.0.0.1:8000/docs`. Stop the server with Ctrl+C. `DB_PATH`, `DATA_DIR`, `LOG_LEVEL`,
and `DB_BUSY_TIMEOUT_MS` configure the SQLite file, input directory, log level, and SQLite lock
wait (milliseconds). Relative paths resolve from this project directory. Defaults are
`var/routing.db`, `data`, `INFO`, and `5000`.

## Run tests and audits

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts/audit_data.py
.\.venv\Scripts\python.exe scripts/smoke_test.py
```

On macOS/Linux, run the same three commands with `python` after activating the environment.

The audit reports malformed or conflicting CSV rows and fleet counts. The smoke check expects a
running API and uses unique generated order IDs; it creates and then completes one assignment,
and creates and cancels another. Use a disposable database when running it.

## Routing rules

Every assigned pair must pass all eight rules. The rules are checked against current fleet state
inside the reservation transaction.

| Rule | Requirement |
| --- | --- |
| A1 | Truck is available; driver is on duty; neither has another active assignment. |
| A2 | Truck weight and volume capacities both meet or exceed the order. |
| A3 | Temperature-controlled orders use a refrigerated truck. |
| A4 | Hazmat orders require an approved truck and a certified driver. |
| A5 | A truck above 7,500 kg GVW requires an HMV driver. |
| A6 | Driver and truck belong to the same depot. |
| A7 | Estimated hours, including existing daily hours, do not exceed 9. |
| A8 | Pickup is within 100 km of the depot. |

Trip time is `(depot-to-pickup km + pickup-to-drop km) / 40 + 0.5 hours`. Distances use the
haversine formula with a 6,371 km Earth radius. A driver may reach exactly 9 hours, and a truck
with exactly 7,500 kg GVW does not trigger the HMV rule.

Valid pairs are ordered by a lower-is-better lexicographic score. First the service preserves
scarce capabilities: refrigeration, hazmat approval/certification, and HMV capability on a light
truck. Then it prefers a tighter fit, measured by the larger of the weight and volume utilization
ratios. Express orders next prefer a higher driver rating; standard orders prefer less remaining
driver-hours headroom after the trip. Stable truck and driver IDs break ties. The response reason includes the score
tiers and fit ratios. This favors express service and avoids consuming specialist resources when
ordinary vehicles can handle the order.

An unroutable order returns the rules that rejected candidate trucks or drivers, with rejection
counts and examples, under the common error structure shown below.

## Endpoints

All request and response bodies are JSON. `curl.exe` is used in PowerShell to avoid its historical
`curl` alias. The routable request shown below is also stored in `examples/route_order.json`:

```json
{
  "order_id": "DEMO-ROUTE-001",
  "customer": "Example customer",
  "pickup_lat": 28.6139,
  "pickup_lon": 77.209,
  "drop_lat": 28.7,
  "drop_lon": 77.3,
  "weight_kg": 100,
  "volume_m3": 1,
  "temp_controlled": false,
  "hazmat": false,
  "priority": "standard"
}
```

The full route response includes `order_id`, `status`, driver and truck objects, `depot`,
`distance_km`, `estimated_hours`, an explanatory `reason`, timestamps, and
`idempotent_replay`. For example, the response begins with `{"order_id":"DEMO-ROUTE-001",
"status":"active"...}` and includes the selected IDs and measured distances.

### Health and fleet

`GET /health` returns `{"status":"ok"}`.

```powershell
curl.exe http://127.0.0.1:8000/health
curl.exe "http://127.0.0.1:8000/drivers?available=true"
curl.exe "http://127.0.0.1:8000/trucks?available=true"
```

Driver and truck list responses contain `count` and `items`. Each item includes its CSV fields
and a live `available` flag. The optional `available` filter accepts `true` or `false`.
For example, `GET /drivers` returns `{"count":30,"items":[{"driver_id":"D001",
"name":"...","licence_class":"HMV","available":true,...}]}`; `GET /trucks` returns
`{"count":32,"items":[{"truck_id":"T001","truck_type":"lcv","status":"available",
"available":true,...}]}`. Each item also contains its other documented fleet fields.

### Route one order

```powershell
curl.exe -X POST http://127.0.0.1:8000/orders/route `
  -H "Content-Type: application/json" `
  --data-binary "@examples/route_order.json"
curl.exe -X POST http://127.0.0.1:8000/orders/route `
  -H "Content-Type: application/json" `
  --data-binary "@examples/unroutable_heavy.json"
curl.exe -X POST http://127.0.0.1:8000/orders/route `
  -H "Content-Type: application/json" `
  --data-binary "@examples/hazmat_temp.json"
curl.exe -X POST http://127.0.0.1:8000/orders/route `
  -H "Content-Type: application/json" `
  --data-binary "@examples/invalid_order.json"
```

On macOS/Linux, use `curl` in place of `curl.exe`; the `--data-binary @examples/...json`
arguments are the same. For example:

```sh
curl -X POST http://127.0.0.1:8000/orders/route \
  -H 'Content-Type: application/json' --data-binary @examples/route_order.json
curl -X POST http://127.0.0.1:8000/orders/route \
  -H 'Content-Type: application/json' --data-binary @examples/unroutable_heavy.json
curl -X POST http://127.0.0.1:8000/orders/route \
  -H 'Content-Type: application/json' --data-binary @examples/hazmat_temp.json
curl -X POST http://127.0.0.1:8000/orders/route \
  -H 'Content-Type: application/json' --data-binary @examples/invalid_order.json
```

The corresponding read and lifecycle calls work the same way with `curl`:

```sh
curl http://127.0.0.1:8000/health
curl 'http://127.0.0.1:8000/drivers?available=true'
curl 'http://127.0.0.1:8000/trucks?available=true'
curl -X POST http://127.0.0.1:8000/orders/route-batch \
  -H 'Content-Type: application/json' --data-binary @examples/batch.json
curl http://127.0.0.1:8000/assignments
curl 'http://127.0.0.1:8000/assignments?status=active'
curl http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
curl -X POST http://127.0.0.1:8000/assignments/DEMO-ROUTE-001/complete
curl -X DELETE http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
```

A new assignment returns 201. Posting the same ID and payload again returns 200 with
`idempotent_replay: true`. Unroutable orders return 409 with a `UNROUTABLE` error and blocking
rules. Invalid request values return 422.

The response has `status: active`, a driver object containing its selected ID and qualifications,
a truck object containing its ID and capacities, the depot, all three distances, estimated hours,
a reason summary with score details, timestamps, and `idempotent_replay: false`. Values depend on
current fleet state.

### Route a batch

`POST /orders/route-batch` accepts `{"orders": [...]}` with 1–100 entries. Each result includes
its input `index`, `order_id`, outcome, assignment or error, and duplicate reference if applicable.
The response has outcome counts and `processing_order`.

```powershell
curl.exe -X POST http://127.0.0.1:8000/orders/route-batch `
  -H "Content-Type: application/json" `
  --data-binary "@examples/batch.json"
```

```sh
curl -X POST http://127.0.0.1:8000/orders/route-batch \
  -H 'Content-Type: application/json' --data-binary @examples/batch.json
```

The batch example contains one valid order. Valid first occurrences are processed by express
priority, then the number of hazmat/temperature requirements, descending weight, and input order.
That gives scarce specialist resources to orders least able to use substitutes, while express
orders receive earlier choice. Results remain in input order. Identical duplicate IDs repeat the
first outcome; changed payloads for the same ID conflict. Invalid entries are reported per item.
One write transaction covers all valid unique items: unroutable siblings do not undo assignments,
but a database failure rolls back the batch.

### Assignment history and lifecycle

```powershell
curl.exe http://127.0.0.1:8000/assignments
curl.exe "http://127.0.0.1:8000/assignments?status=active"
curl.exe http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
curl.exe -X POST http://127.0.0.1:8000/assignments/DEMO-ROUTE-001/complete
curl.exe -X DELETE http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
```

List responses contain `count` and `items`; the status filter accepts `active`, `completed`, or
`cancelled`. Get, complete, and cancel return the assignment object with its current status.
Completion adds estimated trip hours to the driver's daily total and releases the truck and
driver. Cancellation also releases both. Repeating the same terminal action is an idempotent
no-op; attempting the opposite terminal transition returns 409. History remains queryable.

The list response resembles `{"count":1,"items":[{"order_id":"...","status":"active",...}]}`.
Get returns one assignment with `status: active`; complete and cancel return that assignment with
`status: completed` or `status: cancelled` respectively.

The list response resembles `{"count":1,"items":[{"order_id":"...","status":"active",...}]}`.
Get returns one assignment with `status: active`; complete and cancel return that assignment with
`status: completed` or `status: cancelled` respectively.

```sh
curl http://127.0.0.1:8000/assignments
curl 'http://127.0.0.1:8000/assignments?status=active'
curl http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
curl -X POST http://127.0.0.1:8000/assignments/DEMO-ROUTE-001/complete
curl -X DELETE http://127.0.0.1:8000/assignments/DEMO-ROUTE-001
```

### Error responses

Errors share the shape `{"error":{"code":"...","message":"...","details":...}}`.

| Status | Meaning |
| --- | --- |
| 404 | Unknown route or assignment. |
| 405 | Unsupported method. |
| 409 | Unroutable order, changed payload for an existing ID, or invalid state transition. |
| 422 | Missing or invalid field, malformed JSON, or invalid batch shape. |
| 500 | Unexpected failure; response does not expose traceback text. |
| 503 | SQLite writer lock wait expired; response includes `Retry-After: 1`. |

## Data quality and persistence

CSV headers and values are validated before seeding. Bad rows are quarantined with their physical
line numbers; valid rows continue loading. Identical duplicate IDs keep the first row and report a
warning. Conflicting IDs quarantine every row in that ID group so the loader does not silently
choose one. The supplied audit identifies these issues:

| File | Finding | Handling |
| --- | --- | --- |
| `orders.csv` | O0001 occurs twice with conflicting values (lines 2 and 31). | Both rows are quarantined. |
| `orders.csv` | O0028 has zero weight and volume (line 29). | Row is quarantined with range errors. |
| `drivers.csv`, `trucks.csv` | All supplied records pass the loader checks. | All valid fleet records load. |

Assignments and driver hours live in SQLite and survive restarts. Startup seeds drivers and trucks
only when each respective table is empty, preserving later state and edits. Delete the configured
database file while the server is stopped to reset the sample fleet. The default database is
`var/routing.db`.

## Assumptions

The following decisions fill gaps in the assignment and data dictionary:

| ID | Assumption |
| --- | --- |
| U1 | After delivery, the truck and driver are treated as returned to their home depot; relocation is not modeled. The trip estimate has no return leg. |
| U2 | A delivery uses a depot only if pickup is within 100 km of it. |
| U3 | Exactly 9 estimated hours is allowed; HMV is required only above 7,500 kg GVW. |
| U4 | Trip hours are `(depot-to-pickup + pickup-to-drop) / 40 km/h + 0.5 hours`, using a spherical Earth radius of 6,371 km. |
| U5 | Driver hours do not reset automatically; completing an assignment adds its estimate once. |
| U6 | Cancellation releases the driver and truck without adding driving hours. |
| U7 | `orders.csv` is an audit/sample source only; runtime seeding loads drivers and trucks. |
| U8 | Each fleet table is seeded only while empty, preserving operational edits. |
| U9 | CSV rows with errors are quarantined; identical duplicate IDs keep the first row and conflicting groups are all quarantined. |
| U10 | API order JSON field names mirror `orders.csv`, including coordinate fields. |
| U11 | Cancellation and completion use serialized transactions. |
| U12 | Completing an assignment adds estimated hours to the driver's total exactly once. |
| U13 | An unroutable attempt is not persisted and may be evaluated again with the same ID. |
| U14 | Assignment history remains queryable after cancellation or completion. |

The rating and priority score is a product choice described above. SQLite serializes writes within
this service; the concurrency tests cover multiple threads and HTTP calls in one process, not
multi-host database deployment or throughput.

## Requirement traceability

| Assignment requirement | Implementation | Tests |
| --- | --- | --- |
| Part A: A1 availability and reservations | `app/domain/rules.py`, `app/services/routing_service.py` | `test_each_hard_rule_has_failing_and_passing_cases`, `test_scarce_resources_race_reserves_each_once` |
| Part A: A2 weight/volume | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases`, `test_sample_unroutable_orders_name_expected_rules` |
| Part A: A3 refrigeration | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases` |
| Part A: A4 hazmat | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases`, `test_sample_unroutable_orders_name_expected_rules` |
| Part A: A5 GVW/licence | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases` |
| Part A: A6 same depot | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases` |
| Part A: A7 hours and haversine estimate | `app/domain/geo.py`, `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases`, `test_haversine_boundaries_and_known_distances` |
| Part A: A8 pickup radius | `app/domain/rules.py` | `test_each_hard_rule_has_failing_and_passing_cases` |
| Part A: best pair and explanation | `app/domain/scoring.py`, `app/domain/engine.py` | `test_score_prefers_non_specialized_truck_and_tighter_fit`, `test_priority_driver_scores_and_explanation` |
| Part B: health, driver/truck list and availability filter | `app/api/routes.py`, `app/main.py` | `test_health_returns_ok`, `test_fleet_lists_and_availability_filter` |
| Part B: route, success explanation and blocked reasons | `app/api/routes.py`, `app/api/schemas.py` | `test_route_creates_then_replays`, `test_changed_payload_conflicts_and_unroutable_is_structured` |
| Part B: batch route | `app/api/routes.py`, `app/services/routing_service.py` | `test_batch_processing_order_results_and_partial_outcomes`, `test_batch_failure_rolls_back_all_inserted_rows` |
| Part B: assignment list | `app/api/routes.py` | `test_list_assignments_includes_all_statuses`, `test_assignment_lists_newest_first_and_filter` |
| Part B: get assignment | `app/api/routes.py` | `test_cancel_replay_and_newest_record`, `test_assignment_not_found_and_invalid_status` |
| Part B: cancel assignment | `app/api/routes.py`, `app/services/assignment_service.py` | `test_cancel_frees_resources_and_order_id_can_be_reused`, `test_cancel_idempotency_transitions_and_missing` |
| Part B: complete assignment | `app/api/routes.py`, `app/services/assignment_service.py` | `test_complete_hours_once_and_lifecycle_errors`, `test_completed_hours_can_block_later_route` |
| Part C: repeated calls and payload conflicts | `app/services/routing_service.py` | `test_create_reserve_and_replay`, `test_conflict_unroutable_and_cancelled_id_reuse` |
| Part C: simultaneous requests and database busy response | `app/infra/db.py`, `app/services/routing_service.py` | `test_scarce_resources_race_reserves_each_once`, `test_http_scarce_resource_and_retry_races`, `test_http_busy_database_returns_503_then_recovers` |
| Part C: batch ordering and independent results | `app/services/routing_service.py` | `test_express_order_is_processed_before_earlier_standard`, `test_special_requirements_are_processed_before_easy_orders`, `test_batch_processing_order_results_and_partial_outcomes` |
| Part C: invalid API input | `app/api/schemas.py`, `app/api/errors.py` | `test_invalid_values_are_rejected`, `test_malformed_json_nonfinite_and_extra_field` |
| Part C: CSV data quality | `app/infra/csv_loader.py` | `test_provided_data_quality`, `test_duplicate_ids_identical_and_conflicting` |
| Part C: restart persistence and rollback | `app/infra/seed.py`, `app/infra/db.py` | `test_assignments_hours_and_driver_edits_survive_restarts`, `test_exception_after_insert_rolls_back_and_resources_remain_free` |
| Part D: automated rules and API coverage | `tests/unit`, `tests/service`, `tests/api` | `test_each_hard_rule_has_failing_and_passing_cases`, `test_route_creates_then_replays`, `test_cancel_frees_resources_and_order_id_can_be_reused` |
| Part D: reviewer setup, endpoint examples, assumptions, and next steps | `README.md`, `docs/DESIGN.md` | Manual review against `ASSIGNMENT.md` Parts A-D |

## With more time

- Add a migration system and production-grade database deployment instead of relying on local SQLite.
- Add authentication, authorization, rate limits, and request-level operational metrics.
- Add a policy for daily driver-hour resets and assignment timeout/recovery.
- Add richer dispatch objectives and evaluate them against real route and cost data.
- Add load testing and multi-process deployment tests.

## AI tool use

AI tools assisted with implementation, documentation, and test construction. The code and decisions
should be reviewed and explained by the candidate during the follow-up discussion.
