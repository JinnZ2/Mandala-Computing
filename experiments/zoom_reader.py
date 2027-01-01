"""
Shared ZoomReader interface (Improvement #5).

Addresses Gaps 3 and 4 recorded in Zoom.md:
  - Gap 3: a reader-turnable zoom across four named scales:
      web -> shape -> line -> angle
    Every ZoomReading stamps the zoom level at which the statement was made
    ("Say which zoom a statement was made at. Without it, a reader can't tell
    an angle from a shape") and records what zooming out dropped or zooming in
    revealed.
  - Gap 4: a lateral turn ("onto a different side") at the same zoom level,
    switching basis/side without changing scale.

Three executed adapters share the same interface:
  1. LatticeZoomReader    - reads a solved 3-scale octahedral lattice state
  2. BloomAtlasZoomReader - reads mandala_bloom/concept_atlas.py + bloom_bridge.py
  3. SymbolSetZoomReader  - reads a physical symbol set (demonstrated on the
                            6-symbol wet-rock north-slope winter system)
"""

from __future__ import annotations

import json
import math
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from experiments.zoom_fas_scale_control import (
    K_LUT,
    LatticeInstance,
    _mode_state,
    build_instance,
    compute_scale_tension,
    compute_site_stress,
    compute_true_energy,
    run_arm,
)
from mandala_bloom import bloom_bridge as bb
from mandala_bloom import concept_atlas as ca


ZOOM_LEVELS: Tuple[str, ...] = ("web", "shape", "line", "angle")


@dataclass
class ZoomReading:
    substrate: str
    zoom: str
    side: str
    target: str
    summary: str
    items: List[Dict[str, Any]] = field(default_factory=list)
    dropped_vs_inner: str = ""
    revealed_vs_outer: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ZoomReader(ABC):
    """Base interface for reader-turnable multi-scale and lateral inspection."""

    substrate_name: str = "abstract"
    available_sides: Tuple[str, ...] = ()

    def __init__(self, initial_zoom: str = "web", initial_side: Optional[str] = None):
        if initial_zoom not in ZOOM_LEVELS:
            raise ValueError(f"Unknown zoom '{initial_zoom}'; expected one of {ZOOM_LEVELS}")
        self._zoom_idx = ZOOM_LEVELS.index(initial_zoom)
        if not self.available_sides:
            raise ValueError("Adapter must declare non-empty available_sides")
        if initial_side is None:
            self._side = self.available_sides[0]
        else:
            if initial_side not in self.available_sides:
                raise ValueError(f"Unknown side '{initial_side}'; expected one of {self.available_sides}")
            self._side = initial_side

    @property
    def zoom(self) -> str:
        return ZOOM_LEVELS[self._zoom_idx]

    @property
    def side(self) -> str:
        return self._side

    def set_zoom(self, zoom: str) -> str:
        if zoom not in ZOOM_LEVELS:
            raise ValueError(f"Unknown zoom '{zoom}'; expected one of {ZOOM_LEVELS}")
        self._zoom_idx = ZOOM_LEVELS.index(zoom)
        return self.zoom

    def zoom_in(self) -> str:
        if self._zoom_idx < len(ZOOM_LEVELS) - 1:
            self._zoom_idx += 1
        return self.zoom

    def zoom_out(self) -> str:
        if self._zoom_idx > 0:
            self._zoom_idx -= 1
        return self.zoom

    def turn_side(self, side: str) -> str:
        if side not in self.available_sides:
            raise ValueError(f"Unknown side '{side}'; expected one of {self.available_sides}")
        self._side = side
        return self._side

    @abstractmethod
    def read(self, target: Optional[Any] = None) -> ZoomReading:
        """Return a ZoomReading at the current (zoom, side) for the given target."""


# ---------------------------------------------------------------------------
# Adapter 1: 3-scale octahedral lattice state
# ---------------------------------------------------------------------------

