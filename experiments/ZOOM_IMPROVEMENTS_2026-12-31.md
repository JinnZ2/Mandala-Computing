# Zoom Improvements: FAS Residual, Size Crossover, Active Lateral-Turn, and Shared ZoomReader (2026-12-31)

Provenance:
- Agent: Perplexity
- Operator: JinnZ2
- Model: Gemini 4 Neon (self-report)
- Session: 3c39ad66-78b4-45c8-a8b0-fc9e92a538aa
- Based-on: 5d445a793b6036ae9c4ebf238a921ca07ab94286

Scope note (aligned with Zoom.md at 5d445a7):
These runs measure what six concrete solver arms do on a controlled 3-scale octahedral lattice benchmark and demonstrate a shared ZoomReader interface across three substrates. They say what those arms did on those testbeds, not what zoom reasoning in general is worth or bounded by. Core fixes to holographic_mandala.py (Improvement #4) are filed separately in draft PR #45.

## Setup and Verification

Script: experiments/zoom_fas_scale_control.py
Results artifact: experiments/zoom_fas_scale_control_results.json

- Coupling kernel: K(a, b) = sin(|a - b| * pi / 4)^2 on 8-fold octahedral states (matching mandala_computer.py and PR #43).
- Sizes tested at fixed per-site budget (96 proposals per fine site):
  - 8x8 (N = 64 sites, 4 coarse 4x4 blocks, budget = 6,144)
  - 16x16 (N = 256 sites, 16 coarse 4x4 blocks, budget = 24,576)
  - 32x32 (N = 1,024 sites, 64 coarse 4x4 blocks, budget = 98,304)
- Seeds: 12 paired seeds (0..11) per size and regime, identical starting fine states across all 6 arms.
- Exact O(1) incremental delta-E self-check across all 6 size x regime combinations: max absolute error vs exact E_true(x) was 2.96e-12 (32x32 fine_seam_constrained) and below 2e-12 on all other combinations.
- Honest budget accounting: every coarse, mid, and fine proposal counts as 1 toward the budget, and every FAS residual refresh explicitly deducts 8 * M_coarse evaluations from the fine sweep budget so evals_used <= budget_limit for every arm and every run.

Six arms:
- arm_A_flat: flat single-scale annealing on fine lattice, uniform site proposals.
- arm_B_legacy_wipe: one-way coarse -> mid -> fine state overwrite plus hot reheat.
- arm_D_bidir_lean: bidirectional soft lean plus decaying sweep T_start, naive coarse model.
- arm_E_fas_residual: arm_D plus Improvement #1 (Full Approximation Scheme per-block seam energy residual tau_B(s) handed up from fine to coarse).
- arm_F_lateral_only: flat single-scale annealing plus Improvement #3 (active lateral-turn onto seam_stress via frozen micro-epoch weights, preserving exact detailed balance inside each micro-epoch).
- arm_G_zoom_fas_lateral: arm_E plus active lateral-turn onto seam_stress + scale_tension during fine sweeps.

## Results: Regime 1 (fine_seam_constrained)

Physics of regime: strong ferromagnetic cohesion inside 4x4 macro-blocks (J_intra = 1.6), weak site bias toward state 0 (0.12), and anti-aligned twisted seams between neighboring 4x4 blocks (J_seam = 2.6). Exact checkerboard optimum is 0.06 * N; naive coarse averages see only the state-0 bias and assume ferromagnetic inter-block coupling, so naive coarse is blind to the fine seams.

8x8 (N = 64, reference mean E = 3.84):
- arm_A_flat: mean E = 17.27 (sd 6.88), mean gap/site = 0.2099
- arm_B_legacy_wipe: mean E = 33.18 (sd 11.05), mean gap/site = 0.4585
- arm_D_bidir_lean: mean E = 15.10 (sd 11.75), mean gap/site = 0.1760
- arm_E_fas_residual: mean E = 12.60 (sd 5.82), mean gap/site = 0.1369
- arm_F_lateral_only: mean E = 7.04 (sd 5.55), mean gap/site = 0.0500 (median gap/site 0.0001)
- arm_G_zoom_fas_lateral: mean E = 16.70 (sd 8.93), mean gap/site = 0.2010

16x16 (N = 256, reference mean E = 15.39):
- arm_A_flat: mean E = 94.60 (sd 11.56), mean gap/site = 0.3094
- arm_B_legacy_wipe: mean E = 122.90 (sd 10.12), mean gap/site = 0.4199
- arm_D_bidir_lean: mean E = 93.80 (sd 10.17), mean gap/site = 0.3063
- arm_E_fas_residual: mean E = 92.12 (sd 18.35), mean gap/site = 0.2997
- arm_F_lateral_only: mean E = 71.02 (sd 24.27), mean gap/site = 0.2173
- arm_G_zoom_fas_lateral: mean E = 68.25 (sd 23.37), mean gap/site = 0.2065 (best arm; beats A 10/12, D 10/12, E 11/12)

32x32 (N = 1024, reference mean E = 61.56):
- arm_A_flat: mean E = 359.39 (sd 18.40), mean gap/site = 0.2909
- arm_B_legacy_wipe: mean E = 488.44 (sd 25.91), mean gap/site = 0.4169
- arm_D_bidir_lean: mean E = 370.56 (sd 30.64), mean gap/site = 0.3018
- arm_E_fas_residual: mean E = 344.99 (sd 33.15), mean gap/site = 0.2768 (beats D 9/12, diff -0.0250/site)
- arm_F_lateral_only: mean E = 291.50 (sd 24.79), mean gap/site = 0.2246 (beats A 12/12, diff -0.0663/site)
- arm_G_zoom_fas_lateral: mean E = 293.09 (sd 25.69), mean gap/site = 0.2261 (median gap/site 0.2233; beats A 11/12, D 12/12, E 10/12)

## Results: Regime 2 (deceptive_fine_traps)

Physics of regime: ferromagnetic intra-block (J_intra = 1.5) and inter-block (J_seam = 1.6) cohesion with a coherent global state-0 preference (0.30/site), opposed by per-block local decoy wells (0.85/site on 8 cells per 4x4 block) pulling toward incompatible axial phases {1, 2, 3}. Global state 0 is strictly lower energy than any decoy state, while flat single-spin annealing freezes into glassy decoy-domain mosaics. This regime serves both as the size-crossover test (#2) and as the paired falsifier for FAS (#1).

8x8 (N = 64, reference mean E = 17.28):
- arm_A_flat: mean E = 24.27 (sd 5.73), mean gap/site = 0.1092
- arm_B_legacy_wipe: mean E = 27.81 (sd 9.14), mean gap/site = 0.1645
- arm_D_bidir_lean: mean E = 19.23 (sd 5.17), mean gap/site = 0.0303 (median gap/site 0.0000)
- arm_E_fas_residual: mean E = 19.35 (sd 4.08), mean gap/site = 0.0323 (median gap/site 0.0000)
- arm_F_lateral_only: mean E = 17.99 (sd 4.10), mean gap/site = 0.0111 (median gap/site 0.0000)
- arm_G_zoom_fas_lateral: mean E = 17.55 (sd 3.02), mean gap/site = 0.0042 (median gap/site 0.0000)

16x16 (N = 256, reference mean E = 74.23):
- arm_A_flat: mean E = 113.91 (sd 17.87), mean gap/site = 0.1550
- arm_B_legacy_wipe: mean E = 142.41 (sd 18.74), mean gap/site = 0.2663
- arm_D_bidir_lean: mean E = 79.60 (sd 11.51), mean gap/site = 0.0209 (median gap/site 0.0000; beats A 11/12, B 12/12)
- arm_E_fas_residual: mean E = 84.72 (sd 14.07), mean gap/site = 0.0410 (beats A 11/12; loses to D 3/3/6)
- arm_F_lateral_only: mean E = 90.86 (sd 18.84), mean gap/site = 0.0649 (beats A 10/12, but overtaken by zoom)
- arm_G_zoom_fas_lateral: mean E = 80.68 (sd 10.82), mean gap/site = 0.0252 (median gap/site 0.0000; beats A 11/12)

32x32 (N = 1024, reference mean E = 292.97):
- arm_A_flat: mean E = 475.02 (sd 26.07), mean gap/site = 0.1778
- arm_B_legacy_wipe: mean E = 530.94 (sd 37.23), mean gap/site = 0.2324
- arm_D_bidir_lean: mean E = 335.95 (sd 51.30), mean gap/site = 0.0420 (beats A 12/12, B 12/12)
- arm_E_fas_residual: mean E = 351.71 (sd 33.09), mean gap/site = 0.0574 (beats A 12/12; loses to D 3/0/9)
- arm_F_lateral_only: mean E = 389.31 (sd 38.62), mean gap/site = 0.0941 (beats A 12/12, but 4.3x worse gap than G)
- arm_G_zoom_fas_lateral: mean E = 315.46 (sd 34.73), mean gap/site = 0.0220 (median gap/site 0.0000; best arm; beats A 12/12, E 10/12)

## Key Findings and Honest Limitations

1. Improvement #1 (FAS learned residual) worked as predicted on fine_seam_constrained AND triggered its paired falsifier on deceptive_fine_traps:
   - On fine_seam_constrained at 32x32, arm_E beat naive zoom arm_D on 9/12 seeds (-0.0250/site) and flipped zoom from losing to flat A (370.56 vs 359.39) to beating flat A (344.99).
   - On deceptive_fine_traps, arm_E leaked fine decoy noise into coarse and lost to arm_D (3/3/6 at 16x16, 3/0/9 at 32x32, +0.0154/site), though it still beat flat A 12/12. Adding active lateral-turn (arm_G) recovered that leakage and surpassed arm_D at 32x32 (315.46 vs 335.95, median gap/site 0.0000 vs 0.0385).
2. Improvement #2 (Size crossover 8x8 -> 16x16 -> 32x32 at fixed 96 proposals/site):
   - In deceptive_fine_traps, both non-zoom arms degraded monotonically with size: arm_A gap/site rose 0.1092 -> 0.1550 -> 0.1778, and pure-lateral arm_F rose 0.0111 -> 0.0649 -> 0.0941. At 8x8, arm_F beat naive zoom arm_D (0.0111 vs 0.0303); by 16x16 and 32x32, zoom arms (D and G) decisively overtook arm_F (0.0220 vs 0.0941 at 32x32), with arm_G holding median gap/site at 0.0000 across a 16x increase in site count (64 -> 1024).
   - In fine_seam_constrained at 8x8, arm_G (0.2010) trailed arm_F (0.0500) and arm_E (0.1369) because on a 4-block grid, weighting scale_tension early pulled fine toward a coarse layer that had not yet resolved the seams. At 16x16 and 32x32, arm_G crossed over to lead (16x16: 0.2065, best of all 6 arms) or match arm_F (32x32: 0.2261 mean, 0.2233 median vs F 0.2246 mean, 0.2273 median) while winning 11/12 vs A, 12/12 vs D, and 10/12 vs E.
3. Improvement #3 (Active lateral-turn at identical proposal budget):
   - Turning laterally onto seam_stress alone (arm_F vs arm_A) won 11/12 (8x8), 10/12 (16x16), and 12/12 (32x32) in fine_seam_constrained, and 8/3/1 (8x8), 10/12 (16x16), and 12/12 (32x32) in deceptive_fine_traps, with exact micro-epoch detailed balance.
   - Adding active lateral-turn on top of Zoom + FAS (arm_G vs arm_E) won 11/12 at 16x16 and 10/12 at 32x32 in fine_seam_constrained, and 10/12 at 32x32 in deceptive_fine_traps.
4. Legacy one-way overwrite + hot reheat (arm_B) lost 12/12 seeds to arm_D at both 16x16 and 32x32 in both regimes.

## Improvement #5: Shared ZoomReader Across Three Substrates

Module: experiments/zoom_reader.py
Demo artifact: experiments/zoom_reader_demo_results.json

Implements the ZoomReader base class with four named zoom levels (web -> shape -> line -> angle), explicit lateral turns (turn_side) at fixed zoom, and mandatory dropped_vs_inner / revealed_vs_outer diff fields on every ZoomReading:

1. LatticeZoomReader (sides: phase, seam_stress, scale_tension; 12 demo readings on a 16x16 solved fine_seam_constrained state):
   - web shows global phase counts and hottest macro-block; shape exposes sub-block quadrant fragmentation hidden by the macro mode; line lists the 4 exact crossing seam bonds between two adjacent blocks; angle inspects one vertex's 4 bonds and exact best single-site flip delta.
2. BloomAtlasZoomReader (sides: atlas_similarity, glyph_route, learned_geometry; 12 demo readings importing real mandala_bloom/concept_atlas.py and bloom_bridge.py without PyTorch):
   - web shows that 0001 ('Resonant Honeycomb Infrastructure') and 0011 ('Coral Reef Symbiotic Resonance') are the closest pair in the atlas (similarity 0.5154, 5 shared concepts).
   - line reveals what web dropped: 0001 runs in logic mode with unique concepts [navigation, protection], while 0011 runs in analogy mode with unique concepts [inheritance and evolution, purification or essence, rupture].
   - angle ('interconnection') shows its exact neighbor sequence inside each host entry: 0001 (navigation -> interconnection -> continuity), 0003 (transformation -> interconnection -> recursion), 0011 (inheritance and evolution -> interconnection -> continuity).
3. SymbolSetZoomReader (sides: energy_flow, phase_threshold, structural_work, living_budget; 16 demo readings on the 6-symbol wet-rock north-slope winter set COOL, FREEZE, DRAW, WEDGE, SOAK, LIVE):
   - web exposes the closed irreversible winter weathering ratchet (COOL -> FREEZE -> DRAW -> WEDGE -> SOAK -> FREEZE) and separates couplings by dominant physical side; shape separates frost_weathering from living_persistence; line distinguishes reversible heat/phase edges from irreversible fracture edges (DRAW -> WEDGE); angle names SI units and physical thresholds (e.g. WEDGE: P_ice + P_root > sigma_t, sigma_t ~ 3-15 MPa).

## Verification Commands Run

- python3 experiments/zoom_fas_scale_control.py (twice, verified byte-for-byte identical JSON SHA-256)
- python3 experiments/zoom_reader.py (twice, verified byte-for-byte identical JSON SHA-256)
- python3 tests/test_zoom_improvements.py
- python3 tests/test_core.py (422 passed, 0 failed)

## Not Checked

- No tools/agent_preflight.py exists in this repository.
- Sizes above 32x32 and adaptive/annealed alpha_fas schedules (to damp trap leakage on deceptive_fine_traps while keeping seam learning on fine_seam_constrained) were not tested here.
- mandala_bloom PyTorch neural bloom training (mandala_bloom/bloom.py) was not run in this sandbox; BloomAtlasZoomReader uses concept_atlas.py and bloom_bridge.py directly.
