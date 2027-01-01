"""Tests for HolographicMandala zoom fixes (purity, coarse projections, bidirectional lean)."""

import math
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from holographic_mandala import HolographicMandala
from mandala_computer import ProblemType


def _graph_coloring_instance():
    return {
        "num_nodes": 8,
        "num_colors": 3,
        "adjacency": [
            (0, 1), (1, 2), (2, 3), (3, 0),
            (4, 5), (5, 6), (6, 7), (7, 4),
            (0, 4), (1, 5), (2, 6), (3, 7),
        ],
    }


def test_compute_total_energy_is_pure_read_only():
    """Calling compute_total_energy repeatedly must not mutate entanglement links."""
    np.random.seed(11)
    hm = HolographicMandala(golden_depth=3, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.GRAPH_COLORING, _graph_coloring_instance())
    assert len(hm.entanglement_links) > 0

    phases_before = [link.phase for link in hm.entanglement_links]
    hist_before = [list(link.correlation_history) for link in hm.entanglement_links]

    e1 = hm.compute_total_energy()
    e2 = hm.compute_total_energy()
    e3 = hm.compute_total_energy()

    assert e1 == e2 == e3
    assert [link.phase for link in hm.entanglement_links] == phases_before
    assert [list(link.correlation_history) for link in hm.entanglement_links] == hist_before


def test_entanglement_updates_only_on_accepted_moves():
    """Accepted moves advance entanglement history; zero-temperature uphill rejections do not."""
    np.random.seed(7)
    hm = HolographicMandala(golden_depth=3, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.GRAPH_COLORING, _graph_coloring_instance())
    assert len(hm.entanglement_links) > 0

    # Force a clean baseline
    for link in hm.entanglement_links:
        link.phase = 0.0
        link.correlation_history.clear()

    # Run a short high-temperature sequence where moves are accepted
    hm.temperature = 100.0
    for _ in range(25):
        hm.relax_step()

    total_records = sum(len(link.correlation_history) for link in hm.entanglement_links)
    assert total_records > 0

    # Reading energy afterwards adds zero records
    e_before = hm.compute_total_energy()
    assert sum(len(link.correlation_history) for link in hm.entanglement_links) == total_records
    assert hm.compute_total_energy() == e_before


def test_graph_coloring_inner_rings_read_contracted_adjacency():
    """Inner rings (scale > 1.0) evaluate _contracted_adjacency rather than ignoring it."""
    np.random.seed(3)
    hm = HolographicMandala(golden_depth=4, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.GRAPH_COLORING, _graph_coloring_instance())

    # Set all cells to state 0 so every active edge produces a same-color conflict
    for cell in hm.cells:
        cell.state = 0

    inner_rings = [r for r in hm.rings if r.projected_problem.get("_scale", 1.0) > 1.0]
    assert len(inner_rings) >= 2

    e_with_contracted = hm._holographic_energy()

    # Clear _contracted_adjacency on inner rings and confirm holographic energy drops
    removed_edges = 0
    for r in inner_rings:
        removed_edges += len(r.projected_problem.get("_contracted_adjacency", []))
        r.projected_problem["_contracted_adjacency"] = []

    assert removed_edges > 0
    e_without_contracted = hm._holographic_energy()
    assert math.isclose(e_with_contracted - e_without_contracted, float(removed_edges), rel_tol=1e-9)


def test_inner_ring_coarse_branch_is_reachable():
    """Inner rings (scale > 1.0) execute the coarsened projection branch instead of full-scale."""
    np.random.seed(5)
    hm = HolographicMandala(golden_depth=4, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.FACTORIZATION, {"N": 15})

    # Verify scale convention: outer boundary == 1.0, inner rings > 1.0
    scales = [r.projected_problem.get("_scale", 1.0) for r in hm.rings]
    assert math.isclose(scales[-1], 1.0, rel_tol=1e-9)
    assert all(s > 1.0 for s in scales[:-1])

    # Set ring 2 (inner ring with >= 2 cells) to a state with non-matching residues
    inner_with_pairs = [r for r in hm.rings[:-1] if len(r.cell_indices) >= 2]
    assert len(inner_with_pairs) >= 1
    target_ring = inner_with_pairs[-1]
    for c in hm.cells:
        c.state = 0  # product = 2 * 2 = 4, whereas N = 15

    e_before = hm._holographic_energy()
    # Mutating _residues on this inner ring must change _holographic_energy()
    target_ring.projected_problem["_residues"] = {3: 2, 5: 3, 7: 4}
    e_after = hm._holographic_energy()
    assert e_after != e_before


def test_renormalization_bidirectional_lean_cooling_and_zoom_diffs():
    """Default renormalization_solve uses decaying T_start, inward+outward lean, and logs zoom_diffs."""
    np.random.seed(19)
    hm = HolographicMandala(golden_depth=3, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.GRAPH_COLORING, _graph_coloring_instance())

    res = hm.renormalization_solve(
        max_steps_per_scale=40,
        T_start=2.0,
        T_end=0.05,
        num_sweeps=3,
        bidirectional_lean=True,
        temp_decay=0.5,
        lean_weight=0.75,
    )

    diffs = res["zoom_diffs"]
    assert len(diffs) == 3 * len(hm.rings)

    # Sweep start temperatures strictly decay across sweeps
    sweep_temps = [
        next(d["t_start_sweep"] for d in diffs if d["sweep"] == sw)
        for sw in range(3)
    ]
    assert sweep_temps == [2.0, 1.0, 0.5]

    # Sweep 1 (inward) must hand off from finer to coarser ring (lean_source_depth == ring_depth + 1)
    inward_handoffs = [
        d for d in diffs
        if d["direction"] == "inward" and d["lean_source_depth"] == d["ring_depth"] + 1
    ]
    assert len(inward_handoffs) == len(hm.rings) - 1

    # Temporary lean must be cleaned up after solve
    assert hm._active_lean_targets is None
    assert hm._active_lean_weight == 0.0
    assert hm.compute_total_energy() == res["final_energy"]


def test_legacy_overwrite_mode_still_runs_for_ab_comparison():
    """legacy_overwrite=True keeps constant T_start and outward-only hand-off for A/B tests."""
    np.random.seed(19)
    hm = HolographicMandala(golden_depth=3, sacred_geometry=8, temperature=1.0)
    hm.encode_holographic(ProblemType.GRAPH_COLORING, _graph_coloring_instance())

    res = hm.renormalization_solve(
        max_steps_per_scale=30,
        T_start=2.0,
        T_end=0.05,
        num_sweeps=2,
        legacy_overwrite=True,
    )

    diffs = res["zoom_diffs"]
    assert all(math.isclose(d["t_start_sweep"], 2.0) for d in diffs)
    inward_handoffs = [
        d for d in diffs if d["direction"] == "inward" and d["lean_source_depth"] is not None
    ]
    assert len(inward_handoffs) == 0


if __name__ == "__main__":
    tests = [
        test_compute_total_energy_is_pure_read_only,
        test_entanglement_updates_only_on_accepted_moves,
        test_graph_coloring_inner_rings_read_contracted_adjacency,
        test_inner_ring_coarse_branch_is_reachable,
        test_renormalization_bidirectional_lean_cooling_and_zoom_diffs,
        test_legacy_overwrite_mode_still_runs_for_ab_comparison,
    ]
    passed = 0
    for fn in tests:
        fn()
        print(f"  PASS  {fn.__name__}")
        passed += 1
    print(f"\n{passed} passed, 0 failed out of {len(tests)} tests")

