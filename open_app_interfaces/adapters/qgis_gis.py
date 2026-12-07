"""QGIS 3.22 + OGR/GDAL spatial adapter modeled on Esri ArcGIS Pro (`arcpy`)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Callable
import xml.etree.ElementTree as ET

from open_app_interfaces.types import (
    AppAdapter,
    CommercialCounterpartSpec,
    FormatPolicy,
    OperationSpec,
)


class QgisAdapter(AppAdapter):
    spec = CommercialCounterpartSpec(
        app_id="qgis",
        open_source_app="QGIS 3.22 (.qgs Project) + GDAL/OGR Vector & Raster Geoprocessing",
        commercial_counterparts=(
            "Esri ArcGIS Pro (`arcpy` / `arcpy.mp` / `arcpy.sa`)",
            "MapInfo Pro / Safe FME Spatial ETL",
        ),
        commercial_format_and_sdk=(
            "ArcGIS .aprx and FileGDB expose CRS/layer metadata, spatial buffer/intersect selection, "
            "and DEM profile sampling through `arcpy`, while map symbology & layout framing happen in GUI."
        ),
        oss_raw_bypass_risk=(
            ".qgs is raw XML; editing `<title>` via regex without running real OGR/GDAL geometry "
            "intersection or raster elevation sampling produces fake map metadata."
        ),
        format_policy=FormatPolicy.OPAQUE_ENGINE_MANAGED,
        interface_scope=(
            "inspect_qgs_project (project title, CRS, and layer list from .qgs)",
            "spatial_corridor_audit (real OGR/GEOS exclusion intersection, proximity distance & length)",
            "sample_dem_profile (real GDAL GeoTIFF raster elevation sampling along polyline)",
            "update_qgs_metadata (updates .qgs project title & exports approved features to GeoJSON)",
        ),
        gui_indispensable_scope=(
            "Cartographic layer styling, Print Layout map-item extent/scalebar framing, and visual hazard review.",
        ),
    )

    def operations(self) -> list[OperationSpec]:
        return [
            OperationSpec(
                name="inspect_qgs_project",
                summary="Inspect .qgs project title, CRS authid, and registered map layers.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}},
            ),
            OperationSpec(
                name="spatial_corridor_audit",
                summary="Evaluate candidate LineString routes against exclusion polygons and mandatory target points via OGR/GEOS.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["routes_path"],
                    "properties": {
                        "routes_path": {"type": "string"},
                        "id_field": {"type": "string", "default": "route_id"},
                        "exclusion_polygons_path": {"type": "string"},
                        "exclusion_buffer_m": {"type": "number", "default": 0.0},
                        "mandatory_points_path": {"type": "string"},
                        "max_point_distance_m": {"type": "number", "default": 350.0},
                        "export_approved_geojson": {"type": "string"},
                    },
                },
            ),
            OperationSpec(
                name="sample_dem_profile",
                summary="Sample a GeoTIFF DEM raster at fixed step_m intervals along a route LineString.",
                mutates_file=False,
                respects_live_gui_lock=False,
                parameters_schema={
                    "type": "object",
                    "required": ["dem_tiff_path", "routes_path", "route_id"],
                    "properties": {
                        "dem_tiff_path": {"type": "string"},
                        "routes_path": {"type": "string"},
                        "id_field": {"type": "string", "default": "route_id"},
                        "route_id": {"type": "string"},
                        "step_m": {"type": "number", "default": 25.0},
                    },
                },
            ),
            OperationSpec(
                name="update_qgs_metadata",
                summary="Update project title in .qgs (blocked if .qgs is currently open in live QGIS GUI).",
                mutates_file=True,
                respects_live_gui_lock=True,
                parameters_schema={
                    "type": "object",
                    "required": ["path", "project_title"],
                    "properties": {"path": {"type": "string"}, "project_title": {"type": "string"}},
                },
            ),
        ]

    def _dispatch_map(self) -> dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]]:
        return {
            "inspect_qgs_project": self._inspect_qgs,
            "spatial_corridor_audit": self._spatial_corridor_audit,
            "sample_dem_profile": self._sample_dem_profile,
            "update_qgs_metadata": self._update_qgs,
        }

    def _inspect_qgs(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        root = ET.parse(target).getroot()
        title_el = root.find("title")
        crs_el = root.find(".//projectCrs/spatialrefsys/authid")
        layers = []
        for ml in root.findall(".//projectlayers/maplayer"):
            nm = ml.findtext("layername") or ""
            src = ml.findtext("datasource") or ""
            gtype = ml.attrib.get("geometry", ml.attrib.get("type", ""))
            layers.append({"name": nm, "type": gtype, "datasource": src})
        return {
            "project_title": (title_el.text or "") if title_el is not None else "",
            "crs_authid": (crs_el.text or "") if crs_el is not None else "",
            "layer_count": len(layers),
            "layers": layers,
        }

    def _spatial_corridor_audit(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        from osgeo import ogr

        r_ds = ogr.Open(str(Path(params["routes_path"]).resolve()))
        if r_ds is None:
            raise FileNotFoundError(str(params["routes_path"]))
        r_lyr = r_ds.GetLayer(0)
        id_field = str(params.get("id_field", "route_id"))

        excl_union = None
        if params.get("exclusion_polygons_path"):
            e_ds = ogr.Open(str(Path(params["exclusion_polygons_path"]).resolve()))
            if e_ds is not None:
                e_lyr = e_ds.GetLayer(0)
                buf_m = float(params.get("exclusion_buffer_m", 0.0))
                for feat in e_lyr:
                    g = feat.GetGeometryRef().Clone()
                    if buf_m > 0:
                        g = g.Buffer(buf_m)
                    excl_union = g if excl_union is None else excl_union.Union(g)

        mand_pts = []
        if params.get("mandatory_points_path"):
            p_ds = ogr.Open(str(Path(params["mandatory_points_path"]).resolve()))
            if p_ds is not None:
                p_lyr = p_ds.GetLayer(0)
                for feat in p_lyr:
                    mand_pts.append(feat.GetGeometryRef().Clone())

        max_pt_d = float(params.get("max_point_distance_m", 350.0))
        candidates = []
        approved_ids = []
        for feat in r_lyr:
            rid = str(feat.GetField(id_field))
            geom = feat.GetGeometryRef()
            length_m = round(float(geom.Length()), 3)
            hits_excl = bool(excl_union is not None and geom.Intersects(excl_union))
            pt_dists = [round(float(geom.Distance(pt)), 3) for pt in mand_pts]
            within_pts = all(d <= max_pt_d for d in pt_dists)
            compliant = (not hits_excl) and within_pts
            if compliant:
                approved_ids.append(rid)
            candidates.append({
                "route_id": rid,
                "length_m": length_m,
                "intersects_exclusion": hits_excl,
                "mandatory_point_distances_m": pt_dists,
                "compliant": compliant,
            })

        candidates.sort(key=lambda x: (not x["compliant"], x["length_m"]))
        best_id = candidates[0]["route_id"] if candidates and candidates[0]["compliant"] else None

        if params.get("export_approved_geojson") and best_id is not None:
            out_gj = Path(str(params["export_approved_geojson"])).resolve()
            out_gj.parent.mkdir(parents=True, exist_ok=True)
            if out_gj.exists():
                out_gj.unlink()
            drv = ogr.GetDriverByName("GeoJSON")
            out_ds = drv.CreateDataSource(str(out_gj))
            out_lyr = out_ds.CreateLayer("approved_route", r_lyr.GetSpatialRef(), r_lyr.GetGeomType())
            out_lyr.CreateFields(r_lyr.schema)
            r_lyr.ResetReading()
            for feat in r_lyr:
                if str(feat.GetField(id_field)) == best_id:
                    out_lyr.CreateFeature(feat.Clone())
            out_ds.FlushCache()
            out_ds = None

        return {
            "candidate_count": len(candidates),
            "approved_route_ids": approved_ids,
            "shortest_compliant_route_id": best_id,
            "candidates": candidates,
        }

    def _sample_dem_profile(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        from osgeo import gdal, ogr

        dem_ds = gdal.Open(str(Path(params["dem_tiff_path"]).resolve()))
        if dem_ds is None:
            raise FileNotFoundError(str(params["dem_tiff_path"]))
        gt = dem_ds.GetGeoTransform()
        band = dem_ds.GetRasterBand(1)
        arr = band.ReadAsArray()

        r_ds = ogr.Open(str(Path(params["routes_path"]).resolve()))
        r_lyr = r_ds.GetLayer(0)
        id_field = str(params.get("id_field", "route_id"))
        want_id = str(params["route_id"])
        geom = None
        for feat in r_lyr:
            if str(feat.GetField(id_field)) == want_id:
                geom = feat.GetGeometryRef().Clone()
                break
        if geom is None:
            raise KeyError(f"Route '{want_id}' not found")

        total_len = float(geom.Length())
        step_m = max(1.0, float(params.get("step_m", 25.0)))
        n_steps = int(math.floor(total_len / step_m))
        dists = [i * step_m for i in range(n_steps + 1)]
        if total_len - dists[-1] > 1e-3:
            dists.append(total_len)

        samples = []
        h_rows, w_cols = arr.shape
        for d in dists:
            pt = geom.Value(d)
            px = int((pt.GetX() - gt[0]) / gt[1])
            py = int((pt.GetY() - gt[3]) / gt[5])
            px = max(0, min(w_cols - 1, px))
            py = max(0, min(h_rows - 1, py))
            elev = round(float(arr[py, px]), 3)
            samples.append({"chainage_m": round(d, 2), "x": round(pt.GetX(), 2), "y": round(pt.GetY(), 2), "elev_m": elev})

        elevs = [s["elev_m"] for s in samples]
        return {
            "route_id": want_id,
            "length_m": round(total_len, 3),
            "sample_count": len(samples),
            "min_elev_m": min(elevs),
            "max_elev_m": max(elevs),
            "samples": samples,
        }

    def _update_qgs(self, params: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        target = Path(str(params["path"])).resolve()
        if not target.is_file():
            raise FileNotFoundError(str(target))
        tree = ET.parse(target)
        root = tree.getroot()
        t_el = root.find("title")
        if t_el is None:
            t_el = ET.SubElement(root, "title")
        t_el.text = str(params["project_title"])
        tree.write(target, encoding="utf-8", xml_declaration=True)
        os.chmod(target, 0o600)
        return {"saved_qgs": str(target), "project_title": t_el.text}