class LatticeZoomReader(ZoomReader):
    """Turnable zoom and lateral reader for an LxL octahedral lattice state."""

    substrate_name = "octahedral_lattice"
    available_sides = ("phase", "seam_stress", "scale_tension")

    def __init__(self, inst: LatticeInstance, x_fine: Sequence[int], x_coarse: Optional[Sequence[int]] = None):
        super().__init__(initial_zoom="web", initial_side="phase")
        self.inst = inst
        self.x_fine = list(x_fine)
        if x_coarse is None:
            self.x_coarse = [
                _mode_state([self.x_fine[i] for i in inst.coarse_members[b]])
                for b in range(inst.M_coarse)
            ]
        else:
            self.x_coarse = list(x_coarse)
        self.x_mid = [
            _mode_state([self.x_fine[i] for i in inst.mid_members[m]])
            for m in range(inst.M_mid)
        ]
        self.stress = compute_site_stress(inst, self.x_fine)
        self.tension = compute_scale_tension(inst, self.x_fine, self.x_coarse)
        self.total_energy = compute_true_energy(inst, self.x_fine)

    def _highest_stress_block(self) -> int:
        best_b, best_v = 0, -1.0
        for b in range(self.inst.M_coarse):
            v = sum(self.stress[i] for i in self.inst.coarse_members[b])
            if v > best_v:
                best_v, best_b = v, b
        return best_b

    def _highest_stress_site(self) -> int:
        return max(range(self.inst.N), key=lambda i: self.stress[i])

    def read(self, target: Optional[Any] = None) -> ZoomReading:
        z = self.zoom
        side = self.side
        inst = self.inst

        if z == "web":
            # All 4x4 coarse blocks together
            block_items = []
            for b in range(inst.M_coarse):
                members = inst.coarse_members[b]
                m_stress = sum(self.stress[i] for i in members) / len(members)
                m_tens = sum(self.tension[i] for i in members) / len(members)
                block_items.append({
                    "coarse_block": b,
                    "macro_state": self.x_coarse[b],
                    "mean_seam_stress": round(m_stress, 4),
                    "mean_scale_tension": round(m_tens, 4),
                })
            if side == "phase":
                counts = {s: self.x_coarse.count(s) for s in sorted(set(self.x_coarse))}
                summary = (
                    f"{inst.L}x{inst.L} {inst.regime} web: E={self.total_energy:.2f} "
                    f"(ref {inst.reference_energy:.2f}), coarse block phase counts={counts}."
                )
            elif side == "seam_stress":
                mean_st = sum(self.stress) / inst.N
                top_b = max(block_items, key=lambda d: d["mean_seam_stress"])
                summary = (
                    f"{inst.L}x{inst.L} web seam_stress: mean={mean_st:.4f}/site; "
                    f"hottest macro-block is block {top_b['coarse_block']} (stress={top_b['mean_seam_stress']:.4f})."
                )
            else:
                mean_tn = sum(self.tension) / inst.N
                disagree_n = sum(1 for v in self.tension if v > 0.0)
                summary = (
                    f"{inst.L}x{inst.L} web scale_tension: mean={mean_tn:.4f}/site; "
                    f"{disagree_n}/{inst.N} fine sites disagree with their coarse macro-block."
                )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"{inst.L}x{inst.L}:{inst.regime}",
                summary=summary,
                items=block_items[:8],
                dropped_vs_inner="Averages over all 16 fine cells inside each 4x4 block; drops internal seam polarity and sub-block defects.",
                revealed_vs_outer="Topmost scale; shows global domain balance across all macro-blocks.",
            )

        if z == "shape":
            b = int(target) if target is not None else self._highest_stress_block()
            members = inst.coarse_members[b]
            mids = sorted(set(inst.mid_of[i] for i in members))
            items = [
                {
                    "mid_block": m,
                    "mid_state": self.x_mid[m],
                    "mean_seam_stress": round(sum(self.stress[i] for i in inst.mid_members[m]) / 4.0, 4),
                    "mean_scale_tension": round(sum(self.tension[i] for i in inst.mid_members[m]) / 4.0, 4),
                }
                for m in mids
            ]
            coherent = sum(1 for i in members if K_LUT[self.x_fine[i]][self.x_coarse[b]] == 0.0)
            if side == "phase":
                summary = (
                    f"Macro-block {b}: coarse state={self.x_coarse[b]}, "
                    f"mid quadrant states={[d['mid_state'] for d in items]}, "
                    f"{coherent}/{len(members)} fine sites axially aligned with coarse."
                )
            elif side == "seam_stress":
                b_st = sum(self.stress[i] for i in members) / len(members)
                summary = (
                    f"Macro-block {b} seam_stress={b_st:.4f}/site; "
                    f"quadrant stresses={[d['mean_seam_stress'] for d in items]}."
                )
            else:
                b_tn = sum(self.tension[i] for i in members) / len(members)
                summary = (
                    f"Macro-block {b} scale_tension={b_tn:.4f}/site; "
                    f"quadrant tensions={[d['mean_scale_tension'] for d in items]}."
                )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"coarse_block:{b}",
                summary=summary,
                items=items,
                dropped_vs_inner="Collapses 4-bond inter-block seam lines into per-quadrant averages.",
                revealed_vs_outer="Exposes internal sub-block fragmentation that the web-level macro_state hides.",
            )

        if z == "line":
            # A seam boundary incident to block b (target can be (b, b2) or block b)
            if isinstance(target, (tuple, list)) and len(target) == 2:
                b1, b2 = int(target[0]), int(target[1])
                seam_edges = [e for e in inst.coarse_seam_edges[b1] if inst.coarse_of[e[1]] == b2]
            else:
                b1 = int(target) if target is not None else self._highest_stress_block()
                # Pick neighboring coarse block with highest seam frustration
                by_nb: Dict[int, List[Tuple[int, int, float, bool]]] = {}
                for e in inst.coarse_seam_edges[b1]:
                    by_nb.setdefault(inst.coarse_of[e[1]], []).append(e)
                b2 = max(
                    by_nb.keys(),
                    key=lambda nb: sum(
                        w * (1.0 - K_LUT[self.x_fine[i]][self.x_fine[j]]) if anti
                        else w * K_LUT[self.x_fine[i]][self.x_fine[j]]
                        for i, j, w, anti in by_nb[nb]
                    ),
                )
                seam_edges = by_nb[b2]

            items = []
            total_seam_e = 0.0
            for i, j, w, anti in seam_edges:
                k = K_LUT[self.x_fine[i]][self.x_fine[j]]
                be = w * (1.0 - k) if anti else w * k
                total_seam_e += be
                items.append({
                    "site_in": i,
                    "site_out": j,
                    "state_in": self.x_fine[i],
                    "state_out": self.x_fine[j],
                    "anti_seam": anti,
                    "bond_energy": round(be, 4),
                    "tension_in": round(self.tension[i], 4),
                })
            if side == "phase":
                summary = (
                    f"Seam line block {b1} (state {self.x_coarse[b1]}) <-> block {b2} (state {self.x_coarse[b2]}): "
                    f"{len(items)} crossing bonds, pairs={[(d['state_in'], d['state_out']) for d in items]}."
                )
            elif side == "seam_stress":
                summary = (
                    f"Seam line block {b1} <-> block {b2}: total bond energy={total_seam_e:.4f} "
                    f"across {len(items)} bonds (anti={items[0]['anti_seam'] if items else False})."
                )
            else:
                mean_t = sum(d["tension_in"] for d in items) / max(len(items), 1)
                summary = (
                    f"Seam line block {b1} <-> block {b2}: mean boundary scale_tension={mean_t:.4f} "
                    f"on block {b1} side."
                )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"seam:{b1}-{b2}",
                summary=summary,
                items=items,
                dropped_vs_inner="Shows the crossing seam bonds without listing each site's other 3 interior neighbors.",
                revealed_vs_outer="Separates which exact boundary edge between two shapes carries the frustration.",
            )

        # z == "angle"
        site = int(target) if target is not None else self._highest_stress_site()
        si = self.x_fine[site]
        cb = inst.coarse_of[site]
        bond_items = []
        for j, w, anti in inst.nbrs[site]:
            k = K_LUT[si][self.x_fine[j]]
            be = w * (1.0 - k) if anti else w * k
            bond_items.append({
                "neighbor": j,
                "neighbor_state": self.x_fine[j],
                "same_coarse_block": inst.coarse_of[j] == cb,
                "anti": anti,
                "bond_energy": round(be, 4),
            })
        # Best single-site state flip
        best_s, best_de = si, 0.0
        for cand in range(8):
            if cand == si:
                continue
            de = inst.h_fine[site][cand] - inst.h_fine[site][si]
            for j, w, anti in inst.nbrs[site]:
                sj = self.x_fine[j]
                de += w * (K_LUT[si][sj] - K_LUT[cand][sj]) if anti else w * (K_LUT[cand][sj] - K_LUT[si][sj])
            if de < best_de:
                best_de, best_s = de, cand

        if side == "phase":
            summary = (
                f"Site {site} (block {cb}): state={si}, coarse_state={self.x_coarse[cb]}, "
                f"best single-site flip -> {best_s} (dE={best_de:+.4f})."
            )
        elif side == "seam_stress":
            summary = (
                f"Site {site}: incident bond stress={self.stress[site]:.4f} "
                f"across {len(bond_items)} bonds; best local dE={best_de:+.4f}."
            )
        else:
            summary = (
                f"Site {site}: scale_tension={self.tension[site]:.4f} "
                f"(site state={si} vs block {cb} macro state={self.x_coarse[cb]})."
            )
        return ZoomReading(
            substrate=self.substrate_name,
            zoom=z,
            side=side,
            target=f"site:{site}",
            summary=summary,
            items=bond_items,
            dropped_vs_inner="Finest scale; drops multi-site collective moves needed to flip a whole block.",
            revealed_vs_outer="Exposes all 4 local bonds and the exact single-site flip gradient at one vertex.",
        )


