# CVRP Route Planner: a decision-support app for vehicle routing

An interactive Streamlit application for the classical single-depot **Capacitated Vehicle
Routing Problem (CVRP)**. Upload a standard TSPLIB/CVRPLIB `.vrp` file. The app builds a
minimum-distance delivery plan within a 30-second optimisation limit and checks it
independently. You can then:

- view the plan on an interactive map;
- inspect each vehicle and see how the algorithm built the plan;
- compare hypothetical what-if scenarios with the default benchmark plan;
- export the results.

The optimisation algorithm is our own code, written from scratch. The project uses no
optimisation solver, routing library, external API or published solution.

## Project structure

| Path | Purpose |
|---|---|
| `app.py` | Streamlit dashboard (upload, KPIs, map, vehicle breakdown, algorithm transparency, scenarios, insights, exports) |
| `solver.py` | Non-browser entry point: command-line runner, plus re-exports of `parse_vrp`, `solve` and `solve_benchmark` |
| `src/cvrp/parser.py` | In-memory `.vrp` parser with strict validation |
| `src/cvrp/distance.py` | Vectorised integer EUC_2D distance matrix and neighbour lists |
| `src/cvrp/construction.py` | Stage 1: Clarke-Wright savings, Nearest Neighbour, Sweep, fleet-cap repair |
| `src/cvrp/local_search.py` | Stage 2: 2-opt, Or-opt, relocate (1-0), swap (1-1), 2-opt* |
| `src/cvrp/solver.py` | Stages 3–4: kicks (ruin-and-recreate / route dissolution), annealing acceptance, stopping rules |
| `src/cvrp/validator.py` | Independent solution validator (separate code; recomputes distances from coordinates) |
| `src/cvrp/scenarios.py` | What-if engine: capacity/demand/excluded-customer copies, operating cost, vehicle types |
| `src/cvrp/analytics.py` | KPIs, route tables, comparisons, managerial insights, JSON export |
| `src/cvrp/visuals.py` | Plotly figures (route map, convergence, fleet charts, savings) |
| `tests/` | Headless tests (synthetic instances generated in memory) |
| `.streamlit/config.toml` | 5 MB upload limit; Streamlit usage statistics disabled |

## Setup (local)

Requires Python **3.11**. The app was developed and tested with 3.11.9.

```bash
# Windows
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# macOS / Linux
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Run the app locally

```bash
.venv/Scripts/python.exe -m streamlit run app.py      # Windows
.venv/bin/python -m streamlit run app.py              # macOS / Linux
```

Open http://localhost:8501 and upload a `.vrp` file in the sidebar. The app has no bundled
instances and needs no local files.

## Command-line benchmark (no browser)

The CLI calls the same `solve()` function, with the same defaults, as the app.

```bash
# Default Benchmark Mode: original capacity, unlimited fleet, 30 s, seed 42
.venv/Scripts/python.exe solver.py path/to/instance.vrp

# print every route and save the full result as JSON
.venv/Scripts/python.exe solver.py path/to/instance.vrp --routes --json my_result.json

# scenario-style options (reported as "SCENARIO / custom", never as the benchmark)
.venv/Scripts/python.exe solver.py instance.vrp --capacity 800 --max-vehicles 30 --max-route-distance 3000 \
    --time-limit 10 --seed 7 --construction sweep --max-no-improve 50000

# machine-independent reproducibility: stop after a fixed number of kicks
.venv/Scripts/python.exe solver.py instance.vrp --max-iterations 50000
```

From Python:

```python
from solver import parse_vrp, solve_benchmark, solve

