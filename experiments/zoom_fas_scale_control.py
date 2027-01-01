"""
Multi-scale zoom improvements benchmark (Improvements #1, #2, and #3).

Tests three structural questions on a paired-seed 3-scale octahedral lattice
(coupling K(a, b) = sin(|a - b| * pi / 4)^2) across sizes 8x8, 16x16, and 32x32
at a fixed per-site evaluation budget (96 proposals per fine site):

  1. FAS learned energy residual (coarse learns fine-minus-coarse seam defect
     tau_B(s) handed up from fine, charged honestly against the same budget).
  2. Size crossover (8x8 = 64, 16x16 = 256, 32x32 = 1024 sites) at fixed
     per-site budget: where multi-scale zoom overtakes flat single-scale annealing.
  3. Active lateral-turn proposals (turning laterally onto seam_stress and
     scale_tension via micro-epoch frozen weights, preserving exact detailed
     balance within each micro-epoch at the exact same proposal budget).

Six arms on paired seeds across two regimes (fine_seam_constrained and
deceptive_fine_traps):
  - arm_A_flat:            flat single-scale annealing (uniform proposals)
  - arm_B_legacy_wipe:     one-way coarse -> fine state overwrite + hot reheat
  - arm_D_bidir_lean:      bidirectional soft lean + decaying sweep T_start
  - arm_E_fas_residual:    arm_D + FAS learned coarse energy residual
  - arm_F_lateral_only:    flat single-scale annealing + active lateral-turn
  - arm_G_zoom_fas_lateral: arm_E + active lateral-turn onto seam_stress + scale_tension

Scope note: results measure what these six solver arms do on this synthetic
lattice benchmark; they do not establish a ceiling on multi-scale reasoning.
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


# Precomputed 8-fold octahedral axial coupling table: K[a][b] = sin(|a - b| * pi / 4)^2
K_LUT: Tuple[Tuple[float, ...], ...] = tuple(
    tuple(math.sin(abs(a - b) * math.pi / 4.0) ** 2 for b in range(8))
    for a in range(8)
)


@dataclass
class LatticeInstance:
    L: int
    regime: str
    seed: int
    N: int
    M_mid: int
    M_coarse: int
    # Fine adjacency: nbrs[i] = list of (j, weight, is_anti)
    nbrs: List[List[Tuple[int, float, bool]]]
    # Unique fine edges for exact total energy: (i, j, weight, is_anti)
    edges: List[Tuple[int, int, float, bool]]
    # On-site fine field: h_fine[i][s] for s in 0..7
    h_fine: List[List[float]]
    # Hierarchy maps
    mid_of: List[int]
    coarse_of: List[int]
    mid_members: List[List[int]]
    coarse_members: List[List[int]]
    coarse_of_mid: List[int]
    # Naive coarse model (before FAS residual)
    coarse_nbrs: List[List[Tuple[int, float, bool]]]
    coarse_edges: List[Tuple[int, int, float, bool]]
    h_coarse_naive: List[List[float]]
    # Mid model (derived from fine sums; blind to coarse-seam twists in naive mode)
    mid_nbrs: List[List[Tuple[int, float, bool]]]
    mid_edges: List[Tuple[int, int, float, bool]]
    h_mid_naive: List[List[float]]
    # Fine seam edges incident to each coarse block B: (fine_i_in_B, fine_j_outside_B, w, is_anti)
    coarse_seam_edges: List[List[Tuple[int, int, float, bool]]]
    # Analytical reference optimum (or best-known structured reference)
    reference_energy: float
    reference_state: List[int]


def build_instance(L: int, regime: str, seed: int) -> LatticeInstance:
    """Build deterministic 3-scale LxL octahedral torus lattice instance."""
    assert L % 4 == 0 and L >= 8
    rng = random.Random(seed * 10007 + L * 97 + (1 if regime == "fine_seam_constrained" else 2))

    N = L * L
    Lm = L // 2
    Lc = L // 4
    M_mid = Lm * Lm
    M_coarse = Lc * Lc

    mid_of = [0] * N
    coarse_of = [0] * N
    mid_members: List[List[int]] = [[] for _ in range(M_mid)]
    coarse_members: List[List[int]] = [[] for _ in range(M_coarse)]

    for r in range(L):
        for c in range(L):
            i = r * L + c
            mi = (r // 2) * Lm + (c // 2)
            ci = (r // 4) * Lc + (c // 4)
            mid_of[i] = mi
            coarse_of[i] = ci
            mid_members[mi].append(i)
            coarse_members[ci].append(i)

    coarse_of_mid = [((mi // Lm) // 2) * Lc + ((mi % Lm) // 2) for mi in range(M_mid)]

    nbrs: List[List[Tuple[int, float, bool]]] = [[] for _ in range(N)]
    edges: List[Tuple[int, int, float, bool]] = []
    coarse_seam_edges: List[List[Tuple[int, int, float, bool]]] = [[] for _ in range(M_coarse)]

    h_fine: List[List[float]] = [[0.0] * 8 for _ in range(N)]
    h_coarse_naive: List[List[float]] = [[0.0] * 8 for _ in range(M_coarse)]
    h_mid_naive: List[List[float]] = [[0.0] * 8 for _ in range(M_mid)]

    if regime == "fine_seam_constrained":
        J_intra = 1.6
        J_seam = 2.6
        bias_w = 0.12

        # On-site field weakly favors state 0 everywhere (with small deterministic site noise)
        for i in range(N):
            jitter = rng.uniform(-0.02, 0.02)
            for s in range(8):
                h_fine[i][s] = (bias_w + jitter) * K_LUT[s][0]

        # Fine bonds: ferromagnetic inside 4x4 macro-blocks, anti-aligned (twisted) across macro seams
        for r in range(L):
            for c in range(L):
                i = r * L + c
                for dr, dc in ((0, 1), (1, 0)):
                    j = ((r + dr) % L) * L + ((c + dc) % L)
                    same_coarse = (coarse_of[i] == coarse_of[j])
                    if same_coarse:
                        w, anti = J_intra, False
                    else:
                        w, anti = J_seam, True
                        coarse_seam_edges[coarse_of[i]].append((i, j, w, anti))
                        coarse_seam_edges[coarse_of[j]].append((j, i, w, anti))
                    edges.append((i, j, w, anti))
                    nbrs[i].append((j, w, anti))
                    nbrs[j].append((i, w, anti))

        # Naive coarse model averages on-site field and assumes standard ferromagnetic block coupling
        # (blind to the fine twisted seam between 4x4 blocks!).
        for b in range(M_coarse):
            for i in coarse_members[b]:
                for s in range(8):
                    h_coarse_naive[b][s] += h_fine[i][s]
        for mi in range(M_mid):
            for i in mid_members[mi]:
                for s in range(8):
                    h_mid_naive[mi][s] += h_fine[i][s]

        coarse_nbrs: List[List[Tuple[int, float, bool]]] = [[] for _ in range(M_coarse)]
        coarse_edges: List[Tuple[int, int, float, bool]] = []
        for br in range(Lc):
            for bc in range(Lc):
                b = br * Lc + bc
                for dr, dc in ((0, 1), (1, 0)):
                    b2 = ((br + dr) % Lc) * Lc + ((bc + dc) % Lc)
                    # Naive coarse assumes positive ferromagnetic coupling across macro-blocks
                    w_c = 4.0 * 0.5
                    coarse_edges.append((b, b2, w_c, False))
                    coarse_nbrs[b].append((b2, w_c, False))
                    coarse_nbrs[b2].append((b, w_c, False))

        mid_nbrs: List[List[Tuple[int, float, bool]]] = [[] for _ in range(M_mid)]
        mid_edges: List[Tuple[int, int, float, bool]] = []
        for mr in range(Lm):
            for mc in range(Lm):
                m = mr * Lm + mc
                for dr, dc in ((0, 1), (1, 0)):
                    m2 = ((mr + dr) % Lm) * Lm + ((mc + dc) % Lm)
                    same_c = (coarse_of_mid[m] == coarse_of_mid[m2])
                    # Mid sees true intra-block ferro and half-strength naive ferro across seams
                    w_m = 2.0 * J_intra if same_c else 2.0 * 0.5
                    mid_edges.append((m, m2, w_m, False))
                    mid_nbrs[m].append((m2, w_m, False))
                    mid_nbrs[m2].append((m, w_m, False))

        # Exact analytical checkerboard reference: even macro-blocks -> 0, odd -> 2
        ref_state = [0] * N
        for i in range(N):
            b = coarse_of[i]
            br, bc = divmod(b, Lc)
            ref_state[i] = 0 if (br + bc) % 2 == 0 else 2

    elif regime == "deceptive_fine_traps":
        J_intra = 1.5
        J_seam = 1.6
        global_w = 0.30
        decoy_w = 0.85

        # Assign each 4x4 coarse block a local decoy phase from {1, 2, 3} (distinct mod-4 axial classes)
        block_trap = [rng.choice((1, 2, 3)) for _ in range(M_coarse)]

        # Within each 4x4 block, 8 cells carry the decoy well (the 2x2 interior + 4 alternating border cells)
        for r in range(L):
            for c in range(L):
                i = r * L + c
                b = coarse_of[i]
                lr, lc = r % 4, c % 4
                is_interior = (1 <= lr <= 2) and (1 <= lc <= 2)
                is_alt_border = (not is_interior) and ((lr + lc) % 2 == 0) and (lr in (0, 3) and lc in (1, 2) or lc in (0, 3) and lr in (1, 2))
                has_decoy = is_interior or is_alt_border
                s_trap = block_trap[b]
                for s in range(8):
                    val = global_w * K_LUT[s][0]
                    if has_decoy:
                        val += decoy_w * K_LUT[s][s_trap]
                    h_fine[i][s] = val

        # Ferromagnetic bonds everywhere (strong macro coherence across seams)
        for r in range(L):
            for c in range(L):
                i = r * L + c
                for dr, dc in ((0, 1), (1, 0)):
                    j = ((r + dr) % L) * L + ((c + dc) % L)
                    same_coarse = (coarse_of[i] == coarse_of[j])
                    w = J_intra if same_coarse else J_seam
                    if not same_coarse:
                        coarse_seam_edges[coarse_of[i]].append((i, j, w, False))
                        coarse_seam_edges[coarse_of[j]].append((j, i, w, False))
                    edges.append((i, j, w, False))
                    nbrs[i].append((j, w, False))
                    nbrs[j].append((i, w, False))

        # Coarse model sums block fields + exact 4-bond inter-block seam weight (4 * J_seam)
        for b in range(M_coarse):
            for i in coarse_members[b]:
                for s in range(8):
                    h_coarse_naive[b][s] += h_fine[i][s]
        for mi in range(M_mid):
            for i in mid_members[mi]:
                for s in range(8):
                    h_mid_naive[mi][s] += h_fine[i][s]

        coarse_nbrs = [[] for _ in range(M_coarse)]
        coarse_edges = []
        for br in range(Lc):
            for bc in range(Lc):
                b = br * Lc + bc
                for dr, dc in ((0, 1), (1, 0)):
                    b2 = ((br + dr) % Lc) * Lc + ((bc + dc) % Lc)
                    w_c = 4.0 * J_seam
                    coarse_edges.append((b, b2, w_c, False))
                    coarse_nbrs[b].append((b2, w_c, False))
                    coarse_nbrs[b2].append((b, w_c, False))

        mid_nbrs = [[] for _ in range(M_mid)]
        mid_edges = []
        for mr in range(Lm):
            for mc in range(Lm):
                m = mr * Lm + mc
                for dr, dc in ((0, 1), (1, 0)):
                    m2 = ((mr + dr) % Lm) * Lm + ((mc + dc) % Lm)
                    same_c = (coarse_of_mid[m] == coarse_of_mid[m2])
                    w_m = 2.0 * (J_intra if same_c else J_seam)
                    mid_edges.append((m, m2, w_m, False))
                    mid_nbrs[m].append((m2, w_m, False))
                    mid_nbrs[m2].append((m, w_m, False))

        # Reference coherent global state (all 0)
        ref_state = [0] * N
    else:
        raise ValueError(f"Unknown regime: {regime}")

    inst = LatticeInstance(
        L=L,
        regime=regime,
        seed=seed,
        N=N,
        M_mid=M_mid,
        M_coarse=M_coarse,
        nbrs=nbrs,
        edges=edges,
        h_fine=h_fine,
        mid_of=mid_of,
        coarse_of=coarse_of,
        mid_members=mid_members,
        coarse_members=coarse_members,
        coarse_of_mid=coarse_of_mid,
        coarse_nbrs=coarse_nbrs,
        coarse_edges=coarse_edges,
        h_coarse_naive=h_coarse_naive,
        mid_nbrs=mid_nbrs,
        mid_edges=mid_edges,
        h_mid_naive=h_mid_naive,
        coarse_seam_edges=coarse_seam_edges,
        reference_energy=0.0,
        reference_state=ref_state,
    )
    inst.reference_energy = compute_true_energy(inst, ref_state)
    return inst


def compute_true_energy(inst: LatticeInstance, x: List[int]) -> float:
    """Exact fine-level energy E_true(x)."""
    e = 0.0
    h_fine = inst.h_fine
    for i, s in enumerate(x):
        e += h_fine[i][s]
    for i, j, w, anti in inst.edges:
        k = K_LUT[x[i]][x[j]]
        e += w * (1.0 - k) if anti else w * k
    return e


def compute_site_stress(inst: LatticeInstance, x: List[int]) -> List[float]:
    """Per-site incident bond frustration (seam_stress lateral reading)."""
    stress = [0.0] * inst.N
    nbrs = inst.nbrs
    for i in range(inst.N):
        si = x[i]
        acc = 0.0
        for j, w, anti in nbrs[i]:
            k = K_LUT[si][x[j]]
            acc += w * (1.0 - k) if anti else w * k
        stress[i] = acc
    return stress


def compute_scale_tension(inst: LatticeInstance, x: List[int], x_coarse: List[int]) -> List[float]:
    """Per-site fine-vs-coarse disagreement K(x_fine[i], x_coarse[block(i)])."""
    coarse_of = inst.coarse_of
    return [K_LUT[x[i]][x_coarse[coarse_of[i]]] for i in range(inst.N)]


def verify_incremental_delta_e(inst: LatticeInstance, n_steps: int = 300) -> float:
    """Verify O(1) incremental delta-E matches exact compute_true_energy to machine precision."""
    rng = random.Random(4242 + inst.L)
    x = [rng.randrange(8) for _ in range(inst.N)]
    e_running = compute_true_energy(inst, x)
    max_err = 0.0
    nbrs = inst.nbrs
    h_fine = inst.h_fine
    for _ in range(n_steps):
        i = rng.randrange(inst.N)
        old_s = x[i]
        new_s = rng.randrange(8)
        if new_s == old_s:
            continue
        de = h_fine[i][new_s] - h_fine[i][old_s]
        for j, w, anti in nbrs[i]:
            sj = x[j]
            if anti:
                de += w * (K_LUT[old_s][sj] - K_LUT[new_s][sj])
            else:
                de += w * (K_LUT[new_s][sj] - K_LUT[old_s][sj])
        x[i] = new_s
        e_running += de
        e_exact = compute_true_energy(inst, x)
        err = abs(e_running - e_exact)
        if err > max_err:
            max_err = err
    return max_err


def _mode_state(states: List[int]) -> int:
    counts = [0] * 8
    for s in states:
        counts[s] += 1
    best_s = 0
    best_c = counts[0]
    for s in range(1, 8):
        if counts[s] > best_c:
            best_c = counts[s]
            best_s = s
    return best_s


def _build_cdf(weights: List[float]) -> List[float]:
    total = sum(weights)
    if total <= 0.0:
        n = len(weights)
        return [(k + 1) / n for k in range(n)]
    cdf = [0.0] * len(weights)
    acc = 0.0
    inv = 1.0 / total
    for idx, w in enumerate(weights):
        acc += w * inv
        cdf[idx] = acc
    cdf[-1] = 1.0
    return cdf


def _sample_cdf(cdf: List[float], u: float) -> int:
    lo, hi = 0, len(cdf) - 1
    while lo < hi:
        mid = (lo + hi) >> 1
        if u <= cdf[mid]:
            hi = mid
        else:
            lo = mid + 1
    return lo


def anneal_generic(
    x: List[int],
    nbrs: List[List[Tuple[int, float, bool]]],
    h_field: List[List[float]],
    n_steps: int,
    t_start: float,
    t_end: float,
    rng: random.Random,
    lean_targets: Optional[List[int]] = None,
    lean_weight: float = 0.0,
    extra_field: Optional[List[List[float]]] = None,
    lateral_mode: Optional[str] = None,
    x_coarse_ref: Optional[List[int]] = None,
    coarse_of: Optional[List[int]] = None,
    lateral_beta: float = 0.65,
) -> int:
    """
    Exact O(1) delta-E Metropolis anneal over a general graph.

    When lateral_mode is enabled ("stress" or "stress_tension"), site proposal
    probabilities are refreshed once per micro-epoch (epoch_len = max(16, N // 2))
    and held frozen during that epoch, guaranteeing exact detailed balance inside
    every epoch while focusing proposals on high-stress seams and high-tension sites.
    """
    if n_steps <= 0:
        return 0
    n = len(x)
    ratio = t_end / max(t_start, 1e-12)
    denom = max(n_steps - 1, 1)
    accepted = 0

    use_lateral = lateral_mode is not None
    epoch_len = max(16, n // 2)
    cdf: Optional[List[float]] = None

    for step in range(n_steps):
        if use_lateral and (step % epoch_len == 0):
            # Recompute frozen micro-epoch lateral weights
            raw_w = [0.0] * n
            for idx in range(n):
                si = x[idx]
                st = 0.0
                for j, w, anti in nbrs[idx]:
                    k = K_LUT[si][x[j]]
                    st += w * (1.0 - k) if anti else w * k
                if lateral_mode == "stress_tension" and x_coarse_ref is not None and coarse_of is not None:
                    st += 2.0 * K_LUT[si][x_coarse_ref[coarse_of[idx]]]
                raw_w[idx] = st
            mean_w = (sum(raw_w) / n) if n else 1.0
            if mean_w <= 1e-9:
                cdf = None
            else:
                floor = (1.0 - lateral_beta) * mean_w
                mix = [floor + lateral_beta * w for w in raw_w]
                cdf = _build_cdf(mix)

        frac = step / denom
        temp = t_start * (ratio ** frac)

        if cdf is not None:
            i = _sample_cdf(cdf, rng.random())
        else:
            i = rng.randrange(n)

        old_s = x[i]
        new_s = (old_s + 1 + rng.randrange(7)) & 7

        de = h_field[i][new_s] - h_field[i][old_s]
        if extra_field is not None:
            de += extra_field[i][new_s] - extra_field[i][old_s]
        if lean_targets is not None and lean_weight > 0.0:
            t_i = lean_targets[i]
            de += lean_weight * (K_LUT[new_s][t_i] - K_LUT[old_s][t_i])

        for j, w, anti in nbrs[i]:
            sj = x[j]
            if anti:
                de += w * (K_LUT[old_s][sj] - K_LUT[new_s][sj])
            else:
                de += w * (K_LUT[new_s][sj] - K_LUT[old_s][sj])

        if de <= 0.0:
            x[i] = new_s
            accepted += 1
        else:
            arg = -de / max(temp, 1e-12)
            if arg > -40.0 and rng.random() < math.exp(arg):
                x[i] = new_s
                accepted += 1

    return accepted


def compute_fas_coarse_residual(
    inst: LatticeInstance,
    x_fine: List[int],
    x_coarse: List[int],
    alpha_fas: float = 0.75,
) -> Tuple[List[List[float]], int]:
    """
    Compute Full Approximation Scheme (FAS) per-block seam energy residual:

      tau_B(s) = alpha_fas * (E_fine_seams(block B = s | fine neighbors fixed)
                              - E_coarse_naive_seams(block B = s | coarse neighbors fixed))

    Zero-shifted per block so min_s tau_B(s) = 0. Returns (tau, eval_cost),
    where eval_cost = 8 * M_coarse is deducted honestly from the arm's fine budget.
    """
    tau: List[List[float]] = [[0.0] * 8 for _ in range(inst.M_coarse)]
    for b in range(inst.M_coarse):
        fine_seams = inst.coarse_seam_edges[b]
        c_nbrs = inst.coarse_nbrs[b]
        vals = [0.0] * 8
        for s in range(8):
            e_fine_seam = 0.0
            for _fi, fj, w, anti in fine_seams:
                k = K_LUT[s][x_fine[fj]]
                e_fine_seam += w * (1.0 - k) if anti else w * k
            e_coarse_seam = 0.0
            for b2, w_c, anti_c in c_nbrs:
                k_c = K_LUT[s][x_coarse[b2]]
                e_coarse_seam += w_c * (1.0 - k_c) if anti_c else w_c * k_c
            vals[s] = alpha_fas * (e_fine_seam - e_coarse_seam)
        m_val = min(vals)
        tau[b] = [v - m_val for v in vals]
    return tau, 8 * inst.M_coarse


def run_arm(
    inst: LatticeInstance,
    arm: str,
    init_fine: List[int],
    budget_per_site: int,
    seed: int,
) -> Dict:
    """Run one solver arm at fixed total evaluation budget = budget_per_site * N."""
    arm_ids = {
        "arm_A_flat": 11,
        "arm_B_legacy_wipe": 22,
        "arm_D_bidir_lean": 33,
        "arm_E_fas_residual": 44,
        "arm_F_lateral_only": 55,
        "arm_G_zoom_fas_lateral": 66,
    }
    rng = random.Random(seed * 9973 + inst.L * 131 + arm_ids[arm] * 37)

    B_total = budget_per_site * inst.N
    x_fine = list(init_fine)
    x_mid = [_mode_state([x_fine[i] for i in inst.mid_members[m]]) for m in range(inst.M_mid)]
    x_coarse = [_mode_state([x_fine[i] for i in inst.coarse_members[b]]) for b in range(inst.M_coarse)]

    evals_used = 0
    best_e = compute_true_energy(inst, x_fine)
    best_x = list(x_fine)

    if arm == "arm_A_flat":
        anneal_generic(
            x_fine, inst.nbrs, inst.h_fine,
            n_steps=B_total, t_start=3.2, t_end=0.05, rng=rng,
        )
        evals_used = B_total

    elif arm == "arm_F_lateral_only":
        # Pure active lateral-turn on seam_stress (no zoom)
        anneal_generic(
            x_fine, inst.nbrs, inst.h_fine,
            n_steps=B_total, t_start=3.2, t_end=0.05, rng=rng,
            lateral_mode="stress", lateral_beta=0.65,
        )
        evals_used = B_total

    elif arm == "arm_B_legacy_wipe":
        # 3 sweeps: coarse -> mid -> fine, overwriting states on every outward sweep & reheating to T_start
        n_sweeps = 3
        b_coarse = max(inst.M_coarse * 4, int(0.06 * B_total) // n_sweeps)
        b_mid = max(inst.M_mid * 4, int(0.16 * B_total) // n_sweeps)
        b_fine = (B_total - n_sweeps * (b_coarse + b_mid)) // n_sweeps

        for _sw in range(n_sweeps):
            anneal_generic(x_coarse, inst.coarse_nbrs, inst.h_coarse_naive, b_coarse, 6.0, 0.20, rng)
            evals_used += b_coarse
            # Overwrite mid from coarse
            for m in range(inst.M_mid):
                x_mid[m] = x_coarse[inst.coarse_of_mid[m]]
            anneal_generic(x_mid, inst.mid_nbrs, inst.h_mid_naive, b_mid, 4.0, 0.12, rng)
            evals_used += b_mid
            # Overwrite fine from mid
            for i in range(inst.N):
                x_fine[i] = x_mid[inst.mid_of[i]]
            anneal_generic(x_fine, inst.nbrs, inst.h_fine, b_fine, 3.2, 0.05, rng)
            evals_used += b_fine
            e_now = compute_true_energy(inst, x_fine)
            if e_now < best_e:
                best_e = e_now
                best_x = list(x_fine)

    elif arm in ("arm_D_bidir_lean", "arm_E_fas_residual", "arm_G_zoom_fas_lateral"):
        use_fas = arm in ("arm_E_fas_residual", "arm_G_zoom_fas_lateral")
        use_lateral = arm == "arm_G_zoom_fas_lateral"

        n_cycles = 3
        fas_cost_per_refresh = (8 * inst.M_coarse) if use_fas else 0
        total_fas_cost = (n_cycles - 1) * fas_cost_per_refresh

        b_coarse_c = max(inst.M_coarse * 6, int(0.06 * B_total) // n_cycles)
        b_mid_c = max(inst.M_mid * 4, int(0.14 * B_total) // n_cycles)
        rem_fine = B_total - total_fas_cost - n_cycles * (b_coarse_c + b_mid_c)
        # Allocate fine budget progressively (25%, 35%, 40%) plus final unleaned polish inside cycle 2
        fine_splits = [int(rem_fine * 0.28), int(rem_fine * 0.34), rem_fine - int(rem_fine * 0.28) - int(rem_fine * 0.34)]
        temp_scales = [1.0, 0.55, 0.28]

        tau_coarse: Optional[List[List[float]]] = None

        for cyc in range(n_cycles):
            ts = temp_scales[cyc]

            # 1. Coarse step (with inward lean from fine on cycles >= 1, and FAS residual if enabled)
            coarse_lean = None
            coarse_lw = 0.0
            if cyc > 0:
                coarse_lean = [_mode_state([x_fine[i] for i in inst.coarse_members[b]]) for b in range(inst.M_coarse)]
                coarse_lw = 1.6  # intensive per-block inward lean
                if use_fas:
                    tau_coarse, cost = compute_fas_coarse_residual(inst, x_fine, x_coarse, alpha_fas=0.75)
                    evals_used += cost

            anneal_generic(
                x_coarse, inst.coarse_nbrs, inst.h_coarse_naive,
                n_steps=b_coarse_c, t_start=7.0 * ts, t_end=0.15 * ts, rng=rng,
                lean_targets=coarse_lean, lean_weight=coarse_lw,
                extra_field=tau_coarse,
            )
            evals_used += b_coarse_c

            # 2. Mid step (soft outward lean from coarse — never overwriting mid)
            mid_lean = [x_coarse[inst.coarse_of_mid[m]] for m in range(inst.M_mid)]
            anneal_generic(
                x_mid, inst.mid_nbrs, inst.h_mid_naive,
                n_steps=b_mid_c, t_start=4.0 * ts, t_end=0.10 * ts, rng=rng,
                lean_targets=mid_lean, lean_weight=1.2,
            )
            evals_used += b_mid_c

            # 3. Fine step (soft outward lean from coarse/mid, tapering to 0 on final polish)
            bf = fine_splits[cyc]
            fine_lean_targets = [x_coarse[inst.coarse_of[i]] for i in range(inst.N)]
            lat_mode = "stress_tension" if use_lateral else None

            if cyc < n_cycles - 1:
                lean_w = 0.90 if cyc == 0 else 0.55
                anneal_generic(
                    x_fine, inst.nbrs, inst.h_fine,
                    n_steps=bf, t_start=2.8 * ts, t_end=0.06 * ts, rng=rng,
                    lean_targets=fine_lean_targets, lean_weight=lean_w,
                    lateral_mode=lat_mode, x_coarse_ref=x_coarse, coarse_of=inst.coarse_of,
                    lateral_beta=0.65,
                )
            else:
                # Final cycle: half softly leaned, half pure unleaned fine polish on exact E_true
                bf1 = bf // 2
                bf2 = bf - bf1
                anneal_generic(
                    x_fine, inst.nbrs, inst.h_fine,
                    n_steps=bf1, t_start=2.8 * ts, t_end=0.08 * ts, rng=rng,
                    lean_targets=fine_lean_targets, lean_weight=0.35,
                    lateral_mode=lat_mode, x_coarse_ref=x_coarse, coarse_of=inst.coarse_of,
                    lateral_beta=0.65,
                )
                anneal_generic(
                    x_fine, inst.nbrs, inst.h_fine,
                    n_steps=bf2, t_start=0.65, t_end=0.03, rng=rng,
                    lateral_mode="stress" if use_lateral else None,
                    lateral_beta=0.65,
                )
            evals_used += bf

            e_now = compute_true_energy(inst, x_fine)
            if e_now < best_e:
                best_e = e_now
                best_x = list(x_fine)

    else:
        raise ValueError(f"Unknown arm: {arm}")

    final_e = compute_true_energy(inst, x_fine)
    if final_e < best_e:
        best_e = final_e
        best_x = list(x_fine)

    stress = compute_site_stress(inst, x_fine)
    tension = compute_scale_tension(inst, x_fine, x_coarse)
    return {
        "final_energy": final_e,
        "best_energy": best_e,
        "energy_per_site": final_e / inst.N,
        "gap_per_site": (final_e - inst.reference_energy) / inst.N,
        "mean_seam_stress": sum(stress) / inst.N,
        "mean_scale_tension": sum(tension) / inst.N,
        "evals_used": evals_used,
        "budget_limit": B_total,
        "final_state_sample": x_fine[:16],
    }


def _stats(vals: List[float]) -> Dict[str, float]:
    n = len(vals)
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    s = sorted(vals)
    med = s[n // 2] if n % 2 == 1 else 0.5 * (s[n // 2 - 1] + s[n // 2])
    return {
        "mean": round(mean, 6),
        "sd": round(math.sqrt(var), 6),
        "median": round(med, 6),
        "min": round(s[0], 6),
        "max": round(s[-1], 6),
    }


def run_benchmark(
    sizes: Tuple[int, ...] = (8, 16, 32),
    regimes: Tuple[str, ...] = ("fine_seam_constrained", "deceptive_fine_traps"),
    n_seeds: int = 12,
    budget_per_site: int = 96,
) -> Dict:
    """Run full paired-seed benchmark across sizes, regimes, and all 6 arms."""
    arms = [
        "arm_A_flat",
        "arm_B_legacy_wipe",
        "arm_D_bidir_lean",
        "arm_E_fas_residual",
        "arm_F_lateral_only",
        "arm_G_zoom_fas_lateral",
    ]
    t0 = time.time()

    # Self-check incremental delta-E accuracy on every grid size and regime
    delta_e_checks = {}
    for L in sizes:
        for reg in regimes:
            inst = build_instance(L, reg, seed=0)
            err = verify_incremental_delta_e(inst, n_steps=300)
            assert err < 1e-10, f"Delta-E mismatch {err} at L={L}, {reg}"
            delta_e_checks[f"{L}x{L}_{reg}"] = err

    results = {
        "config": {
            "sizes": list(sizes),
            "regimes": list(regimes),
            "n_seeds": n_seeds,
            "budget_per_site": budget_per_site,
            "arms": arms,
        },
        "delta_e_max_abs_err": delta_e_checks,
        "runs": {},
    }

    for reg in regimes:
        results["runs"][reg] = {}
        for L in sizes:
            size_key = f"{L}x{L}"
            per_arm_e: Dict[str, List[float]] = {a: [] for a in arms}
            per_arm_gap: Dict[str, List[float]] = {a: [] for a in arms}
            per_arm_stress: Dict[str, List[float]] = {a: [] for a in arms}
            per_arm_evals: Dict[str, List[int]] = {a: [] for a in arms}
            ref_energies = []

            for seed in range(n_seeds):
                inst = build_instance(L, reg, seed=seed)
                ref_energies.append(inst.reference_energy)
                init_rng = random.Random(seed * 7919 + L * 53)
                init_fine = [init_rng.randrange(8) for _ in range(inst.N)]

                for a in arms:
                    out = run_arm(inst, a, init_fine, budget_per_site=budget_per_site, seed=seed)
                    assert out["evals_used"] <= out["budget_limit"], f"{a} exceeded budget!"
                    per_arm_e[a].append(out["final_energy"])
                    per_arm_gap[a].append(out["gap_per_site"])
                    per_arm_stress[a].append(out["mean_seam_stress"])
                    per_arm_evals[a].append(out["evals_used"])

            # Paired head-to-head win counts
            pairs = [
                ("arm_E_fas_residual", "arm_D_bidir_lean"),
                ("arm_F_lateral_only", "arm_A_flat"),
                ("arm_G_zoom_fas_lateral", "arm_A_flat"),
                ("arm_G_zoom_fas_lateral", "arm_D_bidir_lean"),
                ("arm_G_zoom_fas_lateral", "arm_E_fas_residual"),
                ("arm_D_bidir_lean", "arm_A_flat"),
                ("arm_D_bidir_lean", "arm_B_legacy_wipe"),
                ("arm_E_fas_residual", "arm_A_flat"),
            ]
            head_to_head = {}
            for a1, a2 in pairs:
                wins = sum(1 for v1, v2 in zip(per_arm_e[a1], per_arm_e[a2]) if v1 < v2 - 1e-9)
                ties = sum(1 for v1, v2 in zip(per_arm_e[a1], per_arm_e[a2]) if abs(v1 - v2) <= 1e-9)
                mean_diff = sum(v1 - v2 for v1, v2 in zip(per_arm_e[a1], per_arm_e[a2])) / n_seeds
                head_to_head[f"{a1}_vs_{a2}"] = {
                    "wins": wins,
                    "ties": ties,
                    "losses": n_seeds - wins - ties,
                    "mean_energy_diff": round(mean_diff, 4),
                    "mean_diff_per_site": round(mean_diff / (L * L), 6),
                }

            arm_summary = {}
            for a in arms:
                arm_summary[a] = {
                    "final_energy": _stats(per_arm_e[a]),
                    "gap_per_site": _stats(per_arm_gap[a]),
                    "mean_seam_stress": _stats(per_arm_stress[a]),
                    "evals_used_max": max(per_arm_evals[a]),
                }

            results["runs"][reg][size_key] = {
                "N": L * L,
                "budget_total": budget_per_site * L * L,
                "reference_energy_mean": round(sum(ref_energies) / n_seeds, 4),
                "arms": arm_summary,
                "head_to_head": head_to_head,
            }
            print(
                f"[{reg} | {size_key}] "
                f"A={arm_summary['arm_A_flat']['gap_per_site']['mean']:.4f}  "
                f"B={arm_summary['arm_B_legacy_wipe']['gap_per_site']['mean']:.4f}  "
                f"D={arm_summary['arm_D_bidir_lean']['gap_per_site']['mean']:.4f}  "
                f"E(FAS)={arm_summary['arm_E_fas_residual']['gap_per_site']['mean']:.4f}  "
                f"F(Lat)={arm_summary['arm_F_lateral_only']['gap_per_site']['mean']:.4f}  "
                f"G(All)={arm_summary['arm_G_zoom_fas_lateral']['gap_per_site']['mean']:.4f}  "
                f"(gap/site)"
            )

    results["elapsed_seconds"] = round(time.time() - t0, 2)
    return results


if __name__ == "__main__":
    out = run_benchmark(sizes=(8, 16, 32), n_seeds=12, budget_per_site=96)
    out_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "zoom_fas_scale_control_results.json",
    )
    # Remove wall-clock elapsed_seconds from deterministic JSON artifact? Keep it separate or deterministic!
    # Keep deterministic JSON by storing config + exact numbers without wall-clock timestamp.
    elapsed = out.pop("elapsed_seconds")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"Wrote deterministic results to {out_path} in {elapsed:.2f}s")
