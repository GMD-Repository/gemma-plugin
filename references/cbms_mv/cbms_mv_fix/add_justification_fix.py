# -*- coding: utf-8 -*-
"""
CBMS Map Validation - Add Justification Process
Action: "Add Justification"
Universal Fix Action: Accessible across all CBMS map validation rules.

Prompts the user with a compact text window to enter a justification reason,
then appends `[Justified: <val_id>] <reason>` to the `sf_remarks` / `remarks`
column of all checked (or selected) rows — preserving existing remarks and
avoiding duplicate tags for the same validation rule.
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    NULL,
    QgsField,
    QgsProcessingFeedback,
    QgsVectorLayer,
)

try:
    from qgis.PyQt.QtCore import Qt, QVariant
    from qgis.PyQt.QtGui import QBrush, QColor
    from qgis.PyQt.QtWidgets import (
        QDialog,
        QDialogButtonBox,
        QLabel,
        QMessageBox,
        QPlainTextEdit,
        QVBoxLayout,
    )
except ImportError:
    try:
        from PyQt5.QtCore import Qt, QVariant
        from PyQt5.QtGui import QBrush, QColor
        from PyQt5.QtWidgets import (
            QDialog,
            QDialogButtonBox,
            QLabel,
            QMessageBox,
            QPlainTextEdit,
            QVBoxLayout,
        )
    except ImportError:
        Qt = None
        QVariant = None
        QBrush = None
        QColor = None
        QDialog = None
        QDialogButtonBox = None
        QLabel = None
        QMessageBox = None
        QPlainTextEdit = None
        QVBoxLayout = None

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


FIX_ID = "add_justification"
FIX_NAME = "Add Justification"
FIX_DESCRIPTION = (
    "Appends a rule-scoped justification note '[Justified: <rule_id>] <reason>' "
    "to the remarks column of checked or selected rows while preserving existing remarks."
)


def _format_justification_tag(val_id: str, reason: str) -> str:
    """Format standardized justification entry."""
    clean_reason = " ".join(str(reason or "").split()).strip()
    clean_id = str(val_id or "").strip()
    if clean_id:
        return f"[Justified: {clean_id}] {clean_reason}"
    return f"[Justified] {clean_reason}"


def _append_justification_to_remarks(existing: str, val_id: str, reason: str) -> str:
    """
    Append `[Justified: <val_id>] <reason>` to `existing` remarks.
    Preserves existing notes and replaces any previous justification for the same `val_id`
    instead of duplicating it.
    """
    new_tag = _format_justification_tag(val_id, reason)
    clean_existing = str(existing or "").strip()
    if not clean_existing or clean_existing.upper() in ("NULL", "NONE"):
        return new_tag

    # Split on ' | ' segments so we can cleanly replace an older justification for the same rule_id
    parts = [p.strip() for p in clean_existing.split("|") if p.strip()]
    prefix_match = f"[justified: {val_id.strip().lower()}]" if val_id else "[justified]"
    kept_parts = [p for p in parts if not p.lower().startswith(prefix_match)]
    kept_parts.append(new_tag)
    return " | ".join(kept_parts)


def _detect_active_val_id(table: Any) -> str:
    """Walk up parent widgets from `table` to find the active tab's `val_id` property."""
    try:
        parent_w = table.parentWidget()
        while parent_w is not None:
            vid = parent_w.property("val_id")
            if vid and str(vid).strip():
                return str(vid).strip()
            parent_w = parent_w.parentWidget()
    except Exception:
        pass
    return ""


