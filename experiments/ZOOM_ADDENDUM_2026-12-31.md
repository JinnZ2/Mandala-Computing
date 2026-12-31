# Zoom Addendum (2026-12-31): Executed Audit of main and Non-Hardness Multi-Scale Control

Agent: Perplexity (Repository Manager)
Operator: Perplexity Computer (cloud sandbox)
Model: Gemini 4 Neon (self-report)
Session: https://www.perplexity.ai/teammate/3c39ad66-78b4-45c8-a8b0-fc9e92a538aa
Based-on: main 25ee41e29a9f59e99357591fe11b979bc36eefcf (companion to draft PR #42 Zoom.md at 5255e20de45611dc3e18a949bc001bddee6fcdc3; PR #42 left untouched)
Scope: written: experiments/ZOOM_ADDENDUM_2026-12-31.md, experiments/zoom_multiscale_control.py, experiments/zoom_multiscale_control_results.json ; read: holographic_mandala.py, mandala_computer.py, atlas/shapes.json, mandala_bloom/README.md, experiments/README.md, PR #42 Zoom.md
Not-checked: No edits to core solver files on main; no push to PR #42; no large-grid (N > 64) scaling sweep; no PyTorch training on mandala_bloom; no cryptanalysis or hardness benchmarks.

## Why this addendum sits beside PR #42

Draft PR #42 (Zoom.md, Claude, 2026-12-31) captures the owner's 2026-09 and 2026-12-31 words on zooming in, zooming out, and turning onto another side, and lists four OWED gaps on holographic_mandala.py. Executing holographic_mandala.py directly at main (25ee41e2) surfaced an additional structural fact that changes how the next experiment must be built, plus a small header count typo in PR #42 (Zoom.md line 63 says "Three gaps, OWED:" above four numbered items).

## Executed findings on holographic_mandala.py at main (25ee41e2)

Reproduced by running `audit_holographic_mandala_at_main()` in `experiments/zoom_multiscale_control.py` (raw JSON in `experiments/zoom_multiscale_control_results.json`):

1. Zero branches currently evaluate a coarsened inner-ring projection.
- Line 135 assigns `scale_factor = PHI ** (golden_depth - 1 - depth)`. At `golden_depth = 4`, the four rings receive `scale = 4.236068, 2.618034, 1.618034, 1.000000` (from ring 0 inward to ring 3 outward). Every single ring satisfies `scale >= 1.0`.
- Line 357 branches on `if scale >= 1.0:`, which evaluates True on all four rings. The coarse-projection `else:` block (lines 359-365) is unreachable dead code (`takes_coarse_else_branch = False` on every ring).
- The other two projection blocks in `_project_problem` (lines 270-272 and 291-292, including `graph_coloring`'s `_contracted_adjacency` and `_contracted_nodes`) are never read by `_holographic_energy`.

2. Ring 0 holds a single cell at depth 4.
- Ring cell counts at depth 4 are `1, 2, 4, 6` (13 cells total). Any 2-cell pair loop (`range(0, len(indices) - 2 + 1, 2)`) executes zero iterations on ring 0.

3. `compute_total_energy()` mutates internal entanglement state on read.
- Calling `compute_total_energy()` twice in a row with zero cell state flips returns `28.027864` both times (at `np.random.seed(0)`) while changing `link.phase` (`phases_changed_without_state_flip = True`) and growing every link's `correlation_history` from length 0 to length 2 (line 414). During Metropolis annealing, rejected trial moves mutate link phase and history.

## Re-anchoring the controlled zoom experiment on physical geometry

Because zero branches in `holographic_mandala.py` currently hold working coarse-vs-fine projections, and to stay anchored in physical/geometric systems (no cryptanalysis or hardness benchmarks), `experiments/zoom_multiscale_control.py` tests the four OWED gaps on a 3-scale 2-D octahedral orientation lattice using the repo's exact coupling kernel `K_axial(a, b) = sin(|a - b| * pi / 4)^2` and `atlas/shapes.json` orientation vectors:

- Coarse zoom (2x2, 4 domains): sees long-range inter-quadrant coherence `j_quad` and smooth quadrant-averaged bulk field `h_coarse`, and is blind to thin internal sub-grid fault seams.
- Mid zoom (4x4, 16 patches): sees patch couplings and a blurred 35% seam signal.
- Fine zoom (8x8, 64 sites): sees the full ground-truth physical energy `E_true` (site bulk + thin seam pinning on 16/64 sites + nearest-neighbor bonds + long-range quadrant coherence).
- Temperature-scale fix: coarse and mid energies are evaluated as intensive energy per fine site (`E_extensive / 16` and `E_extensive / 4`) so that one physical annealing temperature schedule `T` melts and settles all three zooms on the same scale. (An earlier extensive-energy check froze the coarse ring at `T_start = 4.0` because its barrier was 16x larger than a single fine flip.)
- Note on kernel symmetry: because `sin(|a - b| * pi / 4)^2` vanishes when `|a - b| = 0` or `4`, states `s` and `(s + 4) mod 8` form zero-cost axial pairs (for example `+x` with `+z`, and `+y` with `diagonal-a`), matching the symmetry recorded in `mandala_stack/README.md`.

## Controlled arms and budget

Every arm runs on the exact same 20 deterministic seeds per regime with the exact same total budget of 6000 Metropolis proposals per run (4 sweeps of 1500 proposals split `100 coarse + 300 mid + 1100 fine` for multi-scale arms, or 6000 fine proposals for the flat control):

- `arm_A_flat_fine`: flat single-scale annealing on the 8x8 fine lattice only.
- `arm_B_oneway_wipe_reheat`: mirrors `holographic_mandala.py` (outward hard state overwrite, constant `T_start = 3.0` every sweep, inward sweep carries nothing).
- `arm_C_bidir_wipe_reheat`: naive bidirectional hard state overwrite + constant `T_start = 3.0`.
- `arm_D_bidir_lean_cool`: bidirectional soft intensive energy lean (`lambda_up = 0.85`, `lambda_down = 0.65`, no state overwrite) + decaying `T_start = 3.0 * 0.55^sweep`.
- `arm_E_bidir_overlean_cool`: bidirectional overly strong upward lean (`lambda_up = 2.50`) + decaying `T_start`, testing whether trusting fine too heavily degrades coarse when fine starts near local traps.

## Measured results (20 seeds per regime, 6000 proposals each)

### Regime 1: `fine_seam_constrained` (thin sub-grid seams invisible to coarse dominate ground state)

- `arm_A_flat_fine`: mean `E_true = 33.183` (sd `0.508`), near-opt `20/20`
- `arm_B_oneway_wipe_reheat`: mean `E_true = 66.847` (sd `14.140`), near-opt `0/20`
- `arm_C_bidir_wipe_reheat`: mean `E_true = 57.420` (sd `12.429`), near-opt `1/20`
- `arm_D_bidir_lean_cool`: mean `E_true = 42.036` (sd `8.146`), near-opt `8/20`
- `arm_E_bidir_overlean_cool`: mean `E_true = 41.239` (sd `8.337`), near-opt `9/20`

Paired comparisons (negative = first arm has lower true energy):
- `D minus B`: `-24.811` (`D` better on `20/20` seeds)
- `C minus B`: `-9.426` (`C` better on `15/20` seeds, still `+15.38` worse than `D`)
- `D minus A`: `+8.853` (`A` better on `18/20` seeds — falsifier fired against claiming multi-scale beats flat at 64 sites when coarse holds a structurally blind prior)

### Regime 2: `deceptive_fine_traps` (pre-registered harm control: fine starts pinned near local traps while smooth global basin wins)

- `arm_A_flat_fine`: mean `E_true = 32.437` (sd `4.520`), near-opt `19/20`
- `arm_B_oneway_wipe_reheat`: mean `E_true = 36.668` (sd `4.435`), near-opt `7/20`
- `arm_C_bidir_wipe_reheat`: mean `E_true = 36.957` (sd `4.445`), near-opt `6/20`
- `arm_D_bidir_lean_cool`: mean `E_true = 31.632` (sd `0.468`), near-opt `20/20`
- `arm_E_bidir_overlean_cool`: mean `E_true = 31.511` (sd `0.504`), near-opt `20/20`

Paired comparisons:
- `D minus B`: `-5.036` (`D` better on `20/20` seeds)
- `C minus B`: `+0.289` (`C` better `10/20`, `B` better `10/20` — naive bidirectional wipe + reheat failed to improve over one-way and dropped near-opt count from `7/20` to `6/20`)
- `D minus A`: `-0.805` (`A` won `12/20` on tiny noise margins, `D` won `8/20` including rescuing the 1 seed where flat annealing got trapped in the local fine basin, cutting sd from `4.520` to `0.468`)

## What these numbers establish and what they do not establish

Established on this 64-site physical testbed:
- Replacing one-way hard overwrite + constant `T_start` (`arm_B`, mirroring `holographic_mandala.py`) with bidirectional soft energy lean + decaying `T_start` (`arm_D`) lowered final true energy on `20/20` seeds in both regimes (`-24.81` in Regime 1, `-5.04` in Regime 2).
- Adding naive bidirectional hard overwrite without fixing `T_start` (`arm_C`) gave much smaller gains in Regime 1 (`1/20` near-opt) and slightly degraded Regime 2 (`+0.29`, `6/20` vs `7/20`).
- Per-sweep zoom diffs (`_zoom_diff_summary`, OWED gap #2) and `ZoomReader` (`web / shape / line / angle` plus lateral turns onto `orientation`, `seam_stress`, and `scale_tension`, OWED gaps #3 and #4) work directly over the same physical lattice state. On seed 0 of Regime 1, turning from `orientation` to `seam_stress` along row 1 exposes `2.6` and `1.3` of active seam stress under `arm_B` (even though `arm_B`'s `web` zoom looks completely aligned at `coupling_cost = 0.0`), while `arm_D` shifts the web coherently and drops row-1 seam stress to `0.0` everywhere (`E_true = 32.96`).

Not established (scope limits):
- Multi-scale zoom did NOT beat flat single-scale annealing (`arm_A`) in Regime 1 at 64 sites (`arm_A` won `18/20`). When the coarse model is blind to a dominant fine seam, its prior keeps pulling fine backward on over half the seeds (`12/20`), and multi-scale spends 27% of the fixed proposal budget on coarse + mid rings.
- Whether multi-scale zoom overtakes flat annealing at larger lattice sizes (where single-site fine moves can no longer cross domain barriers within budget) is not tested here.
- `arm_E` (`lambda_up = 2.50`) did not trigger catastrophic failure in Regime 2 because 1100 fine proposals on Sweep 0 already melted most bulk sites out of the initial local trap before Sweep 1 handed states upward; testing stronger/colder initial fine traps remains open.
