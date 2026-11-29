# JMeter Performance Lab

![Performance Tests](https://github.com/raykurt/jmeter-performance-lab/actions/workflows/performance.yml/badge.svg)
![Stress and Spike Tests](https://github.com/raykurt/jmeter-performance-lab/actions/workflows/stress.yml/badge.svg)

A small **Spring Boot + PostgreSQL** service with **1,000,000 rows**, used as a target for **Apache JMeter** load tests.
The pipeline finds a real bottleneck, fixes it, and proves the fix with numbers:

1. Load test the API → the email search is slow
2. Check the query plan → PostgreSQL scans the whole table (`Seq Scan`)
3. Add an index on `email` → the plan becomes an `Index Scan`
4. Load test again → compare Average, Median, P90, P95, P99, throughput and error rate
5. A **performance gate** fails the build if P95 goes above the limit

Everything runs in **GitHub Actions**: the performance run on demand (**Actions → Performance Tests → Run workflow**), stress and spike tests weekly and on demand.

## What it shows

- **JMeter test plan** with three thread groups and parameters (`-Jreaders`, `-Jwriters`, `-Jjourney`, `-Jrampup`, `-Jduration`, `-Jhost`, `-Jport`); a thread group with 0 users does not run
- **Read, write and user-journey scenarios**, random test data (CSV Data Set) and response assertions
- **Correlation**: the journey creates a person, extracts its `id` from the response (JSON Extractor) and uses it in the next requests
- **Warm-up run** before measuring, so JVM start-up does not distort the results
- **Before/after comparison** of the same scenario, with HTML dashboards for every run
- **Percentile-based analysis** (P90/P95/P99), not only averages
- **Performance gates in CI**: P95 limits per request and a 0 % error limit for the journey
- **Stress and spike tests** with an automatic capacity report
- **Root cause analysis** at the database level with `EXPLAIN ANALYZE`

## Scenarios

| Thread group | Requests | Purpose |
|---|---|---|
| **Readers** | `GET /api/persons?email=...`, `GET /api/persons/{id}` | The slow search (before the index) and a fast baseline |
| **Writers** | `POST /api/persons` | Checks that the index does not make inserts noticeably slower |
| **Journey users** | Create a person → get it by the extracted id → search it by email, with 300–700 ms think time | A realistic user flow with correlation between requests |

## Results

Numbers from a GitHub Actions run (they vary slightly from run to run). Every run's numbers are on its **Summary**
page in [GitHub Actions](https://github.com/raykurt/jmeter-performance-lab/actions), and the full JMeter HTML
dashboards are in the `jmeter-reports` artifact.

| Request | P95 before index | P95 after index | Change |
|---|---:|---:|---|
| Search person by email | 351 ms | 2 ms | **176x faster** |
| Get person by id (baseline) | 10 ms | 2 ms | 5x faster |
| Create person (write) | 3 ms | 3 ms | no change |

| Throughput | Before index | After index | Change |
|---|---:|---:|---|
| Readers (search + get by id) | ~44 req/s | ~4,660 req/s | ~105x more |
| Writers (create) | ~3,830 req/s | ~3,520 req/s | ~8 % less |

User journey with correlation (after the index): P95 **10 ms**, **0 % errors**.

What the numbers say:

- **The slow query slowed everything down.** *Get person by id* does not use the email index, yet its P95 dropped
  from 10 ms to 2 ms: the full-table scans kept the database and the connection pool busy, so fast queries waited
  in the queue too.
- **Throughput matters as much as latency.** The same 10 users handle ~105x more requests per second once they
  stop waiting for table scans.
- **The index has a small cost on writes.** Insert latency is unchanged, but write throughput drops by ~8 % because
  every insert also updates the index. A good trade-off for a 105x gain on reads, and measured instead of assumed.

Load profile: 10 readers, 5 writers and 5 journey users, 5 s ramp-up, 30 s per run.

## Query plan

```sql
EXPLAIN ANALYZE
SELECT id, first_name, last_name, email, city, created_at FROM person WHERE email = 'user777777@example.com';
```

- **Before:** `Parallel Seq Scan on person`, every request reads the whole table, and requests queue up under load
- **After** (`CREATE INDEX idx_person_email ON person (email)`): `Index Scan using idx_person_email`, a single lookup

## Stress and spike tests

The regular run answers *"is it fast enough?"*. A separate workflow
([`stress.yml`](.github/workflows/stress.yml)) answers *"how far does it scale, and how does it react to a sudden peak?"*.
It runs once a week and on demand (**Actions → Stress and Spike Tests → Run workflow**, with the user steps and step length as inputs).

| Test | Load profile | Question |
|---|---|---|
| **Stress** | 10 → 25 → 50 → 100 concurrent users, 30 s per step (same test plan, `-Jreaders`) | Up to how many users does P95 stay under 200 ms with < 1 % errors? Where does throughput stop growing? |
| **Spike** | 100 users within 1 second (`-Jrampup=1`), 20 s | Does the service absorb a sudden peak without errors? |

[`scripts/capacity.py`](scripts/capacity.py) turns the results into a report on the run's **Summary** page:

- a table per step: throughput, P95, P99, max, error rate, within limits or not
- **Capacity**: the highest step within the limits, and the first step that exceeds them
- **Saturation**: the first step where more users add less than 10 % throughput (requests start to queue)
- **Spike** result

The build fails only if the smallest step or the spike produces errors above the limit. Slower responses at
the highest steps are the expected outcome of a stress test, so they are reported, not failed.

## Project structure

```
src/main/java/com/raykurt/perflab/   Spring Boot app (search, get by id, create)
src/main/resources/schema.sql        creates the table and seeds 1,000,000 rows (no email index on purpose)
sql/add-index.sql                    the fix
jmeter/person-api-load.jmx           JMeter test plan (readers, writers, journey users)
jmeter/data/users.csv                test data for the journey
scripts/summarize.py                 percentiles, before/after table, performance gates
scripts/capacity.py                  stress/spike report: capacity, saturation point, spike gate
.github/workflows/performance.yml    build, start app, warm-up, before run, add index, after run, journey, compare
.github/workflows/stress.yml         weekly / on-demand stress (stepped load) and spike tests
docker-compose.yml                   PostgreSQL for local runs
```

## Run locally

```bash
docker compose up -d                       # PostgreSQL
mvn spring-boot:run                        # app on http://localhost:8080 (first start seeds the data)

jmeter -n -t jmeter/person-api-load.jmx -l results/before.jtl -e -o reports/before
psql -h localhost -U perflab -d perflab -f sql/add-index.sql     # password: perflab
jmeter -n -t jmeter/person-api-load.jmx -l results/after.jtl -e -o reports/after

python3 scripts/summarize.py --run "Before index=results/before.jtl" --run "After index=results/after.jtl"
```

Other profiles with the same plan:

```bash
# writes only, 5 users
jmeter -n -t jmeter/person-api-load.jmx -l results/write.jtl -Jreaders=0 -Jwriters=5
# user journey with correlation, 5 users
jmeter -n -t jmeter/person-api-load.jmx -l results/journey.jtl -Jreaders=0 -Jjourney=5
# spike: 100 users within 1 second
jmeter -n -t jmeter/person-api-load.jmx -l results/spike.jtl -Jreaders=100 -Jrampup=1 -Jduration=20
```

To run again without the index: `DROP INDEX idx_person_email;`

## Related projects

- [api-test-automation-framework](https://github.com/raykurt/api-test-automation-framework) – API tests with Java, REST Assured and Cucumber
- [playwright-typescript-ui-tests](https://github.com/raykurt/playwright-typescript-ui-tests) – UI tests with Playwright and TypeScript
- [cypress-cucumber-ui-tests](https://github.com/raykurt/cypress-cucumber-ui-tests) – UI tests with Cypress, Cucumber and TypeScript
- [erp-integration-lab](https://github.com/raykurt/erp-integration-lab) – NestJS + Next.js platform with ERP sync, API and Playwright tests