def _prompt_justification_reason(
    parent: Any,
    val_id: str,
    selected_count: int,
) -> Optional[str]:
    """Open a compact text dialog asking for the justification reason."""
    if QDialog is None or QPlainTextEdit is None:
        return None

    dlg = QDialog(parent)
    dlg.setWindowTitle(FIX_NAME)
    dlg.setMinimumWidth(460)

    is_dark = bool(getattr(parent, "is_dark", False))
    colors = parent._get_theme_colors() if (parent and hasattr(parent, "_get_theme_colors")) else {}
    text_secondary = colors.get("text_secondary", "#9AA0A6" if is_dark else "#5F6368")
    ok_color = "#4ADE80" if is_dark else "#15803D"

    layout = QVBoxLayout(dlg)
    layout.setContentsMargins(14, 14, 14, 14)
    layout.setSpacing(10)

    tag_prefix = f"[Justified: {val_id}]" if val_id else "[Justified]"
    lbl_header = QLabel(
        f"<b>{FIX_NAME}</b><br>"
        f"<span style='color: {text_secondary}; font-size: 11px;'>"
        f"Will append <code>{tag_prefix} &lt;reason&gt;</code> to <b>sf_remarks</b> "
        f"for <b>{selected_count:,}</b> selected row(s). Existing remarks will be preserved."
        f"</span>"
    )
    lbl_header.setWordWrap(True)
    layout.addWidget(lbl_header)

    text_edit = QPlainTextEdit(dlg)
    text_edit.setPlaceholderText("Enter justification (e.g., Dense residential row houses / apartment building)...")
    text_edit.setFixedHeight(90)
    layout.addWidget(text_edit)

    lbl_preview = QLabel(
        f"<span style='color: {text_secondary}; font-size: 10.5px;'>"
        f"Tip: Avoid deletion keywords (e.g., delete, remove, wrong tag, test) unless the point is for deletion."
        f"</span>"
    )
    lbl_preview.setWordWrap(True)
    layout.addWidget(lbl_preview)

    button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dlg)
    ok_btn = button_box.button(QDialogButtonBox.Ok)
    if ok_btn is not None:
        ok_btn.setText("Apply")
        ok_btn.setEnabled(False)
    button_box.accepted.connect(dlg.accept)
    button_box.rejected.connect(dlg.reject)
    layout.addWidget(button_box)

    def _on_text_changed() -> None:
        raw = " ".join(text_edit.toPlainText().split()).strip()
        if ok_btn is not None:
            ok_btn.setEnabled(bool(raw))
        if raw:
            preview = _format_justification_tag(val_id, raw)
            lbl_preview.setText(
                f"<span style='color: {ok_color}; font-size: 10.5px;'>"
                f"<b>Will append:</b> {preview}</span>"
            )
        else:
            lbl_preview.setText(
                f"<span style='color: {text_secondary}; font-size: 10.5px;'>"
                f"Tip: Avoid deletion keywords (e.g., delete, remove, wrong tag, test) unless the point is for deletion."
                f"</span>"
            )

    text_edit.textChanged.connect(_on_text_changed)

    accepted = (dlg.exec_() == QDialog.Accepted)
    reason = " ".join(text_edit.toPlainText().split()).strip()
    dlg.deleteLater()

    if not accepted or not reason:
        return None
    return reason


