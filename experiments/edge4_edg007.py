#!/usr/bin/env python3
"""EDG_007: smaller coarse problem, or just the cycle schedule?

CC0. Co-authored. MEASURED on the EDG_001 instance set (seed 2026, clause
ratio 4.26, n = 12..60, 20 satisfiable instances per size, budget 60000
energy calls, first-hit scoring). Nothing here is a statement about SAT in
general; it is about this engine at these sizes.

EDG_001 found that random-pair multilevel (ml_random) beats plain annealing.
EDG_006 ruled out the tautology sign rule (and found the projection restart
arm underpowered). Two differences between ml_random and plain annealing
remain unseparated:

  (a) ml_random anneals reduced formulas over fewer variables, and
  (b) ml_random splits the budget into many short anneals with fresh
      high-temperature starts (V-cycles).

This script separates them by running the full formula only, on the exact
cycle structure, per-cycle step counts, temperature profile, and RNG seeds
copied from run_arm / run_multilevel:

  plain_cycled         full formula only; each cycle starts from the previous
                       cycle's end state (the analogue of projection) at
                       T = 2.0 -> 0.01, followed by the L-1 refinement stages
                       at T = 0.5 -> 0.01 with the exact per-level step counts.
  plain_cycled_random  identical, except each cycle starts from a fresh random
                       state (start=None) at T = 2.0 -> 0.01.

Power check runs FIRST, before the main comparison: counts runs where
plain_cycled / plain_cycled_random and ml_random can differ (len(levels) > 1),
and confirms that count exceeds the gap threshold (2/20 at n >= 44).

Pre-registered falsifier (from EDGE4_RESEARCH_GAPS.md):
  plain_cycled reaches ml_random (within 2/20 at n >= 44).

Usage:
  python experiments/edge4_edg007.py [--quick]
"""
import argparse
import json
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import edge4_multilevel as ml  # noqa: E402
from edge4_sat_scaling import random_3sat, dpll, satisfies  # noqa: E402

ARMS = ("plain_cycled", "plain_cycled_random")
GAP_THRESHOLD = 2  # pre-registered falsifier band: within 2/20 at n >= 44


def generate_instances(sizes, k, seed=2026):
    """Exact EDG_001 instance set (same RNG draw order as edge4_multilevel)."""
    rng = random.Random(seed)
    by_n = {}
    for n in sizes:
        inst = []
        while len(inst) < k:
            cl = random_3sat(n, rng)
            if dpll([list(c) for c in cl], {}, [0]) is not None:
                inst.append(cl)
        by_n[n] = inst
    return by_n


def power_check(instances_by_n, budget, steps_per_var=50, gap_threshold=GAP_THRESHOLD):
    """EDG_007 power check: run BEFORE the main comparison.

    Counts, for each n:
      - can_differ_vs_ml_random: runs where ml_random has len(levels) > 1,
        meaning ml_random anneals reduced formulas while plain_cycled /
        plain_cycled_random anneal the full formula from step 0 of cycle 0.
      - multi_cycle_possible: runs where one full cycle's estimated evals
        (3 evals/step) is strictly less than budget, so cycle >= 1 is
        reachable (allowing plain_cycled vs plain_cycled_random to differ
        on runs that do not solve in cycle 0).

    Confirms can_differ_vs_ml_random > gap_threshold at every n >= 44 (and
    every tested n).
    """
    report = {}
    all_pass = True
    for n, inst in instances_by_n.items():
        can_diff = 0
        multi_cyc = 0
        cycle_steps_list = []
        levels_list = []
        for i, cl in enumerate(inst):
            s = 2026 + i
            levels = ml.hierarchy(cl, n, random.Random(s), "random")
            lsizes = [lv[1] for lv in levels]
            levels_list.append(len(lsizes))
            if len(lsizes) > 1:
                can_diff += 1
            c_steps = steps_per_var * (2 * lsizes[-1] + sum(lsizes[:-1]))
            cycle_steps_list.append(c_steps)
            if 3 * c_steps < budget:
                multi_cyc += 1
        passes = can_diff > gap_threshold
        if n >= 44 and not passes:
            all_pass = False
        report[n] = {
            "k": len(inst),
            "can_differ_vs_ml_random": can_diff,
            "multi_cycle_possible": multi_cyc,
            "levels_median": statistics.median(levels_list),
            "steps_per_cycle_median": statistics.median(cycle_steps_list),
            "est_evals_per_cycle_median": 3 * statistics.median(cycle_steps_list),
            "gap_threshold": gap_threshold,
            "passes": passes,
        }
    return all_pass, report


