"""Headless Streamlit app test (AppTest). Run: .venv/Scripts/python.exe tests/test_app.py

Uses a synthetic, differently named .vrp generated in memory; does not need the course files.
Takes about 45 s (the benchmark button always runs the full 30 s Default Benchmark).
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.synthetic import make_vrp  # noqa: E402

APP = os.path.join(ROOT, "app.py")


def snapshot():
    files = {}
    for base in (ROOT, tempfile.gettempdir()):
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in (".venv", "__pycache__", ".git")]
            if base != ROOT and dirpath.count(os.sep) - base.count(os.sep) > 1:
                dirnames[:] = []
            for f in filenames:
                p = os.path.join(dirpath, f)
                try:
                    files[p] = os.path.getmtime(p)
                except OSError:
                    pass
    return files


def texts(at):
    out = []
    for coll in (at.markdown, at.info, at.error, at.warning, at.success, at.caption, at.title):
        out += [e.value for e in coll]
    return "\n".join(map(str, out))


def main():
    before = snapshot()
    t_start = time.time()
    payload = make_vrp(n_customers=150, capacity=180, seed=11, name="depot_east_week49").encode()

    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception, at.exception
    assert "Upload a CVRP instance" in texts(at)
    print("1. no upload -> upload instruction shown")

    at.file_uploader[0].set_value(("depot_east_week49.vrp", payload, "application/octet-stream")).run()
    assert not at.exception, at.exception
    inst = at.session_state["inst"]
    assert inst.name == "depot_east_week49" and inst.n_customers == 150
    assert "depot_east_week49" in texts(at)
    print("2. differently named .vrp parsed:", inst.name, inst.n_customers, "customers, capacity", inst.capacity)

    at.button(key="run_bench").click().run(timeout=90)
    assert not at.exception, at.exception
    bench = at.session_state["bench"]
    r = bench["result"]
    assert r["feasible"] and r["elapsed_s"] <= 30.0
    assert "Verified" in texts(at) or "✓ Verified" in str([m.value for m in at.markdown])
    at.switch_page("views/dashboard.py").run()
    assert not at.exception, at.exception
    assert "Verified" in [m.value for m in at.metric if m.label.startswith("Feasibility")][0]
    for page in ("views/vehicles.py", "views/insights.py", "views/algorithm.py", "views/method.py"):
        at.switch_page(page).run()
        assert not at.exception, (page, at.exception)
    at.switch_page("views/algorithm.py").run()
    at.button(key="cmp_btn").click().run(timeout=60)
    assert not at.exception, at.exception
    assert at.session_state["construction_cmp"]["cmp"].shape[0] == 3
    print(f"3. benchmark: distance {r['total_distance']}, vehicles {r['vehicles_used']}, "
          f"elapsed {r['elapsed_s']} s, best at {r['time_to_best_s']} s, feasible {r['feasible']}")

    # scenario: larger vehicles, 3 s, then a fleet-capped scenario
    at.switch_page("views/scenarios.py").run()
    assert not at.exception, at.exception
    [s for s in at.number_input if s.label == "Vehicle capacity"][0].set_value(250)
    [s for s in at.slider if s.label.startswith("Time limit")][0].set_value(3)
    [s for s in at.text_input if s.label.startswith("Scenario name")][0].set_value("Bigger trucks")
    [b for b in at.button if b.label.startswith("▶ Run scenario")][0].click().run(timeout=60)
    assert not at.exception, at.exception
    sc = at.session_state["scenarios"]
    assert len(sc) == 1 and sc[0]["kind"] == "scenario" and sc[0]["capacity"] == 250
    assert at.session_state["bench"]["result"] is r, "benchmark must not be modified by scenarios"
    cmp = [d for d in at.dataframe if "Bigger trucks" in d.value.columns]
    assert cmp, "comparison table missing"
    print("4. scenario 1 comparison table:\n" + cmp[0].value.to_string())

    [s for s in at.number_input if s.label == "Vehicle capacity"][0].set_value(180)
    [c for c in at.checkbox if c.label == "Cap the fleet size"][0].check()
    [s for s in at.number_input if s.label == "Maximum vehicles"][0].set_value(2)
    [s for s in at.text_input if s.label.startswith("Scenario name")][0].set_value("Two trucks only")
    [b for b in at.button if b.label.startswith("▶ Run scenario")][0].click().run(timeout=60)
    assert not at.exception, at.exception
    sc = at.session_state["scenarios"]
    assert len(sc) == 2 and not sc[1]["result"]["feasible"]
    cmp = [d for d in at.dataframe if "Two trucks only" in d.value.columns][0].value
    assert cmp.loc["Feasible (validated)", "Two trucks only"] == "No"
    print("5. infeasible fleet cap scenario reported as not feasible; comparison updated with",
          list(cmp.columns))

    # malformed replacement upload -> error, state cleared
    at.file_uploader[0].set_value(("broken.vrp", b"NAME : x\nTYPE : CVRP\nDIMENSION : 3\n", "text/plain")).run()
    assert not at.exception, at.exception
    assert at.error and "cannot be used" in at.error[0].value
    assert "bench" not in at.session_state and not at.session_state["scenarios"]
    print("6. malformed upload ->", at.error[0].value)

    # valid replacement -> fresh state
    other = make_vrp(n_customers=60, capacity=100, seed=3, name="other_site").encode()
    at.file_uploader[0].set_value(("other_site.vrp", other, "text/plain")).run()
    assert not at.exception and "bench" not in at.session_state and at.session_state["inst"].name == "other_site"
    print("7. replacement upload -> previous results cleared")

    at.file_uploader[0].set_value(None).run()
    assert not at.exception and "inst" not in at.session_state and "file_id" not in at.session_state
    print("8. upload removed -> session data cleared, instruction shown again")

    # session isolation: a second, independent session sees nothing from the first
    at2 = AppTest.from_file(APP, default_timeout=60).run()
    at.file_uploader[0].set_value(("depot_east_week49.vrp", payload, "text/plain")).run()
    assert "inst" in at.session_state and "inst" not in at2.session_state
    assert "Upload a CVRP instance" in texts(at2)
    print("9. second session independent (no instance, no results)")

    # HTML injection guard: a hostile NAME is shown escaped, never as markup
    evil = make_vrp(n_customers=20, capacity=100, seed=5, name="<img src=x onerror=alert(1)>").encode()
    at.switch_page("views/planning.py").run()
    at.file_uploader[0].set_value(("evil.vrp", evil, "text/plain")).run()
    assert not at.exception, at.exception
    html_blobs = " ".join(str(m.value) for m in at.markdown)
    assert "<img src=x" not in html_blobs and "&lt;img src=x" in html_blobs
    print("10a. hostile instance NAME rendered escaped")

    after = snapshot()
    new = [p for p in after if p not in before]
    changed = [p for p in after if p in before and after[p] != before[p]]
    suspicious = [p for p in new + changed if p.startswith(ROOT) or "depot_east" in p or p.endswith(".vrp")]
    print(f"10. files created/modified during test: project dir {[p for p in new + changed if p.startswith(ROOT)]}; "
          f"temp dir new files: {len([p for p in new if not p.startswith(ROOT)])}; suspicious: {suspicious}")
    assert not suspicious
    print(f"ALL APP TESTS PASSED in {time.time() - t_start:.0f} s")


if __name__ == "__main__":
    main()