# ---------------------------------------------------------------------------
# Adapter 2: mandala_bloom Concept Atlas + Learned Geometry
# ---------------------------------------------------------------------------

def _plain_concept(token: str) -> str:
    """Map an atlas concept token to its plain-English label without emojis."""
    return ca.EMOJI_MAP.get(token, f"concept_{ord(token[0])}")


class BloomAtlasZoomReader(ZoomReader):
    """Turnable zoom and lateral reader for mandala_bloom concept_atlas + bloom_bridge."""

    substrate_name = "mandala_bloom_atlas"
    available_sides = ("atlas_similarity", "glyph_route", "learned_geometry")

    def __init__(self, seed: int = 0):
        super().__init__(initial_zoom="web", initial_side="atlas_similarity")
        self.entries = list(ca.ENTRIES)
        self.sim_matrix = ca.similarity(self.entries)
        self.dist_matrix = ca.target_distance(self.entries)
        self.geom = bb.learn_atlas_geometry(seed=seed)
        self.by_id = {e.entry_id: e for e in self.entries}

    def _entry_index(self, entry_id: str) -> int:
        for idx, e in enumerate(self.entries):
            if e.entry_id == entry_id:
                return idx
        raise KeyError(f"Unknown atlas entry_id: {entry_id}")

    def read(self, target: Optional[Any] = None) -> ZoomReading:
        z = self.zoom
        side = self.side

        if z == "web":
            pairs = []
            for i in range(len(self.entries)):
                for j in range(i + 1, len(self.entries)):
                    ei, ej = self.entries[i], self.entries[j]
                    sim = float(self.sim_matrix[i, j])
                    td = float(self.dist_matrix[i, j])
                    tc = float(self.geom.transition_cost(i, j))
                    shared = sorted(_plain_concept(c) for c in set(ei.concept_path) & set(ej.concept_path))
                    pairs.append({
                        "pair": f"{ei.entry_id}-{ej.entry_id}",
                        "names": [ei.name, ej.name],
                        "modes": [ei.mode, ej.mode],
                        "similarity": round(sim, 4),
                        "target_distance": round(td, 4),
                        "learned_transition_cost": round(tc, 4),
                        "shared_concepts": shared,
                    })
            closest = max(pairs, key=lambda d: d["similarity"])
            farthest = min(pairs, key=lambda d: d["similarity"])
            if side == "atlas_similarity":
                summary = (
                    f"Atlas web ({len(self.entries)} entries, {len(ca.CONCEPTS)} concepts): "
                    f"closest pair is {closest['pair']} (sim={closest['similarity']}, shared={closest['shared_concepts']}); "
                    f"most distant is {farthest['pair']} (sim={farthest['similarity']})."
                )
            elif side == "glyph_route":
                route_lens = {e.entry_id: len(bb.path_to_glyphs(e)) for e in self.entries}
                summary = (
                    f"Atlas web glyph routes: glyph counts per entry={route_lens}; "
                    f"mode split={{logic:2, intuition:1, analogy:1}}."
                )
            else:
                mean_distort = sum(abs(p["learned_transition_cost"] - p["target_distance"]) for p in pairs) / len(pairs)
                summary = (
                    f"Atlas web learned geometry (dim={self.geom.dim}): mean |transition_cost - target_distance|={mean_distort:.4f}; "
                    f"min transition_cost={min(p['learned_transition_cost'] for p in pairs):.4f}, "
                    f"max={max(p['learned_transition_cost'] for p in pairs):.4f}."
                )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target="all_entries",
                summary=summary,
                items=pairs,
                dropped_vs_inner="Treats each entry as a single point; drops the order of steps inside each concept path.",
                revealed_vs_outer="Topmost scale; shows which cross-domain entries look alike at the web view (e.g. 0001 and 0011 sharing 5 concepts).",
            )

        if z == "shape":
            eid = str(target) if target is not None else self.entries[0].entry_id
            e = self.by_id[eid]
            idx = self._entry_index(eid)
            plain_path = [_plain_concept(c) for c in e.concept_path]
            items = [
                {"step": k, "concept": plain_path[k], "concept_id": int(e.concept_ids[k])}
                for k in range(len(plain_path))
            ]
            if side == "atlas_similarity":
                sims = {
                    self.entries[j].entry_id: round(float(self.sim_matrix[idx, j]), 4)
                    for j in range(len(self.entries)) if j != idx
                }
                summary = f"Entry {eid} '{e.name}' (mode={e.mode}, {len(plain_path)} concepts): similarities={sims}."
            elif side == "glyph_route":
                num_obj = bb.path_to_number(e)
                num_val = getattr(num_obj, "value", str(num_obj))
                summary = (
                    f"Entry {eid} '{e.name}': glyph path length={len(bb.path_to_glyphs(e))}, "
                    f"bridge encoding={num_val}, path={' -> '.join(plain_path)}."
                )
            else:
                pos = [round(float(v), 4) for v in self.geom.positions[e]]
                summary = f"Entry {eid} '{e.name}': learned embedding coordinates={pos}."
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"entry:{eid}",
                summary=summary,
                items=items,
                dropped_vs_inner="Shows one entry's own sequence without contrasting individual step-by-step differences against a second entry.",
                revealed_vs_outer="Restores the ordered concept sequence and reasoning mode dropped by web-level pairwise distances.",
            )

        if z == "line":
            if isinstance(target, (tuple, list)) and len(target) == 2:
                e1, e2 = self.by_id[str(target[0])], self.by_id[str(target[1])]
            else:
                e1, e2 = self.entries[0], self.entries[3]  # 0001 vs 0011 (high overlap, different mode)
            i1, i2 = self._entry_index(e1.entry_id), self._entry_index(e2.entry_id)
            s1 = set(_plain_concept(c) for c in e1.concept_path)
            s2 = set(_plain_concept(c) for c in e2.concept_path)
            shared = sorted(s1 & s2)
            only_1 = sorted(s1 - s2)
            only_2 = sorted(s2 - s1)
            items = [
                {"relation": "shared", "concepts": shared},
                {"relation": f"only_in_{e1.entry_id}", "concepts": only_1},
                {"relation": f"only_in_{e2.entry_id}", "concepts": only_2},
            ]
            if side == "atlas_similarity":
                summary = (
                    f"Line {e1.entry_id} ('{e1.name}', {e1.mode}) <-> {e2.entry_id} ('{e2.name}', {e2.mode}): "
                    f"sim={float(self.sim_matrix[i1, i2]):.4f}, shared={len(shared)}, unique={len(only_1)}+{len(only_2)}."
                )
            elif side == "glyph_route":
                g1, g2 = set(bb.path_to_glyphs(e1)), set(bb.path_to_glyphs(e2))
                summary = (
                    f"Line {e1.entry_id} <-> {e2.entry_id}: shared glyph symbols={len(g1 & g2)}, "
                    f"entry-specific glyphs={len(g1 - g2)} and {len(g2 - g1)}."
                )
            else:
                summary = (
                    f"Line {e1.entry_id} <-> {e2.entry_id}: target_distance={float(self.dist_matrix[i1, i2]):.4f} "
                    f"vs learned transition_cost={float(self.geom.transition_cost(i1, i2)):.4f}."
                )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"pair:{e1.entry_id}-{e2.entry_id}",
                summary=summary,
                items=items,
                dropped_vs_inner="Compares concept sets along the bridge without zooming into one concept's local role inside each entry.",
                revealed_vs_outer="Shows what the web-level high similarity between two entries dropped (e.g. logic vs analogy mode and unique concepts).",
            )

        # z == "angle": one individual concept across the atlas
        concept_name = str(target) if target is not None else "interconnection"
        matching_entries = []
        for e in self.entries:
            plain = [_plain_concept(c) for c in e.concept_path]
            if concept_name in plain:
                pos_idx = plain.index(concept_name)
                prev_c = plain[pos_idx - 1] if pos_idx > 0 else "START"
                next_c = plain[pos_idx + 1] if pos_idx + 1 < len(plain) else "END"
                matching_entries.append({
                    "entry_id": e.entry_id,
                    "entry_name": e.name,
                    "mode": e.mode,
                    "step_index": pos_idx,
                    "local_context": f"{prev_c} -> {concept_name} -> {next_c}",
                })
        if side == "atlas_similarity":
            summary = (
                f"Concept '{concept_name}': appears in {len(matching_entries)}/{len(self.entries)} entries "
                f"({[m['entry_id'] for m in matching_entries]})."
            )
        elif side == "glyph_route":
            summary = (
                f"Concept '{concept_name}' local routes: "
                + "; ".join(f"{m['entry_id']}: {m['local_context']}" for m in matching_entries)
                + "."
            )
        else:
            e_indices = [self._entry_index(m["entry_id"]) for m in matching_entries]
            if len(e_indices) >= 2:
                costs = [
                    self.geom.transition_cost(e_indices[a], e_indices[b])
                    for a in range(len(e_indices))
                    for b in range(a + 1, len(e_indices))
                ]
                mean_c = sum(costs) / len(costs)
            else:
                mean_c = 0.0
            summary = (
                f"Concept '{concept_name}': mean learned transition_cost among host entries={mean_c:.4f}."
            )
        return ZoomReading(
            substrate=self.substrate_name,
            zoom=z,
            side=side,
            target=f"concept:{concept_name}",
            summary=summary,
            items=matching_entries,
            dropped_vs_inner="Finest scale in atlas; drops the prose story text behind each entry.",
            revealed_vs_outer="Shows how the same concept sits between different neighbors in different reasoning modes.",
        )


