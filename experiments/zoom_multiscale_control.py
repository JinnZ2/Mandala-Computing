"""
Controlled multi-scale & lateral-turn zoom experiment for Mandala-Computing.

Companion to Zoom.md (PR #42) and dated addendum experiments/ZOOM_ADDENDUM_2026-12-31.md.

What this script does:
1. Audits holographic_mandala.py on main (25ee41e2) by execution, recording:
   - Ring scale_factor >= 1.0 on all rings, leaving the scale < 1.0 coarse branch unreachable.
   - Ring 0 having 1 cell (skipping any 2-cell pair loop).
   - Unread coarsened projection keys for graph_coloring.
   - link.phase and link.correlation_history mutating inside compute_total_energy()
     with zero state changes.
2. Implements a non-hardness, physically anchored 3-scale 2-D octahedral orientation
   lattice (2x2 coarse domains <-> 4x4 mid patches <-> 8x8 fine sites) using the
   repo's exact octahedral coupling kernel K_axial(a, b) = sin(|a - b| * pi / 4)^2
   and atlas/shapes.json orientation vectors.
   Note on temperature scaling: coarse (2x2) and mid (4x4) energies are evaluated as
   intensive energy per fine site (E_extensive / 16 and E_extensive / 4) so that a
   single physical temperature schedule T melts and settles all three zooms on the
   same energy scale.
3. Runs a budget-matched 5-arm controlled experiment across two physical regimes
   (20 deterministic seeds each, exact same 6000 Metropolis proposals per run):
   - Regime 1 (fine_seam_constrained): thin sub-grid fault seams invisible to the smooth
     coarse model dominate the true global ground state (uniform +y beats uniform +x).
   - Regime 2 (deceptive_fine_traps): pre-registered harm control where thin local traps
     favor +y while the true global ground state is uniform +x, testing Claude's warning
     that handing a misleading fine answer back up can degrade coarse.
   Arms:
   - arm_A_flat_fine: single-scale annealing on the 8x8 fine lattice only.
   - arm_B_oneway_wipe_reheat: mirrors holographic_mandala.py (outward hard overwrite,
     constant T_start each sweep, inward sweep carries nothing).
   - arm_C_bidir_wipe_reheat: naive bidirectional hard overwrite + constant T_start.
   - arm_D_bidir_lean_cool: bidirectional balanced intensive lean (lambda_up=0.85,
     lambda_down=0.65, no state overwrite) + decaying T_start across sweeps.
   - arm_E_bidir_overlean_cool: bidirectional overly strong upward lean (lambda_up=2.50)
     + decaying T_start, testing the pre-registered failure mode where fine traps pull
     coarse out of the better global basin.
4. Logs per-sweep zoom diffs (OWED gap #2: what coarse saw that fine missed and vice versa).
5. Provides a readable ZoomReader (OWED gaps #3 and #4) supporting web / shape / line / angle
   queries plus lateral turns onto three physical sides at the same zoom:
   "orientation", "seam_stress", and "scale_tension".

No cryptanalysis or hardness benchmarks are used anywhere in this experiment.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from holographic_mandala import HolographicMandala, ProblemType


# ---------------------------------------------------------------------------
# Octahedral geometry from atlas/shapes.json
# ---------------------------------------------------------------------------

def load_octahedral_states() -> List[Dict]:
    shapes_path = REPO_ROOT / "atlas" / "shapes.json"
    with open(shapes_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    states = []
    for entry in data["octahedral_angles"]:
        th = entry["theta"]
        ph = entry["phi_angle"]
        vec = [
            round(math.sin(th) * math.cos(ph), 6),
            round(math.sin(th) * math.sin(ph), 6),
            round(math.cos(th), 6),
        ]
        states.append({
            "state": entry["state"],
            "label": entry["label"],
            "theta": th,
            "phi_angle": ph,
            "unit_vector": vec,
        })
    return states


# Precomputed 8x8 lookup table for exact Mandala axial coupling kernel:
# K_axial(a, b) = sin(|a - b| * pi / 4)^2
K_AXIAL = np.zeros((8, 8), dtype=np.float64)
for _a in range(8):
    for _b in range(8):
        K_AXIAL[_a, _b] = math.sin(abs(_a - _b) * math.pi / 4.0) ** 2


# ---------------------------------------------------------------------------
# Part A: Live execution audit of holographic_mandala.py at main (25ee41e2)
# ---------------------------------------------------------------------------

def audit_holographic_mandala_at_main() -> Dict:
    """Execute read-only checks on HolographicMandala to record actual ring behavior."""
    np.random.seed(0)
    hm_gc = HolographicMandala(golden_depth=4, sacred_geometry=8)
    hm_gc.encode_holographic(
        ProblemType.GRAPH_COLORING,
        {
            "num_nodes": 6,
            "num_colors": 3,
            "adjacency": [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0], [0, 3]],
        },
    )
    rings_report = []
    for r in hm_gc.rings:
        sc = r.projected_problem.get("_scale") if r.projected_problem else None
        rings_report.append({
            "depth": r.depth,
            "radius": round(r.radius, 6),
            "n_cells": len(r.cell_indices),
            "scale_factor": round(r.scale_factor, 6),
            "projected_scale": round(sc, 6) if sc is not None else None,
            "scale_lt_1_reachable": bool(sc is not None and sc < 1.0),
            "projected_keys": sorted(r.projected_problem.keys()) if r.projected_problem else [],
        })

    # Minimal smoke check on the first encoded branch to verify scale_factor >= 1.0 there too
    hm_smoke = HolographicMandala(golden_depth=4, sacred_geometry=8)
    hm_smoke.encode_holographic(ProblemType.FACTORIZATION, {"N": 15})
    smoke_scales = [
        {
            "depth": r.depth,
            "n_cells": len(r.cell_indices),
            "projected_scale": round(r.projected_problem.get("_scale", -1.0), 6),
            "takes_coarse_else_branch": bool(r.projected_problem.get("_scale", 1.0) < 1.0),
        }
        for r in hm_smoke.rings
    ]

    # Pure compute_total_energy() call mutates link.phase & correlation_history
    phases_before = [round(l.phase, 6) for l in hm_gc.entanglement_links]
    hist_lens_before = [len(l.correlation_history) for l in hm_gc.entanglement_links]
    _e1 = hm_gc.compute_total_energy()
    _e2 = hm_gc.compute_total_energy()
    phases_after = [round(l.phase, 6) for l in hm_gc.entanglement_links]
    hist_lens_after = [len(l.correlation_history) for l in hm_gc.entanglement_links]

    return {
        "graph_coloring_rings": rings_report,
        "first_branch_smoke_scales": smoke_scales,
        "all_rings_scale_ge_1": all(r["scale_factor"] >= 1.0 for r in rings_report),
        "ring_0_cell_count": rings_report[0]["n_cells"],
        "energy_call_mutates_entanglement_state": {
            "energy_call_1": round(_e1, 6),
            "energy_call_2": round(_e2, 6),
            "phases_changed_without_state_flip": phases_before != phases_after,
            "history_len_before": hist_lens_before[:4],
            "history_len_after_two_calls": hist_lens_after[:4],
        },
    }


# ---------------------------------------------------------------------------
# Part B: 3-scale physical octahedral orientation lattice (2x2 <-> 4x4 <-> 8x8)
# ---------------------------------------------------------------------------

@dataclass
class LatticeRegime:
    name: str
    description: str
    bulk_target: int          # state preferred by smooth bulk background field
    seam_target: int          # state preferred by thin sub-grid fault seams
    h_bulk: float             # per-site bulk field strength
    h_seam: float             # extra per-site seam pinning strength on thin cracks
    j_bond: float             # nearest-neighbor elastic/orientation bond coupling
    j_seam_bond: float        # enhanced bond coupling incident to seam sites
    j_quad: float             # long-range inter-quadrant coherence coupling (total per pair)
    seam_mask: np.ndarray     # 8x8 bool mask of thin sub-grid seam sites
    seed: int = 0
    noise_sigma: float = 0.08
    h_fine: np.ndarray = field(init=False)     # (8, 8, 8) true site field
    h_smooth: np.ndarray = field(init=False)   # (8, 8, 8) smooth bulk field (blind to thin seams)
    h_mid: np.ndarray = field(init=False)      # (4, 4, 8) intensive mid-scale field (per site)
    h_coarse: np.ndarray = field(init=False)   # (2, 2, 8) intensive coarse-scale field (per site, blind to thin seams)
    j_horiz: np.ndarray = field(init=False)    # (8, 7) horizontal bond couplings
    j_vert: np.ndarray = field(init=False)     # (7, 8) vertical bond couplings

    def __post_init__(self):
        rng = np.random.default_rng(self.seed)
        noise = rng.normal(0.0, self.noise_sigma, size=(8, 8, 8))

        self.h_smooth = np.zeros((8, 8, 8), dtype=np.float64)
        self.h_fine = np.zeros((8, 8, 8), dtype=np.float64)
        for r in range(8):
            for c in range(8):
                base = self.h_bulk * K_AXIAL[:, self.bulk_target] + noise[r, c]
                self.h_smooth[r, c] = base
                if self.seam_mask[r, c]:
                    self.h_fine[r, c] = base + self.h_seam * K_AXIAL[:, self.seam_target]
                else:
                    self.h_fine[r, c] = base

        # Mid scale (4x4): intensive mean over each 2x2 patch (smooth + 35% blurred seam signal)
        self.h_mid = np.zeros((4, 4, 8), dtype=np.float64)
        for R in range(4):
            for C in range(4):
                patch_smooth = self.h_smooth[2 * R : 2 * R + 2, 2 * C : 2 * C + 2].mean(axis=(0, 1))
                patch_seam_only = (
                    self.h_fine[2 * R : 2 * R + 2, 2 * C : 2 * C + 2]
                    - self.h_smooth[2 * R : 2 * R + 2, 2 * C : 2 * C + 2]
                ).mean(axis=(0, 1))
                self.h_mid[R, C] = patch_smooth + 0.35 * patch_seam_only

        # Coarse scale (2x2): intensive mean of smooth bulk field over each 4x4 quadrant,
        # completely blind to thin sub-grid seams
        self.h_coarse = np.zeros((2, 2, 8), dtype=np.float64)
        for Dr in range(2):
            for Dc in range(2):
                self.h_coarse[Dr, Dc] = self.h_smooth[
                    4 * Dr : 4 * Dr + 4, 4 * Dc : 4 * Dc + 4
                ].mean(axis=(0, 1))

        # Nearest-neighbor bond matrix (enhanced around seam lines)
        self.j_horiz = np.full((8, 7), self.j_bond, dtype=np.float64)
        self.j_vert = np.full((7, 8), self.j_bond, dtype=np.float64)
        for r in range(8):
            for c in range(7):
                if self.seam_mask[r, c] or self.seam_mask[r, c + 1]:
                    self.j_horiz[r, c] = self.j_seam_bond
        for r in range(7):
            for c in range(8):
                if self.seam_mask[r, c] or self.seam_mask[r + 1, c]:
                    self.j_vert[r, c] = self.j_seam_bond

    def energy_true(self, fine: np.ndarray) -> float:
        """Exact ground-truth physical energy of an 8x8 fine state (extensive over 64 sites)."""
        e_field = float(self.h_fine[np.arange(8)[:, None], np.arange(8)[None, :], fine].sum())
        e_h = float((self.j_horiz * K_AXIAL[fine[:, :-1], fine[:, 1:]]).sum())
        e_v = float((self.j_vert * K_AXIAL[fine[:-1, :], fine[1:, :]]).sum())
        e_quad = 0.0
        q00 = fine[0:4, 0:4]
        q01 = fine[0:4, 4:8]
        q10 = fine[4:8, 0:4]
        q11 = fine[4:8, 4:8]
        for qa, qb in ((q00, q01), (q10, q11), (q00, q10), (q01, q11)):
            e_quad += self.j_quad * float(K_AXIAL[qa, qb].mean())
        return e_field + e_h + e_v + e_quad

    def energy_coarse(
        self,
        coarse: np.ndarray,
        lean_from_mid: Optional[np.ndarray] = None,
        lambda_up: float = 0.0,
    ) -> float:
        """Intensive coarse 2x2 energy (per fine site, matching fine temperature scale)."""
        e = float(self.h_coarse[np.arange(2)[:, None], np.arange(2)[None, :], coarse].sum())
        j_quad_intensive = self.j_quad / 16.0
        e += j_quad_intensive * (
            K_AXIAL[coarse[0, 0], coarse[0, 1]]
            + K_AXIAL[coarse[1, 0], coarse[1, 1]]
            + K_AXIAL[coarse[0, 0], coarse[1, 0]]
            + K_AXIAL[coarse[0, 1], coarse[1, 1]]
        )
        if lean_from_mid is not None and lambda_up > 0.0:
            for Dr in range(2):
                for Dc in range(2):
                    child_block = lean_from_mid[2 * Dr : 2 * Dr + 2, 2 * Dc : 2 * Dc + 2]
                    e += lambda_up * float(K_AXIAL[coarse[Dr, Dc], child_block].mean())
        return float(e)

    def energy_mid(
        self,
        mid: np.ndarray,
        lean_from_coarse: Optional[np.ndarray] = None,
        lean_from_fine: Optional[np.ndarray] = None,
        lambda_down: float = 0.0,
        lambda_up: float = 0.0,
    ) -> float:
        """Intensive mid 4x4 patch energy (per fine site, matching fine temperature scale)."""
        e = float(self.h_mid[np.arange(4)[:, None], np.arange(4)[None, :], mid].sum())
        j_mid_intensive = self.j_bond * 0.5
        e += j_mid_intensive * float(K_AXIAL[mid[:, :-1], mid[:, 1:]].sum())
        e += j_mid_intensive * float(K_AXIAL[mid[:-1, :], mid[1:, :]].sum())
        if lean_from_coarse is not None and lambda_down > 0.0:
            parent_up = np.repeat(np.repeat(lean_from_coarse, 2, axis=0), 2, axis=1)
            e += lambda_down * float(K_AXIAL[mid, parent_up].sum())
        if lean_from_fine is not None and lambda_up > 0.0:
            for R in range(4):
                for C in range(4):
                    child_patch = lean_from_fine[2 * R : 2 * R + 2, 2 * C : 2 * C + 2]
                    e += lambda_up * float(K_AXIAL[mid[R, C], child_patch].mean())
        return float(e)

    def energy_fine_guided(
        self,
        fine: np.ndarray,
        lean_from_mid: Optional[np.ndarray] = None,
        lambda_down: float = 0.0,
    ) -> float:
        """True fine energy plus optional soft per-site energy lean from mid scale."""
        e = self.energy_true(fine)
        if lean_from_mid is not None and lambda_down > 0.0:
            parent_up = np.repeat(np.repeat(lean_from_mid, 2, axis=0), 2, axis=1)
            e += lambda_down * float(K_AXIAL[fine, parent_up].sum())
        return float(e)


def make_seam_mask() -> np.ndarray:
    """Thin 1-site-wide internal fault line inside each 4x4 quadrant (16/64 = 25% of sites)."""
    mask = np.zeros((8, 8), dtype=bool)
    mask[1, 0:4] = True
    mask[2, 4:8] = True
    mask[5, 0:4] = True
    mask[6, 4:8] = True
    return mask


def build_regime(regime_name: str, seed: int) -> LatticeRegime:
    seam = make_seam_mask()
    if regime_name == "fine_seam_constrained":
        # Smooth bulk prefers state 0 (+x) weakly (0.55/site -> 35.2 total),
        # while thin sub-grid seams prefer state 2 (+y) strongly (3.80 on 16 sites -> 60.8 total).
        # True global ground state is uniform state 2 (~35.2) beating uniform state 0 (~60.8).
        return LatticeRegime(
            name="fine_seam_constrained",
            description=(
                "Thin internal fault seams invisible to smooth coarse model dominate the true "
                "global ground state (uniform +y beats uniform +x)."
            ),
            bulk_target=0,
            seam_target=2,
            h_bulk=0.55,
            h_seam=3.80,
            j_bond=1.40,
            j_seam_bond=2.60,
            j_quad=18.0,
            seam_mask=seam,
            seed=seed,
        )
    elif regime_name == "deceptive_fine_traps":
        # Pre-registered harm control: smooth global bulk prefers state 0 (+x) strongly
        # (1.15/site -> 73.6 total), while thin local traps prefer state 2 (+y)
        # (2.10 on 16 sites -> 33.6 total). True global ground state is uniform state 0 (~33.6).
        return LatticeRegime(
            name="deceptive_fine_traps",
            description=(
                "Pre-registered harm control: thin local traps favor +y while true global "
                "ground state is uniform +x. Tests whether fine-to-coarse hand-off can hurt."
            ),
            bulk_target=0,
            seam_target=2,
            h_bulk=1.15,
            h_seam=2.10,
            j_bond=0.85,
            j_seam_bond=1.40,
            j_quad=18.0,
            seam_mask=seam,
            seed=seed,
        )
    else:
        raise ValueError(f"Unknown regime: {regime_name}")


# ---------------------------------------------------------------------------
# Controlled annealing helpers (exact proposal-budget accounting)
# ---------------------------------------------------------------------------

def _anneal_grid(
    grid: np.ndarray,
    energy_fn,
    n_proposals: int,
    t_start: float,
    t_end: float,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, float, int]:
    """Run Metropolis annealing on a 2-D discrete octahedral grid."""
    state = grid.copy()
    h, w = state.shape
    e_cur = energy_fn(state)
    accepted = 0
    for step in range(n_proposals):
        frac = step / max(n_proposals - 1, 1)
        temp = t_start * (t_end / max(t_start, 1e-12)) ** frac
        r = int(rng.integers(0, h))
        c = int(rng.integers(0, w))
        old_s = int(state[r, c])
        new_s = (old_s + int(rng.integers(1, 8))) % 8
        state[r, c] = new_s
        e_new = energy_fn(state)
        de = e_new - e_cur
        if de < 0.0 or rng.random() < math.exp(max(-500.0, -de / max(temp, 1e-12))):
            e_cur = e_new
            accepted += 1
        else:
            state[r, c] = old_s
    return state, float(e_cur), accepted


def _downsample_mode(child: np.ndarray) -> np.ndarray:
    """2x2 block majority vote from child grid to parent grid."""
    ph, pw = child.shape[0] // 2, child.shape[1] // 2
    parent = np.zeros((ph, pw), dtype=np.int64)
    for r in range(ph):
        for c in range(pw):
            block = child[2 * r : 2 * r + 2, 2 * c : 2 * c + 2].ravel()
            vals, counts = np.unique(block, return_counts=True)
            parent[r, c] = int(vals[int(np.argmax(counts))])
    return parent


def _upsample_copy(parent: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(parent, 2, axis=0), 2, axis=1).copy()


def _zoom_diff_summary(
    regime: LatticeRegime,
    coarse: np.ndarray,
    mid: np.ndarray,
    fine: np.ndarray,
) -> Dict:
    """Record what coarse saw that fine missed and what fine saw that coarse missed (OWED gap #2)."""
    coarse_up = np.repeat(np.repeat(coarse, 4, axis=0), 4, axis=1)
    cross_disagree = K_AXIAL[fine, coarse_up]
    seam_disagree = float(cross_disagree[regime.seam_mask].mean())
    bulk_disagree = float(cross_disagree[~regime.seam_mask].mean())

    q00, q01, q10, q11 = fine[0:4, 0:4], fine[0:4, 4:8], fine[4:8, 0:4], fine[4:8, 4:8]
    fine_quad_mismatch = float(
        sum(
            K_AXIAL[qa, qb].mean()
            for qa, qb in ((q00, q01), (q10, q11), (q00, q10), (q01, q11))
        )
        / 4.0
    )
    coarse_quad_mismatch = float(
        (
            K_AXIAL[coarse[0, 0], coarse[0, 1]]
            + K_AXIAL[coarse[1, 0], coarse[1, 1]]
            + K_AXIAL[coarse[0, 0], coarse[1, 0]]
            + K_AXIAL[coarse[0, 1], coarse[1, 1]]
        )
        / 4.0
    )
    e_true_if_coarse_obeyed = regime.energy_true(coarse_up)
    e_true_actual = regime.energy_true(fine)

    return {
        "e_true_actual": round(e_true_actual, 4),
        "e_true_if_coarse_obeyed": round(e_true_if_coarse_obeyed, 4),
        "fine_gain_over_coarse_projection": round(e_true_if_coarse_obeyed - e_true_actual, 4),
        "coarse_quad_mismatch": round(coarse_quad_mismatch, 4),
        "fine_quad_mismatch": round(fine_quad_mismatch, 4),
        "seam_site_disagreement_with_coarse": round(seam_disagree, 4),
        "bulk_site_disagreement_with_coarse": round(bulk_disagree, 4),
        "what_coarse_saw_fine_missed": (
            f"global quadrant alignment (coarse mismatch={coarse_quad_mismatch:.3f} vs "
            f"fine mismatch={fine_quad_mismatch:.3f})"
        ),
        "what_fine_saw_coarse_missed": (
            f"thin seam sites diverged from coarse by {seam_disagree:.3f} "
            f"(bulk divergence={bulk_disagree:.3f}); coarse projection costs "
            f"{e_true_if_coarse_obeyed - e_true_actual:+.2f} relative to fine"
        ),
    }


def run_arm(
    regime: LatticeRegime,
    arm: str,
    seed: int,
    total_proposals: int = 6000,
    num_sweeps: int = 4,
) -> Dict:
    """
    Run one controlled arm with exact total proposal budget = total_proposals.

    For deceptive_fine_traps, initial fine states on seam sites start pinned at the
    local trap state (and their 2x2 neighborhood is biased toward the trap) while
    giving every arm the exact same starting grid per seed.
    """
    rng = np.random.default_rng(seed + 10000)
    init_fine = rng.integers(0, 8, size=(8, 8))
    if regime.name == "deceptive_fine_traps":
        # Start near a misleading fine local trap so upward hand-off harm is genuinely tested
        init_fine[:, :] = regime.seam_target
        # Flip 25% of bulk sites randomly so initial condition is partially disordered
        bulk_idx = np.argwhere(~regime.seam_mask)
        chosen = rng.choice(len(bulk_idx), size=16, replace=False)
        for idx in chosen:
            rr, cc = bulk_idx[idx]
            init_fine[rr, cc] = int(rng.integers(0, 8))

    init_mid = _downsample_mode(init_fine)
    init_coarse = _downsample_mode(init_mid)

    fine = init_fine.copy()
    mid = init_mid.copy()
    coarse = init_coarse.copy()

    proposals_used = 0
    sweep_logs: List[Dict] = []

    if arm == "arm_A_flat_fine":
        fine, _e_final, acc = _anneal_grid(
            fine, regime.energy_true, total_proposals, t_start=3.0, t_end=0.05, rng=rng
        )
        proposals_used = total_proposals
        mid = _downsample_mode(fine)
        coarse = _downsample_mode(mid)
        sweep_logs.append({
            "sweep": 0,
            "direction": "flat_fine",
            "proposals": total_proposals,
            "accepted": acc,
            "zoom_diff": _zoom_diff_summary(regime, coarse, mid, fine),
        })
    else:
        # 6000 / 4 sweeps = 1500 proposals per sweep: coarse=100, mid=300, fine=1100
        budget_coarse = 100
        budget_mid = 300
        budget_fine = (total_proposals // num_sweeps) - budget_coarse - budget_mid
        assert (budget_coarse + budget_mid + budget_fine) * num_sweeps == total_proposals

        for sw in range(num_sweeps):
            direction = "outward" if sw % 2 == 0 else "inward"
            e_before_sweep = regime.energy_true(fine)

            if arm in ("arm_B_oneway_wipe_reheat", "arm_C_bidir_wipe_reheat"):
                t_start_sw = 3.0
                t_end_sw = 0.08
            elif arm in ("arm_D_bidir_lean_cool", "arm_E_bidir_overlean_cool"):
                t_start_sw = 3.0 * (0.55 ** sw)
                t_end_sw = max(0.03, 0.10 * (0.65 ** sw))
            else:
                raise ValueError(f"Unknown arm: {arm}")

            if direction == "outward":
                if arm in ("arm_B_oneway_wipe_reheat", "arm_C_bidir_wipe_reheat"):
                    coarse, _, _ = _anneal_grid(
                        coarse, regime.energy_coarse, budget_coarse, t_start_sw, t_end_sw, rng
                    )
                    mid = _upsample_copy(coarse)
                    mid, _, _ = _anneal_grid(
                        mid, regime.energy_mid, budget_mid, t_start_sw, t_end_sw, rng
                    )
                    fine = _upsample_copy(mid)
                    fine, _, _ = _anneal_grid(
                        fine, regime.energy_true, budget_fine, t_start_sw, t_end_sw, rng
                    )
                elif arm in ("arm_D_bidir_lean_cool", "arm_E_bidir_overlean_cool"):
                    lam_up_c = 0.0 if sw == 0 else (0.85 if arm == "arm_D_bidir_lean_cool" else 2.50)
                    lam_down_m = 0.70 if sw == 0 else 0.50
                    lam_down_f = 0.65 if sw == 0 else 0.40
                    coarse, _, _ = _anneal_grid(
                        coarse,
                        lambda g: regime.energy_coarse(g, lean_from_mid=mid, lambda_up=lam_up_c),
                        budget_coarse,
                        t_start_sw,
                        t_end_sw,
                        rng,
                    )
                    mid, _, _ = _anneal_grid(
                        mid,
                        lambda g: regime.energy_mid(
                            g, lean_from_coarse=coarse, lambda_down=lam_down_m
                        ),
                        budget_mid,
                        t_start_sw,
                        t_end_sw,
                        rng,
                    )
                    fine, _, _ = _anneal_grid(
                        fine,
                        lambda g: regime.energy_fine_guided(
                            g, lean_from_mid=mid, lambda_down=lam_down_f
                        ),
                        budget_fine,
                        t_start_sw,
                        t_end_sw,
                        rng,
                    )
            else:
                # Inward sweep: fine -> mid -> coarse
                if arm == "arm_B_oneway_wipe_reheat":
                    fine, _, _ = _anneal_grid(
                        fine, regime.energy_true, budget_fine, t_start_sw, t_end_sw, rng
                    )
                    mid, _, _ = _anneal_grid(
                        mid, regime.energy_mid, budget_mid, t_start_sw, t_end_sw, rng
                    )
                    coarse, _, _ = _anneal_grid(
                        coarse, regime.energy_coarse, budget_coarse, t_start_sw, t_end_sw, rng
                    )
                elif arm == "arm_C_bidir_wipe_reheat":
                    fine, _, _ = _anneal_grid(
                        fine, regime.energy_true, budget_fine, t_start_sw, t_end_sw, rng
                    )
                    mid = _downsample_mode(fine)
                    mid, _, _ = _anneal_grid(
                        mid, regime.energy_mid, budget_mid, t_start_sw, t_end_sw, rng
                    )
                    coarse = _downsample_mode(mid)
                    coarse, _, _ = _anneal_grid(
                        coarse, regime.energy_coarse, budget_coarse, t_start_sw, t_end_sw, rng
                    )
                elif arm in ("arm_D_bidir_lean_cool", "arm_E_bidir_overlean_cool"):
                    lam_up_m = 0.90 if arm == "arm_D_bidir_lean_cool" else 2.50
                    lam_up_c = 0.85 if arm == "arm_D_bidir_lean_cool" else 2.50
                    fine, _, _ = _anneal_grid(
                        fine, regime.energy_true, budget_fine, t_start_sw, t_end_sw, rng
                    )
                    mid, _, _ = _anneal_grid(
                        mid,
                        lambda g: regime.energy_mid(g, lean_from_fine=fine, lambda_up=lam_up_m),
                        budget_mid,
                        t_start_sw,
                        t_end_sw,
                        rng,
                    )
                    coarse, _, _ = _anneal_grid(
                        coarse,
                        lambda g: regime.energy_coarse(g, lean_from_mid=mid, lambda_up=lam_up_c),
                        budget_coarse,
                        t_start_sw,
                        t_end_sw,
                        rng,
                    )

            proposals_used += budget_coarse + budget_mid + budget_fine
            e_after_sweep = regime.energy_true(fine)
            sweep_logs.append({
                "sweep": sw,
                "direction": direction,
                "t_start": round(t_start_sw, 4),
                "t_end": round(t_end_sw, 4),
                "e_true_before": round(e_before_sweep, 4),
                "e_true_after": round(e_after_sweep, 4),
                "delta_e_true": round(e_after_sweep - e_before_sweep, 4),
                "zoom_diff": _zoom_diff_summary(regime, coarse, mid, fine),
            })

    e_uniform_bulk = regime.energy_true(np.full((8, 8), regime.bulk_target, dtype=np.int64))
    e_uniform_seam = regime.energy_true(np.full((8, 8), regime.seam_target, dtype=np.int64))
    e_true_final = regime.energy_true(fine)

    return {
        "arm": arm,
        "seed": seed,
        "proposals_used": proposals_used,
        "e_true_final": round(e_true_final, 4),
        "e_uniform_bulk": round(e_uniform_bulk, 4),
        "e_uniform_seam": round(e_uniform_seam, 4),
        "gap_to_best_uniform": round(e_true_final - min(e_uniform_bulk, e_uniform_seam), 4),
        "coarse_final": coarse.tolist(),
        "mid_final": mid.tolist(),
        "fine_final": fine.tolist(),
        "sweep_logs": sweep_logs,
    }


# ---------------------------------------------------------------------------
# Part C: ZoomReader (OWED gaps #3 and #4 — web / shape / line / angle + lateral turn)
# ---------------------------------------------------------------------------

class ZoomReader:
    """
    Readable interface over one physical multi-scale object.

    Supports radial zoom (web <-> shape <-> line <-> angle) AND lateral turns onto
    three distinct physical sides at the same zoom:
      - "orientation": octahedral state axis from atlas/shapes.json
      - "seam_stress": local bond strain across incident links
      - "scale_tension": disagreement between fine site and its parent coarse/mid zooms
    """

    SIDES = ("orientation", "seam_stress", "scale_tension")

    def __init__(
        self,
        regime: LatticeRegime,
        coarse: np.ndarray,
        mid: np.ndarray,
        fine: np.ndarray,
        octa_states: Optional[List[Dict]] = None,
    ):
        self.regime = regime
        self.coarse = coarse
        self.mid = mid
        self.fine = fine
        self.octa_states = octa_states or load_octahedral_states()

    def _label(self, state_id: int) -> str:
        return self.octa_states[int(state_id)]["label"]

    def _site_bond_stress(self, r: int, c: int) -> float:
        s = int(self.fine[r, c])
        stress = 0.0
        if c > 0:
            stress += float(self.regime.j_horiz[r, c - 1] * K_AXIAL[s, self.fine[r, c - 1]])
        if c < 7:
            stress += float(self.regime.j_horiz[r, c] * K_AXIAL[s, self.fine[r, c + 1]])
        if r > 0:
            stress += float(self.regime.j_vert[r - 1, c] * K_AXIAL[s, self.fine[r - 1, c]])
        if r < 7:
            stress += float(self.regime.j_vert[r, c] * K_AXIAL[s, self.fine[r + 1, c]])
        return round(stress, 4)

    def read_web(self, side: str = "orientation") -> Dict:
        if side not in self.SIDES:
            raise ValueError(f"Unknown side {side!r}; choose from {self.SIDES}")
        edges = []
        pairs = [((0, 0), (0, 1)), ((1, 0), (1, 1)), ((0, 0), (1, 0)), ((0, 1), (1, 1))]
        for a, b in pairs:
            sa, sb = int(self.coarse[a]), int(self.coarse[b])
            edges.append({
                "domains": [list(a), list(b)],
                "coupling_cost": round(float(self.regime.j_quad * K_AXIAL[sa, sb]), 4),
                "aligned": bool(K_AXIAL[sa, sb] < 1e-9),
            })
        nodes = {}
        for Dr in range(2):
            for Dc in range(2):
                q_fine = self.fine[4 * Dr : 4 * Dr + 4, 4 * Dc : 4 * Dc + 4]
                if side == "orientation":
                    val = self._label(int(self.coarse[Dr, Dc]))
                elif side == "seam_stress":
                    stresses = [
                        self._site_bond_stress(4 * Dr + dr, 4 * Dc + dc)
                        for dr in range(4)
                        for dc in range(4)
                    ]
                    val = round(float(np.mean(stresses)), 4)
                else:
                    val = round(float(K_AXIAL[q_fine, self.coarse[Dr, Dc]].mean()), 4)
                nodes[f"Q({Dr},{Dc})"] = val
        return {
            "zoom": "web",
            "side": side,
            "sees": "inter-domain relational graph and which quadrants align or conflict",
            "blind_to": "how any individual fine joint or seam bond is made",
            "nodes": nodes,
            "edges": edges,
        }

    def read_shape(self, side: str = "orientation") -> Dict:
        if side not in self.SIDES:
            raise ValueError(f"Unknown side {side!r}; choose from {self.SIDES}")
        diff = _zoom_diff_summary(self.regime, self.coarse, self.mid, self.fine)
        if side == "orientation":
            vals, counts = np.unique(self.fine, return_counts=True)
            dom = int(vals[int(np.argmax(counts))])
            reading = {
                "dominant_state": dom,
                "dominant_label": self._label(dom),
                "dominant_fraction": round(float(counts.max() / 64.0), 4),
            }
        elif side == "seam_stress":
            all_stress = [self._site_bond_stress(r, c) for r in range(8) for c in range(8)]
            reading = {
                "mean_site_stress": round(float(np.mean(all_stress)), 4),
                "max_site_stress": round(float(np.max(all_stress)), 4),
                "stressed_sites_gt_0": int(sum(1 for x in all_stress if x > 1e-6)),
            }
        else:
            reading = {
                "seam_site_disagreement_with_coarse": diff["seam_site_disagreement_with_coarse"],
                "bulk_site_disagreement_with_coarse": diff["bulk_site_disagreement_with_coarse"],
                "fine_gain_over_coarse_projection": diff["fine_gain_over_coarse_projection"],
            }
        return {
            "zoom": "shape",
            "side": side,
            "sees": "the whole object at once (global energy and dominant structure)",
            "blind_to": "which specific path or joint carries local strain",
            "e_true": diff["e_true_actual"],
            "reading": reading,
        }

    def read_line(self, row: int = 1, side: str = "orientation") -> Dict:
        if side not in self.SIDES:
            raise ValueError(f"Unknown side {side!r}; choose from {self.SIDES}")
        steps = []
        for c in range(8):
            s = int(self.fine[row, c])
            if side == "orientation":
                val = self._label(s)
            elif side == "seam_stress":
                val = self._site_bond_stress(row, c)
            else:
                val = round(float(K_AXIAL[s, self.coarse[row // 4, c // 4]]), 4)
            steps.append({
                "site": [row, c],
                "on_seam": bool(self.regime.seam_mask[row, c]),
                "value": val,
            })
        return {
            "zoom": "line",
            "side": side,
            "row": row,
            "sees": "one ordered run across the lattice, including seam crossings",
            "blind_to": "rows and columns off this run",
            "steps": steps,
        }

    def read_angle(self, r: int, c: int, side: str = "orientation") -> Dict:
        if side not in self.SIDES:
            raise ValueError(f"Unknown side {side!r}; choose from {self.SIDES}")
        s = int(self.fine[r, c])
        m = int(self.mid[r // 2, c // 2])
        q = int(self.coarse[r // 4, c // 4])
        if side == "orientation":
            reading = {
                "state": s,
                "label": self._label(s),
                "unit_vector": self.octa_states[s]["unit_vector"],
            }
        elif side == "seam_stress":
            reading = {
                "incident_bond_stress": self._site_bond_stress(r, c),
                "on_thin_seam": bool(self.regime.seam_mask[r, c]),
            }
        else:
            reading = {
                "fine_state": self._label(s),
                "parent_mid_state": self._label(m),
                "parent_coarse_state": self._label(q),
                "disagreement_with_mid": round(float(K_AXIAL[s, m]), 4),
                "disagreement_with_coarse": round(float(K_AXIAL[s, q]), 4),
            }
        return {
            "zoom": "angle",
            "side": side,
            "site": [r, c],
            "sees": f"one joint ({r},{c}) from the {side} side",
            "blind_to": "other sides at this joint and the rest of the lattice",
            "reading": reading,
        }


# ---------------------------------------------------------------------------
# Full benchmark driver
# ---------------------------------------------------------------------------

def run_full_experiment(n_seeds: int = 20, total_proposals: int = 6000) -> Dict:
    audit = audit_holographic_mandala_at_main()
    arms = [
        "arm_A_flat_fine",
        "arm_B_oneway_wipe_reheat",
        "arm_C_bidir_wipe_reheat",
        "arm_D_bidir_lean_cool",
        "arm_E_bidir_overlean_cool",
    ]
    regimes_out = {}
    sample_reader_trace = None

    for regime_name in ("fine_seam_constrained", "deceptive_fine_traps"):
        arm_runs: Dict[str, List[Dict]] = {a: [] for a in arms}
        for seed in range(n_seeds):
            regime = build_regime(regime_name, seed=seed)
            for arm in arms:
                res = run_arm(regime, arm=arm, seed=seed, total_proposals=total_proposals)
                arm_runs[arm].append(res)

            if regime_name == "fine_seam_constrained" and seed == 0:
                res_b = arm_runs["arm_B_oneway_wipe_reheat"][0]
                res_d = arm_runs["arm_D_bidir_lean_cool"][0]
                reader_b = ZoomReader(
                    regime,
                    np.array(res_b["coarse_final"]),
                    np.array(res_b["mid_final"]),
                    np.array(res_b["fine_final"]),
                )
                reader_d = ZoomReader(
                    regime,
                    np.array(res_d["coarse_final"]),
                    np.array(res_d["mid_final"]),
                    np.array(res_d["fine_final"]),
                )
                sample_reader_trace = {
                    "regime": regime_name,
                    "seed": 0,
                    "oneway_B_vs_bidir_D_pass": {
                        "step_1_in_angle_orientation_B": reader_b.read_angle(1, 1, side="orientation"),
                        "step_2_turn_side_scale_tension_B": reader_b.read_angle(1, 1, side="scale_tension"),
                        "step_3_out_web_orientation_B": reader_b.read_web(side="orientation"),
                        "step_4_out_web_orientation_D": reader_d.read_web(side="orientation"),
                        "step_5_in_line_seam_stress_B": reader_b.read_line(row=1, side="seam_stress"),
                        "step_6_in_line_seam_stress_D": reader_d.read_line(row=1, side="seam_stress"),
                        "step_7_shape_scale_tension_D": reader_d.read_shape(side="scale_tension"),
                    },
                }

        summary = {}
        for arm in arms:
            energies = [r["e_true_final"] for r in arm_runs[arm]]
            gaps = [r["gap_to_best_uniform"] for r in arm_runs[arm]]
            summary[arm] = {
                "n_seeds": n_seeds,
                "mean_e_true": round(float(np.mean(energies)), 4),
                "sd_e_true": round(float(np.std(energies, ddof=1)), 4),
                "median_e_true": round(float(np.median(energies)), 4),
                "min_e_true": round(float(np.min(energies)), 4),
                "max_e_true": round(float(np.max(energies)), 4),
                "mean_gap_to_best_uniform": round(float(np.mean(gaps)), 4),
                "seeds_within_1_of_best_uniform": int(sum(1 for g in gaps if g <= 1.0)),
            }

        def paired(a_key: str, b_key: str) -> Dict:
            diffs = [
                arm_runs[a_key][i]["e_true_final"] - arm_runs[b_key][i]["e_true_final"]
                for i in range(n_seeds)
            ]
            return {
                "comparison": f"{a_key} minus {b_key} (negative means {a_key} lower energy)",
                "mean_diff": round(float(np.mean(diffs)), 4),
                "sd_diff": round(float(np.std(diffs, ddof=1)), 4),
                "a_better_count": int(sum(1 for d in diffs if d < -1e-6)),
                "b_better_count": int(sum(1 for d in diffs if d > 1e-6)),
                "tie_count": int(sum(1 for d in diffs if abs(d) <= 1e-6)),
            }

        compact_seeds = {}
        for arm in arms:
            compact_seeds[arm] = []
            for r in arm_runs[arm]:
                rec = {
                    "seed": r["seed"],
                    "e_true_final": r["e_true_final"],
                    "gap_to_best_uniform": r["gap_to_best_uniform"],
                    "proposals_used": r["proposals_used"],
                }
                if r["seed"] == 0:
                    rec["sweep_logs"] = r["sweep_logs"]
                compact_seeds[arm].append(rec)

        regimes_out[regime_name] = {
            "description": build_regime(regime_name, seed=0).description,
            "summary_by_arm": summary,
            "paired_comparisons": {
                "D_vs_B": paired("arm_D_bidir_lean_cool", "arm_B_oneway_wipe_reheat"),
                "D_vs_A": paired("arm_D_bidir_lean_cool", "arm_A_flat_fine"),
                "E_vs_D": paired("arm_E_bidir_overlean_cool", "arm_D_bidir_lean_cool"),
                "E_vs_B": paired("arm_E_bidir_overlean_cool", "arm_B_oneway_wipe_reheat"),
                "C_vs_B": paired("arm_C_bidir_wipe_reheat", "arm_B_oneway_wipe_reheat"),
                "B_vs_A": paired("arm_B_oneway_wipe_reheat", "arm_A_flat_fine"),
            },
            "per_seed": compact_seeds,
        }

    return {
        "schema": "mandala-computing/zoom-multiscale-control@1.0",
        "based_on_main_sha": "25ee41e29a9f59e99357591fe11b979bc36eefcf",
        "total_proposals_per_run": total_proposals,
        "n_seeds_per_regime": n_seeds,
        "holographic_mandala_main_audit": audit,
        "regimes": regimes_out,
        "sample_zoom_reader_trace": sample_reader_trace,
    }


def main():
    results = run_full_experiment(n_seeds=20, total_proposals=6000)
    out_path = Path(__file__).resolve().parent / "zoom_multiscale_control_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    print("Saved:", out_path)
    print("\n=== MAIN AUDIT (25ee41e2) ===")
    aud = results["holographic_mandala_main_audit"]
    print("all_rings_scale_ge_1:", aud["all_rings_scale_ge_1"])
    print("ring_0_cell_count:", aud["ring_0_cell_count"])
    print("energy_call_mutates_entanglement_state:", aud["energy_call_mutates_entanglement_state"])

    for rname, rdata in results["regimes"].items():
        print(f"\n=== REGIME: {rname} ===")
        for arm, s in rdata["summary_by_arm"].items():
            print(
                f"  {arm:28s} mean={s['mean_e_true']:7.3f} sd={s['sd_e_true']:6.3f} "
                f"gap={s['mean_gap_to_best_uniform']:6.3f} near_opt={s['seeds_within_1_of_best_uniform']}/{s['n_seeds']}"
            )
        for cname, p in rdata["paired_comparisons"].items():
            print(
                f"  paired {cname:7s}: mean_diff={p['mean_diff']:+7.3f} "
                f"(a_better={p['a_better_count']}, b_better={p['b_better_count']}, tie={p['tie_count']})"
            )


if __name__ == "__main__":
    main()
