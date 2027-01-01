"""Tests for zoom improvements (#1 FAS residual, #2 scale crossover, #3 lateral-turn, #5 ZoomReader)."""

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from experiments.zoom_fas_scale_control import (
    build_instance,
    compute_fas_coarse_residual,
    run_arm,
    verify_incremental_delta_e,
)
from experiments.zoom_reader import (
    ZOOM_LEVELS,
    BloomAtlasZoomReader,
    LatticeZoomReader,
    SymbolSetZoomReader,
    run_demo,
)


def test_incremental_delta_e_matches_exact_across_sizes_and_regimes():
    for L in (8, 16):
        for reg in ("fine_seam_constrained", "deceptive_fine_traps"):
            inst = build_instance(L, reg, seed=0)
            err = verify_incremental_delta_e(inst, n_steps=250)
            assert err < 1e-10, f"Delta-E error {err} at L={L}, {reg}"


def test_all_six_arms_respect_budget_and_are_deterministic():
    arms = (
        "arm_A_flat",
        "arm_B_legacy_wipe",
        "arm_D_bidir_lean",
        "arm_E_fas_residual",
        "arm_F_lateral_only",
        "arm_G_zoom_fas_lateral",
    )
    inst = build_instance(8, "fine_seam_constrained", seed=3)
    rng = random.Random(123)
    init_fine = [rng.randrange(8) for _ in range(inst.N)]
    for arm in arms:
        r1 = run_arm(inst, arm, init_fine, budget_per_site=48, seed=3)
        r2 = run_arm(inst, arm, init_fine, budget_per_site=48, seed=3)
        assert r1["evals_used"] <= r1["budget_limit"]
        assert r1["final_energy"] == r2["final_energy"]
        assert r1["final_state_sample"] == r2["final_state_sample"]


def test_fas_residual_detects_fine_seam_twist_and_charges_exact_cost():
    inst = build_instance(8, "fine_seam_constrained", seed=0)
    # All-0 fine and coarse state: every twisted seam is maximally frustrated in state 0
    x_fine = [0] * inst.N
    x_coarse = [0] * inst.M_coarse
    tau, cost = compute_fas_coarse_residual(inst, x_fine, x_coarse, alpha_fas=0.75)
    assert cost == 8 * inst.M_coarse
    for b in range(inst.M_coarse):
        assert min(tau[b]) == 0.0
        # Against all-0 neighbors, anti-aligned state 2 must have strictly lower FAS residual than state 0
        assert tau[b][2] < tau[b][0]


def test_zoom_reader_all_three_adapters_and_navigation():
    inst = build_instance(8, "deceptive_fine_traps", seed=1)
    init_fine = [0] * inst.N
    readers = [
        LatticeZoomReader(inst, init_fine),
        BloomAtlasZoomReader(seed=0),
        SymbolSetZoomReader(),
    ]
    for reader in readers:
        assert reader.zoom == "web"
        # Walk down web -> shape -> line -> angle and back up
        visited = [reader.zoom]
        for _ in range(4):
            visited.append(reader.zoom_in())
        assert visited[:4] == list(ZOOM_LEVELS)
        assert visited[-1] == "angle"
        for _ in range(4):
            reader.zoom_out()
        assert reader.zoom == "web"

        for z in ZOOM_LEVELS:
            reader.set_zoom(z)
            for side in reader.available_sides:
                reader.turn_side(side)
                reading = reader.read()
                assert reading.zoom == z
                assert reading.side == side
                assert len(reading.summary) > 10
                assert len(reading.dropped_vs_inner) > 5
                assert len(reading.revealed_vs_outer) > 5


def test_zoom_reader_demo_runs_and_covers_all_three_substrates():
    demo = run_demo()
    assert set(demo["adapters"].keys()) == {
        "octahedral_lattice",
        "mandala_bloom_atlas",
        "physical_symbol_set",
    }
    assert demo["adapters"]["octahedral_lattice"]["readings_count"] == 12
    assert demo["adapters"]["mandala_bloom_atlas"]["readings_count"] == 12
    assert demo["adapters"]["physical_symbol_set"]["readings_count"] == 16


if __name__ == "__main__":
    tests = [
        test_incremental_delta_e_matches_exact_across_sizes_and_regimes,
        test_all_six_arms_respect_budget_and_are_deterministic,
        test_fas_residual_detects_fine_seam_twist_and_charges_exact_cost,
        test_zoom_reader_all_three_adapters_and_navigation,
        test_zoom_reader_demo_runs_and_covers_all_three_substrates,
    ]
    for fn in tests:
        fn()
        print(f"  PASS  {fn.__name__}")
    print(f"\n{len(tests)} passed, 0 failed out of {len(tests)} tests")