# ---------------------------------------------------------------------------
# Adapter 3: Physical Symbol Set (Wet Rock on a North Slope Going Into Winter)
# ---------------------------------------------------------------------------

WET_ROCK_NORTH_SLOPE_SET: Dict[str, Any] = {
    "name": "wet_rock_north_slope_winter",
    "description": "Six-symbol physical system for wet rock on a north slope entering winter with lichen, moss, and roots.",
    "clusters": {
        "frost_weathering": ["COOL", "FREEZE", "DRAW", "WEDGE"],
        "living_persistence": ["SOAK", "LIVE", "COOL"],
    },
    "symbols": {
        "COOL": {
            "quantity": "net surface heat loss",
            "units": "W/m^2",
            "threshold": "T_surface drops below 273.15 K while sky-view radiative + convective loss exceeds ground conduction",
            "energy_flow": "Net outgoing longwave + convective flux; north slope cuts incoming solar gain.",
            "phase_threshold": "Drives surface and pore water across 0 C freezing boundary.",
            "structural_work": "Thermal contraction (~1e-5 K^-1) prestresses microcracks.",
            "living_budget": "Lowers metabolic rate and triggers winter dormancy or cryoprotection.",
        },
        "FREEZE": {
            "quantity": "liquid-to-ice phase transition in rock pores and films",
            "units": "J/kg (L_f = 3.34e5 J/kg), dV/V = +0.09",
            "threshold": "T <= 273.15 K - dT_Gibbs_Thomson(r_pore) inside capillaries",
            "energy_flow": "Releases 334 kJ/kg latent heat, buffering cooling rate at the freezing front.",
            "phase_threshold": "Smaller pores freeze colder than large pores (Gibbs-Thomson depression).",
            "structural_work": "9% volume expansion in confined water builds hydraulic/crystallization pressure.",
            "living_budget": "Extracellular freezing dehydrates cells; lichen and moss rely on desiccation tolerance.",
        },
        "DRAW": {
            "quantity": "cryosuction / capillary water migration toward freezing front",
            "units": "Pa (suction gradient ~1.2 MPa/K below 273.15 K)",
            "threshold": "Unfrozen film continuity in pores connecting wet interior to sub-zero ice lens",
            "energy_flow": "Carries sensible + latent heat flux with migrating liquid water.",
            "phase_threshold": "Operates in the sub-zero unfrozen film window (roughly -0.5 C to -10 C).",
            "structural_work": "Feeds growing ice lenses inside cracks (segregation ice), exceeding closed-pore expansion.",
            "living_budget": "Pulls liquid water away from surface moss mats and fine root tips.",
        },
        "WEDGE": {
            "quantity": "tensile fracture opening by ice + root expansion",
            "units": "MPa (rock tensile strength sigma_t ~ 3-15 MPa)",
            "threshold": "P_ice + P_root > sigma_t at crack tip (mode-I stress intensity K_I > K_Ic)",
            "energy_flow": "Converts phase-change / osmotic free energy into new rock surface energy (J/m^2).",
            "phase_threshold": "Peaks during repeated freeze-thaw cycling across the 0 C boundary.",
            "structural_work": "Irreversibly widens fissures, creating fresh mineral surface and deeper water traps.",
            "living_budget": "Opens protected micro-habitats for root anchoring and moss rhizoids.",
        },
        "SOAK": {
            "quantity": "water retention in moss/lichen mat and porous rock skin",
            "units": "kg_water / m^2 (moss holds 5-20x dry mass)",
            "threshold": "Water potential Psi_mat > Psi_rock_pore keeps boundary wet between storms",
            "energy_flow": "High heat capacity of held water (4184 J/(kg*K)) damps diurnal temperature swings.",
            "phase_threshold": "Delays initial freeze via thermal mass, then supplies water reservoir for DRAW.",
            "structural_work": "Keeps surface fractures saturated so FREEZE occurs near full saturation.",
            "living_budget": "Sets the hydration window during which lichen and moss can photosynthesize.",
        },
        "LIVE": {
            "quantity": "net biological carbon + turgor maintenance under cold/wet stress",
            "units": "umol_CO2 / (m^2*s), osmotic potential MPa",
            "threshold": "Photosynthetic gain during unfrozen light windows >= winter respiration + repair cost",
            "energy_flow": "Captures low-angle diffuse light on the north slope; dissipates respiration heat.",
            "phase_threshold": "Active above ~-5 C for hydrated lichen/moss; roots suspend growth near 0-2 C.",
            "structural_work": "Organic acids from lichen + root turgor slowly weather and pry crack walls.",
            "living_budget": "Survives winter by trading rapid growth for freeze-desiccation tolerance.",
        },
    },
    "couplings": [
        {
            "src": "COOL", "dst": "FREEZE",
            "mechanism": "Heat extraction crosses pore freezing point.",
            "reversible": True,
            "dominant_side": "energy_flow",
        },
        {
            "src": "FREEZE", "dst": "DRAW",
            "mechanism": "Ice-water chemical potential gradient pulls unfrozen film water toward the freezing front (~1.2 MPa/K).",
            "reversible": True,
            "dominant_side": "phase_threshold",
        },
        {
            "src": "DRAW", "dst": "WEDGE",
            "mechanism": "Segregation ice lens growth raises crack pressure past rock tensile strength.",
            "reversible": False,
            "dominant_side": "structural_work",
        },
        {
            "src": "WEDGE", "dst": "SOAK",
            "mechanism": "Widened fissures trap more meltwater and organic debris in subsequent cycles (positive feedback).",
            "reversible": False,
            "dominant_side": "structural_work",
        },
        {
            "src": "SOAK", "dst": "FREEZE",
            "mechanism": "Retained water raises thermal mass (slowing initial drop) while guaranteeing high saturation when freeze hits.",
            "reversible": True,
            "dominant_side": "energy_flow",
        },
        {
            "src": "SOAK", "dst": "LIVE",
            "mechanism": "Mat hydration enables brief diffuse-light carbon fixation before hard freeze.",
            "reversible": True,
            "dominant_side": "living_budget",
        },
        {
            "src": "LIVE", "dst": "WEDGE",
            "mechanism": "Root expansion and lichen acid etching pre-weaken crack tips before winter ice loads them.",
            "reversible": False,
            "dominant_side": "living_budget",
        },
    ],
}


