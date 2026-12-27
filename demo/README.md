# Offline synthetic model and reliability harness

This runnable reference shows what a daily recap should do **before sending**. It is an independent SQLite/Python semantic model over fictional asset assignments, collection events and work orders, not a Power BI Desktop project or an executed Power Automate flow. No credentials, real data, email adapters, or network calls. The existing HTML sample and DAX/flow excerpts are unchanged. The JSON results are intentionally different from the illustrative HTML sample.

## Reproduce

Python 3.12 and the system IANA timezone database (Ubuntu/macOS; Windows may need the `tzdata` package). From the repository root:

```sh
cd demo
python -m unittest -v
python recap_demo.py
python recap_demo.py --primary rejected
python recap_demo.py --primary unknown
```

The default run emits [expected.json](expected.json) exactly. To simulate a retry across separate CLI processes:

```sh
python recap_demo.py --ledger /tmp/demo-recap.sqlite --primary accepted
python recap_demo.py --ledger /tmp/demo-recap.sqlite --primary accepted
```

Use a fresh ledger path for a fresh scenario, or an in-memory run (default). The second call prints `suppressed:primary_accepted` rather than calling either mock provider. On Windows use a writable file path instead of /tmp. No actual messages are sent.

The `--config` parameter chooses a site, IANA report timezone and maximum age of the completeness check. Copy [config.json](config.json) and change the site to South Campus to see the opposite side of the transfer. `--fixture` changes the input dataset, and `--now` controls an explicit offset-qualified simulated run clock. The default now is Dec 22, 2026 05:30 America/New_York.

## Model and grain

| Entity | Grain | Logic |
| --- | --- | --- |
| assignment | serial, effective-from | Nonoverlapping half-open intervals; historical collections retain their event-time site/zone |
| collection | vendor event ID | Exact repeated IDs/values coalesce; conflicting IDs fail closed; every event must resolve to one assignment |
| work_order | order ID | Snapshot as of the last instant before the report day's end |
| event_fact | collection event ID | Temporal join by stable serial, not name or site prefix |
| delivery ledger | site, report local date, recap type | Atomic unique claim before any mock provider; separate from calculation |

The fixture uses UTC event timestamps, explicit local report boundaries, event counts by four reason classes, and synthetic guest uses associated with collection events. It includes an asset transfer at 18:00 UTC, an event exactly at the move, an event exactly at midnight ending the report day, a zero-fullness asset and open work orders. The model computes daily Fullness/Age, previous day, Sunday-to-date peak, active inventory at end of day, hourly demand, ranked unit/zone counts and open orders. A new site or renamed asset does not retroactively reclassify previous events. The end-of-day inventory can therefore differ from the units that had collections earlier that day. Hourly output stays at 24 local clock buckets; repeated fall-back hours aggregate into the same clock hour. The original email groups the early morning hours into one bucket; this normalized model keeps them separate. Guest uses are synthetic event-linked counts, not a verified equivalent to the vendor's interval metric.

A complete source can legitimately have zero events. The independent completeness assertion (coverage start/end and check time) must cover the entire prior-day/week comparison through the report's exclusive end; the check must be fresh. It is not inferred from the timestamp of the most recent collection.

## Delivery decision table

| Primary outcome | Fallback? | Ledger state |
| --- | --- | --- |
| Confirmed accepted | No | primary_accepted |
| Explicit confirmed rejection, backup accepted | Yes | fallback_accepted |
| Explicit confirmed rejection, backup rejected | Yes | failed |
| Ambiguous timeout/exception, or ambiguous backup outcome | No further attempt | review_required |
| Existing claim (including interrupted attempt) | No | suppress duplicate; review ledger |

Accepted means provider acceptance only, not actual inbox delivery. The ledger intentionally does not automatically retry failed or unknown attempts. With an actual provider, an operator must reconcile sent/draft state first and implement a controlled replay. This differs from the existing flow's timeout-based fallback and is a proposed safer production behavior, not a claim that the exported flow already does this.

## Translation to Power BI / Power Automate (not deployed)

1. Load a controlled synthetic assignment table with stable serial and effective-from/to, a unique event fact table, an explicit date dimension including local date, and open work-order history. Materialize the interval join during ETL or in a model table; do not rely on a many-to-many relationship by site/zone. Use a single active one-to-many calendar-to-event date relationship and event-time site columns. Current inventory requires a separate as-of assignment snapshot.
2. Pass report date/timezone and site configuration to the seven DAX queries, replacing their independent TODAY() calls. Validate source coverage/check time before the first query and derive all seven query results from the same snapshot.
3. Persist the unique report key with a transaction/unique constraint in a suitable tenant-owned datastore before dispatch. Reconcile draft/message state using the provider before retrying an ambiguous send; do not fall back on timeout alone. Do not rely on in-memory variables or a simple check-then-insert without concurrency control.
4. Preserve the tested HTML/PDF presentation and cleanup, but test Graph authentication, permissions, draft/attachment/send states, fallback delivery, DST, cleanup, and actual mail rendering in an authorized sandbox tenant. Explicitly compare each DAX result against the synthetic expected outputs at its declared grain before promotion.

This repository includes a local test harness and sample JSON, not an imported PBIX/TMDL or a claim of native DAX/Power BI Service/Power Automate validation. CI runs only Python and a deterministic output comparison.