def add_justification(
    dialog: Any,
    layer: Optional[QgsVectorLayer],
    table: Any,
    **kwargs,
) -> Dict[str, Any]:
    """
    Interactive fix handler for "Add Justification":
      1. Collects checked/selected rows in `table`.
      2. Prompts for a justification reason in a text popup.
      3. Batch-appends `[Justified: <val_id>] <reason>` to `sf_remarks` / `remarks`
         across the results table, error layer, and Building Points GeoJSON layer.
    """
    if not is_valid_qobject(table):
        return {"success": False, "fixed_count": 0, "message": "Results table is no longer available."}

    selected_rows = _collect_selected_rows(table)
    if not selected_rows:
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.information(
                dialog,
                "Nothing Selected",
                "Please tick or select at least one row before applying Add Justification.",
            )
        return {"success": False, "fixed_count": 0, "message": "No rows selected."}

    val_id = str(kwargs.get("val_id") or "").strip() or _detect_active_val_id(table)

    reason = _prompt_justification_reason(
        parent=dialog if is_valid_qobject(dialog) else None,
        val_id=val_id,
        selected_count=len(selected_rows),
    )
    if not reason:
        return {"success": False, "fixed_count": 0, "cancelled": True, "message": "Cancelled by user."}

    # Locate remarks column in table (if visible)
    remarks_col_idx = -1
    remarks_col_name = "sf_remarks"
    col_headers: List[str] = []
    for c in range(1, max(1, table.columnCount() - 1)):
        h_it = table.horizontalHeaderItem(c)
        c_name = h_it.text().strip() if h_it else ""
        col_headers.append(c_name)
        if c_name.lower() in ("sf_remarks", "remarks") and remarks_col_idx == -1:
            remarks_col_idx = c
            remarks_col_name = c_name

    total_selected = len(selected_rows)
    if dialog and hasattr(dialog, "_start_process_progress"):
        dialog._start_process_progress(
            f"Adding justification to {total_selected:,} row(s)...",
            total_items=total_selected,
            initial=0,
        )

    prev_suppress_dirty = getattr(dialog, "_suppress_dirty_ui_refresh", False) if dialog else False
    if dialog is not None:
        dialog._suppress_dirty_ui_refresh = True

    try:
        # Collect metadata & batch-resolve main_layer feature IDs
        row_meta: List[Dict[str, Any]] = []
        main_requests: List[Tuple[int, Optional[int], str]] = []
        for r in selected_rows:
            chk_item = table.item(r, 0)
            cell = table.item(r, remarks_col_idx) if remarks_col_idx != -1 else None
            if Qt is not None:
                target_fid = (
                    cell.data(Qt.UserRole)
                    if (cell is not None and cell.data(Qt.UserRole) is not None)
                    else (chk_item.data(Qt.UserRole) if chk_item else None)
                )
                orig_map_uuid = (
                    (cell.data(Qt.UserRole + 1) if cell is not None else None)
                    or (chk_item.data(Qt.UserRole + 1) if chk_item else None)
                )
                err_fid = (
                    cell.data(Qt.UserRole + 3)
                    if (cell is not None and cell.data(Qt.UserRole + 3) is not None)
                    else (chk_item.data(Qt.UserRole + 3) if chk_item else None)
                )
                df_fid = (
                    cell.data(Qt.UserRole + 4)
                    if (cell is not None and cell.data(Qt.UserRole + 4) is not None)
                    else (chk_item.data(Qt.UserRole + 4) if chk_item else None)
                )
                orig_df_uuid = (
                    (cell.data(Qt.UserRole + 5) if cell is not None else None)
                    or (chk_item.data(Qt.UserRole + 5) if chk_item else None)
                )
                raw_sf_fid = None
                for cand_sf in (
                    cell.data(Qt.UserRole + 6) if cell is not None else None,
                    chk_item.data(Qt.UserRole + 6) if chk_item else None,
                ):
                    if cand_sf is not None and str(cand_sf).strip() not in ("", "NULL", "None"):
                        raw_sf_fid = cand_sf
                        break
                sf_fid = (
                    raw_sf_fid
                    if raw_sf_fid is not None
                    else (
                        target_fid
                        if (df_fid is None or str(df_fid).strip() in ("", "NULL", "None")) and target_fid != err_fid
                        else None
                    )
                )
                orig_sf_uuid = (
                    (cell.data(Qt.UserRole + 7) if cell is not None else None)
                    or (chk_item.data(Qt.UserRole + 7) if chk_item else None)
                    or orig_map_uuid
                    or orig_df_uuid
                )
            else:
                target_fid = err_fid = sf_fid = orig_sf_uuid = None

            existing_txt = cell.text().strip() if cell is not None else ""
            row_meta.append({
                "row": r,
                "cell": cell,
                "chk_item": chk_item,
                "err_fid": _clean_int_fid(err_fid if err_fid is not None else target_fid),
                "existing_txt": existing_txt,
            })
            main_requests.append((r, _clean_int_fid(sf_fid), _clean_uuid(orig_sf_uuid)))

        # Resolve error_layer remarks field
        err_field_idx = -1
        if layer and layer.isValid():
            for cand in ("sf_remarks", "remarks"):
                idx = layer.fields().lookupField(cand)
                if idx != -1:
                    err_field_idx = idx
                    break
            if err_field_idx != -1 and not layer.isEditable():
                layer.startEditing()

        # Resolve main_layer remarks field & batch-lookup FIDs
        main_layer = (
            dialog._get_or_load_main_building_layer()
            if (dialog and hasattr(dialog, "_get_or_load_main_building_layer"))
            else None
        )
        main_field_idx = -1
        main_fid_by_row: Dict[int, int] = {}
        if main_layer and main_layer.isValid():
            for cand in ("remarks", "sf_remarks"):
                idx = main_layer.fields().lookupField(cand)
                if idx != -1:
                    main_field_idx = idx
                    break
            if main_field_idx == -1:
                if not main_layer.isEditable():
                    main_layer.startEditing()
                main_layer.addAttribute(QgsField("remarks", QVariant.String if QVariant is not None else 10))
                main_field_idx = main_layer.fields().lookupField("remarks")

            if main_field_idx != -1:
                main_fid_by_row = _resolve_layer_feature_ids_batch(
                    main_layer, main_requests, ("map_uuid", "sf_map_uuid", "mapid", "uuid")
                )
                if main_fid_by_row and not main_layer.isEditable():
                    main_layer.startEditing()

        # Pre-create modified cell brushes once
        mod_bg_brush = None
        mod_fg_brush = None
        if QBrush is not None and QColor is not None and dialog and hasattr(dialog, "_get_theme_colors"):
            try:
                colors = dialog._get_theme_colors()
                mod_bg_brush = QBrush(QColor(colors["warning_bg"]))
                mod_fg_brush = QBrush(QColor(colors["warning_text"]))
            except Exception:
                mod_bg_brush = None
                mod_fg_brush = None

        err_can_edit = bool(layer and layer.isValid() and err_field_idx != -1 and layer.isEditable())
        main_can_edit = bool(main_layer and main_layer.isValid() and main_field_idx != -1 and main_layer.isEditable())

        if err_can_edit:
            layer.beginEditCommand(FIX_NAME)
        if main_can_edit:
            main_layer.beginEditCommand(FIX_NAME)

        prev_err_blocked = layer.blockSignals(True) if err_can_edit else False
        prev_main_blocked = main_layer.blockSignals(True) if main_can_edit else False

        prev_populating = bool(table.property("is_populating"))
        prev_sorting = bool(table.isSortingEnabled()) if hasattr(table, "isSortingEnabled") else False
        prev_blocked = table.blockSignals(True)
        if hasattr(table, "setUpdatesEnabled"):
            table.setUpdatesEnabled(False)
        if prev_sorting:
            table.setSortingEnabled(False)
        table.setProperty("is_populating", True)

        updated_count = 0
        total_to_write = len(row_meta)
        progress_step = max(1, total_to_write // 10)
        try:
            unchecked_state = Qt.Unchecked if Qt is not None else 0
            for idx_i, meta in enumerate(row_meta):
                r = meta["row"]
                cell = meta["cell"]
                chk_item = meta["chk_item"]
                m_fid = main_fid_by_row.get(r)

                existing_txt = meta["existing_txt"]
                if cell is None and not existing_txt:
                    # Remarks column is hidden in table — read existing remarks from layer so we never wipe it
                    if main_layer and main_layer.isValid() and main_field_idx != -1 and m_fid is not None:
                        try:
                            mf = main_layer.getFeature(m_fid)
                            if mf and mf.isValid():
                                rv = mf.attribute(main_field_idx)
                                if rv is not None and rv != NULL and str(rv).strip().lower() not in ("", "null", "none"):
                                    existing_txt = str(rv).strip()
                        except Exception:
                            pass
                    if not existing_txt and layer and layer.isValid() and err_field_idx != -1 and meta["err_fid"] is not None:
                        try:
                            ef = layer.getFeature(meta["err_fid"])
                            if ef and ef.isValid():
                                rv = ef.attribute(err_field_idx)
                                if rv is not None and rv != NULL and str(rv).strip().lower() not in ("", "null", "none"):
                                    existing_txt = str(rv).strip()
                        except Exception:
                            pass

                new_remarks = _append_justification_to_remarks(existing_txt, val_id, reason)
                did_update = False

                if cell is not None:
                    cell.setText(new_remarks)
                    if mod_bg_brush is not None and mod_fg_brush is not None:
                        cell.setBackground(mod_bg_brush)
                        cell.setForeground(mod_fg_brush)
                    elif dialog and hasattr(dialog, "_style_table_cell"):
                        dialog._style_table_cell(cell, "modified")
                    did_update = True

                if err_can_edit and meta["err_fid"] is not None:
                    layer.changeAttributeValue(meta["err_fid"], err_field_idx, new_remarks)
                    did_update = True

                if main_can_edit and m_fid is not None:
                    main_layer.changeAttributeValue(m_fid, main_field_idx, new_remarks)
                    did_update = True

                if chk_item is not None and hasattr(chk_item, "setCheckState"):
                    chk_item.setCheckState(unchecked_state)

                if did_update:
                    updated_count += 1
                if (
                    dialog
                    and hasattr(dialog, "_update_process_progress")
                    and ((idx_i + 1) % progress_step == 0 or (idx_i + 1) == total_to_write)
                ):
                    dialog._update_process_progress(
                        idx_i + 1,
                        f"Adding justification ({idx_i + 1:,} / {total_to_write:,})...",
                        total_items=total_to_write,
                    )
        finally:
            if err_can_edit:
                layer.blockSignals(prev_err_blocked)
                layer.endEditCommand()
            if main_can_edit:
                main_layer.blockSignals(prev_main_blocked)
                main_layer.endEditCommand()

            table.setProperty("is_populating", prev_populating)
            if prev_sorting:
                table.setSortingEnabled(True)
            table.blockSignals(prev_blocked)
            if hasattr(table, "setUpdatesEnabled"):
                table.setUpdatesEnabled(True)
                table.viewport().update()
    finally:
        if dialog is not None:
            dialog._suppress_dirty_ui_refresh = prev_suppress_dirty
        if dialog and hasattr(dialog, "_finish_process_progress"):
            dialog._finish_process_progress()

    if updated_count > 0:
        if dialog and hasattr(dialog, "_mark_unsaved_table_edit"):
            dialog._mark_unsaved_table_edit()

        if remarks_col_idx != -1 and dialog and hasattr(dialog, "_scroll_to_column"):
            try:
                dialog._scroll_to_column(table, remarks_col_name, col_headers)
            except Exception:
                pass

    tag_preview = _format_justification_tag(val_id, reason)
    msg = f"Added justification to {updated_count} row(s):\n{tag_preview}"
    if dialog and hasattr(dialog, "lbl_footer_status") and is_valid_qobject(dialog.lbl_footer_status):
        dialog.lbl_footer_status.setText(
            f"Added justification to {updated_count} row(s) (Press Ctrl+S to save)"
        )

    if QMessageBox is not None and is_valid_qobject(dialog):
        QMessageBox.information(dialog, FIX_NAME, msg)

    return {
        "success": updated_count > 0,
        "fixed_count": updated_count,
        "justification": tag_preview,
        "message": msg,
    }


def _run_fix_add_justification(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Unified dispatcher entry point for Add Justification."""
    dialog = kwargs.get("dialog")
    table = kwargs.get("table")
    error_layer = kwargs.get("error_layer")
    if dialog is not None and table is not None and is_valid_qobject(dialog) and is_valid_qobject(table):
        return add_justification(dialog, error_layer or main_layer, table, **kwargs)
    return {
        "success": False,
        "fixed_count": 0,
        "updated_values": {},
        "message": "Add Justification requires the interactive dialog or a 'reason' parameter.",
    }


def run_fix(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Execute Add Justification fix."""
    return _run_fix_add_justification(
        main_layer,
        target_fids=target_fids,
        target_uuids=target_uuids,
        feedback=feedback,
        **kwargs,
    )