class SymbolSetZoomReader(ZoomReader):
    """Turnable zoom and lateral reader for physical symbol sets."""

    substrate_name = "physical_symbol_set"
    available_sides = ("energy_flow", "phase_threshold", "structural_work", "living_budget")

    def __init__(self, symbol_set: Optional[Dict[str, Any]] = None):
        super().__init__(initial_zoom="web", initial_side="energy_flow")
        self.data = symbol_set if symbol_set is not None else WET_ROCK_NORTH_SLOPE_SET
        self.symbols = self.data["symbols"]
        self.couplings = self.data["couplings"]
        self.clusters = self.data["clusters"]

    def read(self, target: Optional[Any] = None) -> ZoomReading:
        z = self.zoom
        side = self.side

        if z == "web":
            irrev = [f"{c['src']}->{c['dst']}" for c in self.couplings if not c["reversible"]]
            side_edges = [f"{c['src']}->{c['dst']}" for c in self.couplings if c["dominant_side"] == side]
            items = [
                {"symbol": sym, "quantity": info["quantity"], side: info[side]}
                for sym, info in self.symbols.items()
            ]
            summary = (
                f"Symbol web '{self.data['name']}' ({len(self.symbols)} symbols, {len(self.couplings)} couplings): "
                f"irreversible ratchets={irrev}; couplings led by {side}={side_edges}."
            )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=self.data["name"],
                summary=summary,
                items=items,
                dropped_vs_inner="Compresses multi-step mechanisms into graph connectivity; drops numeric thresholds inside each symbol.",
                revealed_vs_outer="Topmost scale; exposes the closed winter weathering ratchet COOL->FREEZE->DRAW->WEDGE->SOAK->FREEZE.",
            )

        if z == "shape":
            cname = str(target) if target is not None else "frost_weathering"
            members = self.clusters[cname]
            internal = [c for c in self.couplings if c["src"] in members and c["dst"] in members]
            items = [
                {"symbol": s, "units": self.symbols[s]["units"], side: self.symbols[s][side]}
                for s in members
            ]
            summary = (
                f"Cluster '{cname}' ({members}) viewed from {side}: "
                f"{len(internal)} internal couplings ({[c['src'] + '->' + c['dst'] for c in internal]})."
            )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"cluster:{cname}",
                summary=summary,
                items=items,
                dropped_vs_inner="Summarizes cluster members without isolating a single edge's causal trigger.",
                revealed_vs_outer="Separates abiotic frost-fracture dynamics from living persistence while showing shared boundary symbols (COOL, SOAK).",
            )

        if z == "line":
            if isinstance(target, (tuple, list)) and len(target) == 2:
                src, dst = str(target[0]), str(target[1])
                match = [c for c in self.couplings if c["src"] == src and c["dst"] == dst]
                edge = match[0] if match else self.couplings[0]
            else:
                # Default to first edge whose dominant_side matches current side, else first edge
                match = [c for c in self.couplings if c["dominant_side"] == side]
                edge = match[0] if match else self.couplings[0]
            src_info = self.symbols[edge["src"]]
            dst_info = self.symbols[edge["dst"]]
            items = [
                {"role": "source", "symbol": edge["src"], "units": src_info["units"], side: src_info[side]},
                {"role": "target", "symbol": edge["dst"], "units": dst_info["units"], side: dst_info[side]},
            ]
            summary = (
                f"Coupling {edge['src']} -> {edge['dst']} (reversible={edge['reversible']}, "
                f"dominant_side={edge['dominant_side']}): {edge['mechanism']}"
            )
            return ZoomReading(
                substrate=self.substrate_name,
                zoom=z,
                side=side,
                target=f"coupling:{edge['src']}->{edge['dst']}",
                summary=summary,
                items=items,
                dropped_vs_inner="Focuses on one directed transfer without listing the other branches leaving each endpoint.",
                revealed_vs_outer="Pinpoints whether a specific link is reversible (phase/heat) or an irreversible ratchet (fracture).",
            )

        # z == "angle": single symbol
        sym = str(target) if target is not None else "WEDGE"
        info = self.symbols[sym]
        inc = [c["src"] for c in self.couplings if c["dst"] == sym]
        out = [c["dst"] for c in self.couplings if c["src"] == sym]
        items = [
            {"field": "quantity", "value": info["quantity"]},
            {"field": "units", "value": info["units"]},
            {"field": "threshold", "value": info["threshold"]},
            {"field": side, "value": info[side]},
            {"field": "inputs", "value": inc},
            {"field": "outputs", "value": out},
        ]
        summary = (
            f"Symbol {sym} ({info['quantity']}, {info['units']}) from side '{side}': "
            f"{info[side]} Threshold: {info['threshold']}."
        )
        return ZoomReading(
            substrate=self.substrate_name,
            zoom=z,
            side=side,
            target=f"symbol:{sym}",
            summary=summary,
            items=items,
            dropped_vs_inner="Finest scale in the 6-symbol system; drops mineral-specific crystal anisotropy below the symbol level.",
            revealed_vs_outer="Names the exact SI units and physical threshold required for the symbol to fire.",
        )