def run_plain_cycled(clauses, n, budget, seed, arm, steps_per_var=50):
    """Full formula only, exact cycle structure, per-cycle step counts,
    temperature profile, and RNG seeds copied from run_arm / run_multilevel."""
    rng = random.Random(seed)
    levels = ml.hierarchy(clauses, n, rng, "random")
    level_sizes = [lv[1] for lv in levels]
    counter = [0, None]
    fine, cycle = None, 0
    while counter[0] < budget and counter[1] is None:
        start = fine if (fine is not None and arm == "plain_cycled") else None
        nv = level_sizes[-1]
        a = ml.anneal_level(clauses, n, start, steps_per_var * nv * 2, 2.0, 0.01,
                            counter, budget, seed + 1000 * cycle)
        if counter[1] is not None or counter[0] >= budget:
            break
        for k in range(len(level_sizes) - 1, 0, -1):
            nv = level_sizes[k - 1]
            a = ml.anneal_level(clauses, n, a, steps_per_var * nv, 0.5, 0.01,
                                counter, budget, seed + 1000 * cycle + k)
            if counter[1] is not None or counter[0] >= budget:
                break
        fine = a
        cycle += 1
    hit = counter[0] if counter[1] is not None else None
    if hit is not None:
        assert satisfies(clauses, counter[1])
    return hit, len(level_sizes), cycle


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--quick", action="store_true")
    a = p.parse_args()

    sizes = [12, 20] if a.quick else [12, 20, 28, 36, 44, 52, 60]
    k = 4 if a.quick else 20
    budget = 30000 if a.quick else 60000

    # Load EDG_001 ml_random and plain baselines
    stored_ml = {}
    stored_plain = {}
    if not a.quick:
        with open(os.path.join(HERE, "edge4_multilevel_results.json"),
                  encoding="utf-8") as f:
            for r in json.load(f)["rows"]:
                stored_ml[r["n"]] = r["first_hit_evals"]["ml_random"]
                stored_plain[r["n"]] = r["first_hit_evals"]["plain"]

    instances_by_n = generate_instances(sizes, k, seed=2026)

    # 1. Power check BEFORE running the main comparison
    power_ok, pcheck = power_check(instances_by_n, budget)
    print(f"EDG_007 power check (threshold > {GAP_THRESHOLD}/{k} at n >= 44): "
          f"{'PASS' if power_ok else 'FAIL'}")
    for n in sizes:
        pc = pcheck[n]
        print(f"  n={n:>2}: can_differ_vs_ml_random={pc['can_differ_vs_ml_random']}/{pc['k']} "
              f"multi_cycle_possible={pc['multi_cycle_possible']}/{pc['k']} "
              f"levels={pc['levels_median']:.0f} "
              f"steps/cycle={pc['steps_per_cycle_median']:.0f} "
              f"(~{pc['est_evals_per_cycle_median']:.0f} evals/cycle)")
    if not power_ok:
        raise SystemExit("Power check failed; aborting before main comparison.")

    # 2. Seed reproducibility check on n=12 against EDG_001 ml_random
    repro_ok = None
    if not a.quick and 12 in stored_ml:
        check12 = [ml.run_multilevel(cl, 12, budget, 2026 + i, "random")[0]
                   for i, cl in enumerate(instances_by_n[12])]
        repro_ok = (check12 == stored_ml[12])
        print(f"Seed reproducibility control (ml_random n=12 vs EDG_001): "
              f"{'PASS (identical)' if repro_ok else 'FAIL (differs)'}")
        if not repro_ok:
            raise SystemExit("Seed reproducibility check failed; aborting.")

    # 3. Main comparison
    print(f"\nEDG_007 cycled control: sizes={sizes} k={k} budget={budget}")
    print(f"{'n':>3} {'plain':>14} {'ml_random':>14} "
          f"{'plain_cycled':>16} {'plain_cyc_rand':>16}  diff(pc-ml)")

    rows = []
    for n in sizes:
        inst = instances_by_n[n]
        res = {arm: [] for arm in ARMS}
        cyc = {arm: [] for arm in ARMS}
        for i, cl in enumerate(inst):
            s = 2026 + i
            for arm in ARMS:
                h, L, c = run_plain_cycled(cl, n, budget, s, arm)
                res[arm].append(h)
                cyc[arm].append(c)

        ml_hits = stored_ml.get(n)
        pl_hits = stored_plain.get(n)

        solved = {arm: sum(v is not None for v in res[arm]) for arm in ARMS}
        med = {arm: (statistics.median([v for v in res[arm] if v is not None])
                     if solved[arm] else None)
               for arm in ARMS}
        if ml_hits is not None:
            solved["ml_random"] = sum(v is not None for v in ml_hits)
            med["ml_random"] = (statistics.median([v for v in ml_hits if v is not None])
                                if solved["ml_random"] else None)
        if pl_hits is not None:
            solved["plain"] = sum(v is not None for v in pl_hits)
            med["plain"] = (statistics.median([v for v in pl_hits if v is not None])
                            if solved["plain"] else None)

        obs_diff_pc_ml = (sum(a != b for a, b in zip(res["plain_cycled"], ml_hits))
                          if ml_hits is not None else None)
        obs_diff_pcr_ml = (sum(a != b for a, b in zip(res["plain_cycled_random"], ml_hits))
                           if ml_hits is not None else None)
        obs_diff_pc_pcr = sum(a != b for a, b in zip(res["plain_cycled"],
                                                     res["plain_cycled_random"]))
        reached_cyc1_pc = sum(c >= 1 for c in cyc["plain_cycled"])

        def cell(key):
            if key not in solved:
                return "n/a"
            m = med[key]
            return f"{solved[key]}/{k} @{None if m is None else int(m)}"

        delta_str = (f"{solved['plain_cycled'] - solved['ml_random']:+d}/{k}"
                     if "ml_random" in solved else "n/a")
        print(f"{n:>3} {cell('plain'):>14} {cell('ml_random'):>14} "
              f"{cell('plain_cycled'):>16} {cell('plain_cycled_random'):>16}  {delta_str}",
              flush=True)

        rows.append({
            "n": n,
            "solved": solved,
            "median_evals_solved": med,
            "first_hit_evals": {
                "plain_cycled": res["plain_cycled"],
                "plain_cycled_random": res["plain_cycled_random"],
                **({"ml_random": ml_hits} if ml_hits is not None else {}),
                **({"plain": pl_hits} if pl_hits is not None else {}),
            },
            "cycles_completed_median": {arm: statistics.median(cyc[arm]) for arm in ARMS},
            "observed_diff_runs": {
                "plain_cycled_vs_ml_random": obs_diff_pc_ml,
                "plain_cycled_random_vs_ml_random": obs_diff_pcr_ml,
                "plain_cycled_vs_plain_cycled_random": obs_diff_pc_pcr,
                "plain_cycled_reached_cycle_ge_1": reached_cyc1_pc,
            },
        })

    # 4. Falsifier evaluation
    falsifier_eval = None
    if not a.quick:
        ge44 = [r for r in rows if r["n"] >= 44]
        gaps_pc = {r["n"]: r["solved"]["plain_cycled"] - r["solved"]["ml_random"]
                   for r in ge44}
        gaps_pcr = {r["n"]: r["solved"]["plain_cycled_random"] - r["solved"]["ml_random"]
                    for r in ge44}
        fired = all(g >= -GAP_THRESHOLD for g in gaps_pc.values())
        pcr_reaches = all(g >= -GAP_THRESHOLD for g in gaps_pcr.values())
        falsifier_eval = {
            "rule": "plain_cycled reaches ml_random (within 2/20 at n >= 44)",
            "plain_cycled_minus_ml_random_n_ge_44": gaps_pc,
            "plain_cycled_random_minus_ml_random_n_ge_44": gaps_pcr,
            "fired": fired,
            "plain_cycled_random_reaches_ml_random": pcr_reaches,
        }
        print("\nPre-registered falsifier check:",
              "FIRED" if fired else "DID NOT FIRE",
              "| plain_cycled - ml_random (n>=44):", gaps_pc,
              "| plain_cycled_random - ml_random (n>=44):", gaps_pcr)

    out = {
        "status": "MEASURED (seeded random 3-SAT)",
        "date": "2026-12-29",
        "experiment": "EDG_007",
        "budget_evals": budget,
        "k": k,
        "power_check_passed": power_ok,
        "power_check": {str(n): v for n, v in pcheck.items()},
        "control_ml_random_n12_reproduces_edg001": repro_ok,
        "falsifier": falsifier_eval,
        "rows": rows,
        "interpretation": "unassigned",
    }
    if not a.quick:
        out_path = os.path.join(HERE, "edge4_edg007_results.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