inst = parse_vrp(open("instance.vrp", "rb").read())
res = solve_benchmark(inst)          # identical to the app's "Run Default Benchmark"
res["routes"]          # routes as node IDs, each depot ... depot
res["total_distance"]  # recomputed by the independent validator
res["feasible"]        # True only if the validator confirms every check
res["elapsed_s"], res["time_to_best_s"], res["convergence"]   # convergence: (seconds, best, kick)
```

Exit codes: 0 for a validated feasible plan, 1 if no validated plan, 2 for invalid input.

## Model and assumptions

- One depot and identical vehicles in the benchmark. Every customer is visited exactly once (no split
  deliveries). Every route starts and ends at the depot. A route's load must not exceed the vehicle capacity.
  There are no time windows.
- Objective: total distance. Each edge is the TSPLIB EUC_2D integer distance
  `floor(sqrt((xi-xj)^2 + (yi-yj)^2) + 0.5)`, including the legs from the depot to the first customer and from
  the last customer back to the depot. The total is the sum of these integer edges.
- **Default Benchmark Mode:** capacity from the file, unlimited homogeneous fleet, no extra constraints,
  30-second limit, seed 42. The algorithm settings are identical for every instance (`DEFAULTS` in
  `src/cvrp/solver.py`).
- **Operating cost** = fixed cost per vehicle + cost per distance unit, entered in the sidebar. It is reported
  only. The benchmark objective is still distance.
- **Scenarios** (always labelled *hypothetical*, never mixed with the benchmark):
  - vehicle capacity;
  - load buffer (plan each vehicle to at most X% of capacity);
  - demand scaling (rounded up);
  - fleet cap;
  - maximum route distance;
  - excluded customers (their demand is reported as unserved);
  - tiered vehicle types, each with a capacity, an available count, a fixed cost and a cost per distance;
  - time limit, seed, and an early stop after N kicks without improvement.

  With tiered types, routes are optimised for distance using the largest type's capacity. Each route then gets
  the cheapest available type that can carry its load (a greedy assignment, largest loads first). If the
  assignment fails, the plan is reported as not feasible. If no plan is found under the limits, that does not
  prove that none exists, unless a single customer's round trip already exceeds the route limit.

## Solver methodology (four stages, one monotonic time budget)

A `time.monotonic()` timer starts before the distance matrix is built. The search stops 0.1 s before the
limit (maximum 30 s) and returns the best feasible plan, with the time it was found.

1. **Construct:** Clarke-Wright parallel savings, merging only when capacity allows (and, in scenarios, the
   route limit). Nearest Neighbour and Sweep are also available, for comparison and on the CLI. With a fleet
   cap, construction removes routes and reinserts their customers, and falls back to first-fit-decreasing
   packing if needed.
2. **Improve:** granular first-improvement local search on pairs of nearby customers (30 nearest neighbours):
   - between routes: relocate (1-0), swap (1-1), and 2-opt* in three variants;
   - within a route: 2-opt, and Or-opt that moves segments of 1–3 customers.

   Each move is evaluated in O(1) from the NumPy distance matrix, with prefix loads for the capacity check.
3. **Escape (kicks):** an iterated ruin-and-recreate in the spirit of *slack induction by string removals*.
   - **Ruin:** remove short strings (or split strings) of neighbouring customers from a few adjacent routes.
     In 5% of kicks, dissolve one of the three lightest routes instead.
   - **Recreate:** reinsert those customers at the cheapest feasible positions in nearby routes, in a random,
     demand or distance order, with 1% random "blinks".
   - **Accept:** simulated annealing as a controlled threshold. The temperature falls geometrically from
     1.0× to 0.01× the mean edge length of the starting plan.
   - **Polish:** Stage 2 runs on the best plan at most once per second (or every 10,000 kicks in
     iteration-bounded runs).
4. **Stop:** at the time limit, or optionally at an iteration cap or after N kicks without improvement. The
   cooling schedule is time-based, so the no-improvement stop is meaningful only for large N (tens of
   thousands).

The independent validator then checks coverage, node IDs, depot start and end, loads, any scenario limits, and
the exact distance. This runs after the timer stops. A plan is labelled feasible only if every check passes.

Randomness comes from `random.Random(seed)`. A time-limited run varies slightly between machines and runs,
because the number of kicks completed in 30 s depends on CPU speed and load. `--max-iterations` gives a
bit-identical repeat.

## Privacy and data handling

- Uploads are read into memory and stored only in that browser session's `st.session_state`.
- The app writes nothing to disk, uses no cross-session cache, does not log file contents and does not
  contact external services. Streamlit usage statistics are disabled.
- Removing or replacing the upload clears all results for the session.
- The app asks users not to upload confidential or personal data.
- Downloads (CSV/JSON) are generated in memory and sent only to the user's browser.

## Tests

```bash
.venv/Scripts/python.exe tests/test_core.py   # parser errors, validator, solver, reproducibility, scenarios
.venv/Scripts/python.exe tests/test_app.py    # headless Streamlit session (about 45 s)
```

## Deploy on Streamlit Community Cloud

1. The code is in a public GitHub repository. The `.gitignore` keeps `*.vrp` instance files, `NOTE.md`,
   virtual environments, logs and secrets out of Git.
2. At https://share.streamlit.io choose **Create app**. Select the repository, branch `main` and main file
   `app.py`.
3. Under **Advanced settings**, select Python **3.11**. Dependencies install from `requirements.txt`.
4. Deploy, then test it by uploading any compatible `.vrp` file.

The deployed app and the CLI run the same solver code. Times on the shared cloud machine may differ from local
times, but the 30-second limit is enforced in the code.