def run_demo() -> Dict[str, Any]:
    """Execute all three ZoomReader adapters across all 4 zooms and multiple lateral sides."""
    # 1. Lattice adapter on a solved 16x16 fine_seam_constrained state (arm_G_zoom_fas_lateral, seed 0)
    inst = build_instance(16, "fine_seam_constrained", seed=0)
    import random
    init_rng = random.Random(0 * 7919 + 16 * 53)
    init_fine = [init_rng.randrange(8) for _ in range(inst.N)]
    # Re-run to capture full x_fine cleanly via internal call
    # Use small helper: run_arm returns final_energy; let's solve directly for full x_fine
    x_fine = list(init_fine)
    from experiments.zoom_fas_scale_control import anneal_generic
    anneal_generic(
        x_fine, inst.nbrs, inst.h_fine,
        n_steps=48 * inst.N, t_start=3.2, t_end=0.05,
        rng=random.Random(101), lateral_mode="stress", lateral_beta=0.65,
    )
    lat_reader = LatticeZoomReader(inst, x_fine)
    lat_readings = []
    for z in ZOOM_LEVELS:
        lat_reader.set_zoom(z)
        for s in ("phase", "seam_stress", "scale_tension"):
            lat_reader.turn_side(s)
            lat_readings.append(lat_reader.read().to_dict())

    # 2. mandala_bloom Concept Atlas adapter
    bloom_reader = BloomAtlasZoomReader(seed=0)
    bloom_readings = []
    bloom_targets = {"web": None, "shape": "0001", "line": ("0001", "0011"), "angle": "interconnection"}
    for z in ZOOM_LEVELS:
        bloom_reader.set_zoom(z)
        for s in ("atlas_similarity", "glyph_route", "learned_geometry"):
            bloom_reader.turn_side(s)
            bloom_readings.append(bloom_reader.read(target=bloom_targets[z]).to_dict())

    # 3. Physical Symbol Set adapter (wet rock north slope)
    sym_reader = SymbolSetZoomReader()
    sym_readings = []
    sym_targets = {"web": None, "shape": "frost_weathering", "line": ("DRAW", "WEDGE"), "angle": "WEDGE"}
    for z in ZOOM_LEVELS:
        sym_reader.set_zoom(z)
        for s in ("energy_flow", "phase_threshold", "structural_work", "living_budget"):
            sym_reader.turn_side(s)
            sym_readings.append(sym_reader.read(target=sym_targets[z]).to_dict())

    return {
        "zoom_levels": list(ZOOM_LEVELS),
        "adapters": {
            "octahedral_lattice": {
                "sides": list(lat_reader.available_sides),
                "readings_count": len(lat_readings),
                "readings": lat_readings,
            },
            "mandala_bloom_atlas": {
                "sides": list(bloom_reader.available_sides),
                "readings_count": len(bloom_readings),
                "readings": bloom_readings,
            },
            "physical_symbol_set": {
                "sides": list(sym_reader.available_sides),
                "readings_count": len(sym_readings),
                "readings": sym_readings,
            },
        },
    }


if __name__ == "__main__":
    demo = run_demo()
    out_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "zoom_reader_demo_results.json",
    )
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(demo, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"Wrote {out_path}")
    for name, block in demo["adapters"].items():
        print(f"\n[{name}] {block['readings_count']} readings across sides {block['sides']}:")
        # Print one sample reading per zoom level
        seen = set()
        for r in block["readings"]:
            if r["zoom"] not in seen:
                seen.add(r["zoom"])
                print(f"  zoom={r['zoom']:5s} side={r['side']:17s} | {r['summary']}")
