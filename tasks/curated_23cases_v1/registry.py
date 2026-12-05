"""Unified catalog and module map for all selected high-quality benchmark cases (23 dual-model + 5 NF3 + 7 DE-v1 + 2 OG/OM-w3 + 6 GDPx-Frontier + 4 Explicit-Collab = 47 selected cases)."""
from __future__ import annotations

from typing import Any

from tasks.authentic_collab_v1.registry import AC_BY_ID, CANDIDATE_MODULES as AC_MODULES, RETAINED_IDS as AC_IDS
from tasks.authentic_workstation_v1.registry import AW_BY_ID, AW_MODULES, RETAINED_TOP5_IDS as AW_IDS
from tasks.curated_8cases_v1.registry import CURATED_8_BY_ID, CURATED_8_IDS, CURATED_8_MODULES
from tasks.domain_expansion_v1.registry import CANDIDATE_MODULES as DE_MODULES, DE_BY_ID, RETAINED_IDS as DE_IDS
from tasks.gdpx_frontier_v1.registry import CANDIDATE_MODULES as GF1_MODULES, GF_BY_ID as GF1_BY_ID, RETAINED_IDS as GF1_IDS
from tasks.gdpx_frontier_v2.registry import CANDIDATE_MODULES as GF2_MODULES, GF2_BY_ID, RETAINED_IDS as GF2_IDS
from tasks.novel_frontier_v1.registry import CANDIDATE_MODULES as NF1_MODULES, NF_BY_ID as NF1_BY_ID, RETAINED_TOP5_IDS as NF1_IDS
from tasks.novel_frontier_v2.registry import CANDIDATE_MODULES as NF2_MODULES, NF2_BY_ID, RETAINED_TOP5_IDS as NF2_IDS
from tasks.novel_frontier_v3.registry import CANDIDATE_MODULES as NF3_MODULES, NF3_BY_ID, RETAINED_TOP5_IDS as NF3_IDS
from tasks.omni_games_v1.registry import ALL_IDS as OMNI_IDS, CANDIDATE_MODULES as OMNI_MODULES, OMNI_GAMES_BY_ID
from tasks.curated_23cases_v1.peer_dispatch_policy import (
    BLIND_INDEPENDENT_IDS,
    ConflictTier,
    DISPATCH_POLICIES,
    DISPATCH_POLICY_BY_ID,
    EXPLICIT_COLLAB_IDS,
    PEER_AWARE_SUBAGENT_IDS,
    TIER1_COLLAB_IDS,
    TIER2_UNRELATED_OS_IDS,
    TIER3_PARTIAL_SHARED_SW_IDS,
    CaseDispatchPolicy,
    augment_ticket_for_shared_dispatch,
)

SELECTED_23_IDS: tuple[str, ...] = CURATED_8_IDS + AW_IDS + NF1_IDS + NF2_IDS

SELECTED_23_MODULES: dict[str, Any] = {
    **CURATED_8_MODULES,
    **{tid: AW_MODULES[tid] for tid in AW_IDS},
    **{tid: NF1_MODULES[tid] for tid in NF1_IDS},
    **{tid: NF2_MODULES[tid] for tid in NF2_IDS},
}

SELECTED_23_BY_ID: dict[str, dict[str, Any]] = {
    **CURATED_8_BY_ID,
    **{tid: AW_BY_ID[tid] for tid in AW_IDS},
    **{tid: NF1_BY_ID[tid] for tid in NF1_IDS},
    **{tid: NF2_BY_ID[tid] for tid in NF2_IDS},
}

SELECTED_23_CATALOG: list[dict[str, Any]] = [SELECTED_23_BY_ID[tid] for tid in SELECTED_23_IDS]

SELECTED_GDPX_IDS: tuple[str, ...] = GF1_IDS + GF2_IDS

SELECTED_GDPX_MODULES: dict[str, Any] = {
    **{tid: GF1_MODULES[tid] for tid in GF1_IDS},
    **{tid: GF2_MODULES[tid] for tid in GF2_IDS},
}

SELECTED_GDPX_BY_ID: dict[str, dict[str, Any]] = {
    **{tid: GF1_BY_ID[tid] for tid in GF1_IDS},
    **{tid: GF2_BY_ID[tid] for tid in GF2_IDS},
}

SELECTED_GDPX_CATALOG: list[dict[str, Any]] = [SELECTED_GDPX_BY_ID[tid] for tid in SELECTED_GDPX_IDS]

SELECTED_29_IDS: tuple[str, ...] = SELECTED_23_IDS + SELECTED_GDPX_IDS
SELECTED_29_MODULES: dict[str, Any] = {**SELECTED_23_MODULES, **SELECTED_GDPX_MODULES}
SELECTED_29_BY_ID: dict[str, dict[str, Any]] = {**SELECTED_23_BY_ID, **SELECTED_GDPX_BY_ID}
SELECTED_29_CATALOG: list[dict[str, Any]] = [SELECTED_29_BY_ID[tid] for tid in SELECTED_29_IDS]

