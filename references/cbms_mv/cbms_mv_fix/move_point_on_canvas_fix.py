# -*- coding: utf-8 -*-
"""
CBMS Map Validation - Move Point on Canvas Process
Action: "Move Point on Canvas"
Universal Fix Action: Accessible across all CBMS map validation rules.

Lightweight spatial-editing helper (zero extra RAM):
  1. Resolves the checked/selected row(s) in the results table to their feature IDs
     in the Building Points layer (.geojson).
  2. Enables editing on the Building Points layer, selects those features, and zooms
     the QGIS map canvas to them with a small margin.
  3. Activates QGIS's built-in Vertex Tool so the user can drag point(s) directly
     on the canvas, then sync coordinates with 'Copy geometry to coordinates'.
"""
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    QgsProcessingFeedback,
    QgsRectangle,
    QgsVectorLayer,
)

try:
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtWidgets import QMessageBox
except ImportError:
    try:
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import QMessageBox
    except ImportError:
        Qt = None
        QMessageBox = None

try:
    from .common import is_valid_qobject
    from .update_values_by_expression_fix import (
        _clean_int_fid,
        _clean_uuid,
        _collect_selected_rows,
        _resolve_layer_feature_ids_batch,
    )
except ImportError:
    from common import is_valid_qobject
    from update_values_by_expression_fix import (
        _clean_int_fid,
        _clean_uuid,
        _collect_selected_rows,
        _resolve_layer_feature_ids_batch,
    )


FIX_ID = "move_point_on_canvas"
FIX_NAME = "Move Point on Canvas"
FIX_DESCRIPTION = (
    "Selects the checked point(s) on the Building Points layer, zooms to them on "
    "the map canvas, starts editing, and activates QGIS's Vertex Tool."
)


def move_point_on_canvas(
    dialog: Any,
    layer: Optional[QgsVectorLayer],
    table: Any,
    **kwargs,
) -> Dict[str, Any]:
    """Select checked/selected points on main_layer, zoom to them, and activate QGIS Vertex Tool."""
    if not is_valid_qobject(table):
        return {"success": False, "fixed_count": 0, "message": "Results table is no longer available."}

    selected_rows = _collect_selected_rows(table)
    if not selected_rows:
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.information(
                dialog,
                "Nothing Selected",
                "Please tick or select at least one row before clicking Move Point on Canvas.",
            )
        return {"success": False, "fixed_count": 0, "message": "No rows selected."}

    main_layer = (
        dialog._get_or_load_main_building_layer()
        if (dialog and hasattr(dialog, "_get_or_load_main_building_layer"))
        else layer
    )
    if not main_layer or not main_layer.isValid():
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(
                dialog,
                FIX_NAME,
                "Could not locate the Building Points layer (.geojson) in the current QGIS project.",
            )
        return {"success": False, "fixed_count": 0, "message": "Building Points layer not found."}

    # Collect target FID / UUID requests from selected rows
    main_requests: List[Tuple[int, Optional[int], str]] = []
    for r in selected_rows:
        chk = table.item(r, 0)
        if chk is None or Qt is None:
            continue
        target_fid = chk.data(Qt.UserRole)
        orig_map_uuid = chk.data(Qt.UserRole + 1)
        err_fid = chk.data(Qt.UserRole + 3)
        df_fid = chk.data(Qt.UserRole + 4)
        orig_df_uuid = chk.data(Qt.UserRole + 5)
        raw_sf_fid = chk.data(Qt.UserRole + 6)
        sf_fid = (
            raw_sf_fid
            if (raw_sf_fid is not None and str(raw_sf_fid).strip() not in ("", "NULL", "None"))
            else (
                target_fid
                if (df_fid is None or str(df_fid).strip() in ("", "NULL", "None")) and target_fid != err_fid
                else None
            )
        )
        orig_sf_uuid = chk.data(Qt.UserRole + 7) or orig_map_uuid or orig_df_uuid
        main_requests.append((r, _clean_int_fid(sf_fid), _clean_uuid(orig_sf_uuid)))

    fid_map = _resolve_layer_feature_ids_batch(
        main_layer, main_requests, ("map_uuid", "sf_map_uuid", "mapid", "uuid")
    )
    resolved_fids = sorted(set(fid_map.values()))
    if not resolved_fids:
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(
                dialog,
                FIX_NAME,
                "Could not match the selected row(s) to features in the Building Points layer.",
            )
        return {"success": False, "fixed_count": 0, "message": "No matching features found in Building Points layer."}

    # Connect dirty signals so moving a vertex enables Save Changes / Discard
    if dialog and hasattr(dialog, "_connect_layer_dirty_signals"):
        try:
            dialog._connect_layer_dirty_signals(main_layer)
        except Exception:
            pass

    if not main_layer.isEditable():
        main_layer.startEditing()

    main_layer.selectByIds(resolved_fids)

    iface = getattr(dialog, "iface", None) if dialog else None
    if iface is not None:
        try:
            iface.setActiveLayer(main_layer)
        except Exception:
            pass

        # Zoom to selected features with a small margin so clustered points are clearly visible
        try:
            canvas = iface.mapCanvas()
            if canvas is not None:
                bbox = main_layer.boundingBoxOfSelected()
                if bbox and not bbox.isEmpty():
                    # Expand tiny point/cluster extents so the surrounding buildings remain visible
                    min_span = 0.00025 if main_layer.crs().isGeographic() else 25.0
                    cx = bbox.center().x()
                    cy = bbox.center().y()
                    half_w = max(bbox.width() * 1.5, min_span) / 2.0
                    half_h = max(bbox.height() * 1.5, min_span) / 2.0
                    zoom_rect = QgsRectangle(cx - half_w, cy - half_h, cx + half_w, cy + half_h)
                    canvas.setExtent(zoom_rect)
                    canvas.refresh()
                else:
                    canvas.zoomToSelected(main_layer)
        except Exception:
            pass

        # Activate QGIS's built-in Vertex Tool (lightweight, works directly on the active layer)
        try:
            vertex_action = iface.actionVertexTool()
            if vertex_action is not None:
                vertex_action.trigger()
        except Exception:
            pass

    msg = (
        f"Vertex Tool active for {len(resolved_fids)} selected point(s). "
        "Drag point(s) on the canvas, then run 'Copy geometry to coordinates' and Save Changes."
    )
    if dialog and hasattr(dialog, "lbl_footer_status") and is_valid_qobject(dialog.lbl_footer_status):
        dialog.lbl_footer_status.setText(msg)

    return {
        "success": True,
        "fixed_count": len(resolved_fids),
        "selected_fids": resolved_fids,
        "message": msg,
    }


def _run_fix_move_point_on_canvas(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Unified dispatcher entry point for Move Point on Canvas."""
    dialog = kwargs.get("dialog")
    table = kwargs.get("table")
    error_layer = kwargs.get("error_layer")
    if dialog is not None and table is not None and is_valid_qobject(dialog) and is_valid_qobject(table):
        return move_point_on_canvas(dialog, error_layer or main_layer, table, **kwargs)
    return {
        "success": False,
        "fixed_count": 0,
        "updated_values": {},
        "message": "Move Point on Canvas requires the interactive QGIS canvas and dialog.",
    }


def run_fix(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Execute Move Point on Canvas fix."""
    return _run_fix_move_point_on_canvas(
        main_layer,
        target_fids=target_fids,
        target_uuids=target_uuids,
        feedback=feedback,
        **kwargs,
    )
