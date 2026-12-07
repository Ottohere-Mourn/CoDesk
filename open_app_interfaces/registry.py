"""Central registry of all commercial-parity open-source desktop application adapters."""

from __future__ import annotations

import importlib
from typing import Any

from open_app_interfaces.types import AppAdapter

_ADAPTER_MODULES: tuple[tuple[str, str], ...] = (
    ("open_app_interfaces.adapters.workstation", "WorkstationAdapter"),
    ("open_app_interfaces.adapters.libreoffice", "LibreOfficeAdapter"),
    ("open_app_interfaces.adapters.freecad_fem", "FreeCADFemAdapter"),
    ("open_app_interfaces.adapters.kicad_eda", "KiCadEdaAdapter"),
    ("open_app_interfaces.adapters.blender_3d_vse", "BlenderAdapter"),
    ("open_app_interfaces.adapters.raster_imaging", "RasterImagingAdapter"),
    ("open_app_interfaces.adapters.vector_prepress", "VectorPrepressAdapter"),
    ("open_app_interfaces.adapters.fontforge_type", "FontForgeAdapter"),
    ("open_app_interfaces.adapters.qgis_gis", "QgisAdapter"),
    ("open_app_interfaces.adapters.qt_ui_l10n", "QtUiL10nAdapter"),
    ("open_app_interfaces.adapters.gamedev_engine", "GameDevAdapter"),
    ("open_app_interfaces.adapters.media_nle_audio", "MediaNleAudioAdapter"),
    ("open_app_interfaces.adapters.sci_forensics", "SciForensicsAdapter"),
    ("open_app_interfaces.adapters.web_frontend", "WebFrontendAdapter"),
    ("open_app_interfaces.adapters.db_tex_music", "DbTexMusicAdapter"),
)


def load_all_adapters() -> dict[str, AppAdapter]:
    registry: dict[str, AppAdapter] = {}
    for mod_name, cls_name in _ADAPTER_MODULES:
        try:
            mod = importlib.import_module(mod_name)
        except ModuleNotFoundError:
            continue
        cls = getattr(mod, cls_name, None)
        if cls is None:
            continue
        inst: AppAdapter = cls()
        registry[inst.spec.app_id] = inst
    return registry


def get_adapter(app_id: str) -> AppAdapter:
    reg = load_all_adapters()
    if app_id not in reg:
        raise KeyError(f"Unknown adapter '{app_id}'. Registered adapters: {sorted(reg)}")
    return reg[app_id]


def list_adapters_metadata() -> list[dict[str, Any]]:
    reg = load_all_adapters()
    out: list[dict[str, Any]] = []
    for app_id in sorted(reg):
        ad = reg[app_id]
        entry = ad.spec.to_dict()
        entry["operations"] = [op.to_dict() for op in ad.operations()]
        out.append(entry)
    return out