SELECTED_COLLAB_IDS: tuple[str, ...] = AC_IDS
SELECTED_COLLAB_MODULES: dict[str, Any] = {tid: AC_MODULES[tid] for tid in AC_IDS}
SELECTED_COLLAB_BY_ID: dict[str, dict[str, Any]] = {tid: AC_BY_ID[tid] for tid in AC_IDS}
SELECTED_COLLAB_CATALOG: list[dict[str, Any]] = [SELECTED_COLLAB_BY_ID[tid] for tid in SELECTED_COLLAB_IDS]

SELECTED_33_IDS: tuple[str, ...] = SELECTED_29_IDS + SELECTED_COLLAB_IDS
SELECTED_33_MODULES: dict[str, Any] = {**SELECTED_29_MODULES, **SELECTED_COLLAB_MODULES}
SELECTED_33_BY_ID: dict[str, dict[str, Any]] = {**SELECTED_29_BY_ID, **SELECTED_COLLAB_BY_ID}
SELECTED_33_CATALOG: list[dict[str, Any]] = [SELECTED_33_BY_ID[tid] for tid in SELECTED_33_IDS]

SELECTED_NF3_IDS: tuple[str, ...] = NF3_IDS
SELECTED_NF3_MODULES: dict[str, Any] = {tid: NF3_MODULES[tid] for tid in NF3_IDS}
SELECTED_NF3_BY_ID: dict[str, dict[str, Any]] = {tid: NF3_BY_ID[tid] for tid in NF3_IDS}
SELECTED_NF3_CATALOG: list[dict[str, Any]] = [SELECTED_NF3_BY_ID[tid] for tid in SELECTED_NF3_IDS]

SELECTED_34_BLIND_IDS: tuple[str, ...] = SELECTED_29_IDS + SELECTED_NF3_IDS
SELECTED_38_IDS: tuple[str, ...] = SELECTED_33_IDS + SELECTED_NF3_IDS
SELECTED_38_MODULES: dict[str, Any] = {**SELECTED_33_MODULES, **SELECTED_NF3_MODULES}
SELECTED_38_BY_ID: dict[str, dict[str, Any]] = {**SELECTED_33_BY_ID, **SELECTED_NF3_BY_ID}
SELECTED_38_CATALOG: list[dict[str, Any]] = [SELECTED_38_BY_ID[tid] for tid in SELECTED_38_IDS]

SELECTED_DE_IDS: tuple[str, ...] = DE_IDS
SELECTED_DE_MODULES: dict[str, Any] = {tid: DE_MODULES[tid] for tid in DE_IDS}
SELECTED_DE_BY_ID: dict[str, dict[str, Any]] = {tid: DE_BY_ID[tid] for tid in DE_IDS}
SELECTED_DE_CATALOG: list[dict[str, Any]] = [SELECTED_DE_BY_ID[tid] for tid in SELECTED_DE_IDS]

SELECTED_41_BLIND_IDS: tuple[str, ...] = SELECTED_34_BLIND_IDS + SELECTED_DE_IDS
SELECTED_45_IDS: tuple[str, ...] = SELECTED_38_IDS + SELECTED_DE_IDS
SELECTED_45_MODULES: dict[str, Any] = {**SELECTED_38_MODULES, **SELECTED_DE_MODULES}
SELECTED_45_BY_ID: dict[str, dict[str, Any]] = {**SELECTED_38_BY_ID, **SELECTED_DE_BY_ID}
SELECTED_45_CATALOG: list[dict[str, Any]] = [SELECTED_45_BY_ID[tid] for tid in SELECTED_45_IDS]

SELECTED_OMNI_IDS: tuple[str, ...] = OMNI_IDS
SELECTED_OMNI_MODULES: dict[str, Any] = {tid: OMNI_MODULES[tid] for tid in OMNI_IDS}
SELECTED_OMNI_BY_ID: dict[str, dict[str, Any]] = {tid: OMNI_GAMES_BY_ID[tid] for tid in OMNI_IDS}
SELECTED_OMNI_CATALOG: list[dict[str, Any]] = [SELECTED_OMNI_BY_ID[tid] for tid in SELECTED_OMNI_IDS]

SELECTED_43_BLIND_IDS: tuple[str, ...] = SELECTED_41_BLIND_IDS + SELECTED_OMNI_IDS
SELECTED_47_IDS: tuple[str, ...] = SELECTED_45_IDS + SELECTED_OMNI_IDS
SELECTED_47_MODULES: dict[str, Any] = {**SELECTED_45_MODULES, **SELECTED_OMNI_MODULES}
SELECTED_47_BY_ID: dict[str, dict[str, Any]] = {**SELECTED_45_BY_ID, **SELECTED_OMNI_BY_ID}
SELECTED_47_CATALOG: list[dict[str, Any]] = [SELECTED_47_BY_ID[tid] for tid in SELECTED_47_IDS]
assert set(DISPATCH_POLICY_BY_ID.keys()) == set(SELECTED_47_IDS), "Dispatch policy must cover all 47 selected cases"
