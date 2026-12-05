# -*- coding: utf-8 -*-
"""
CBMS Map Validation - Delete Selected Features Process (Soft Delete)
Action: "Delete selected features"

Batch marks checked features as deleted by setting boolean is_deleted column to True.
Synchronizes across table rows, in-memory layers, and the primary building points layer.
Does not touch or modify the status column.
"""
from typing import Any, Dict, List, Optional

from qgis.core import (
    NULL,
    QgsFeatureRequest,
    QgsField,
    QgsProcessingFeedback,
    QgsVectorLayer,
)
try:
    from qgis.PyQt.QtCore import Qt, QVariant
    from qgis.PyQt.QtWidgets import (
        QComboBox,
        QMessageBox,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
    )
except ImportError:
    try:
        from PyQt5.QtCore import Qt, QVariant
        from PyQt5.QtWidgets import (
            QComboBox,
            QMessageBox,
            QPushButton,
            QTableWidget,
            QTableWidgetItem,
        )
    except ImportError:
        Qt = None
        QVariant = None
        QMessageBox = None
        QTableWidgetItem = None
        QTableWidget = None
        QPushButton = None
        QComboBox = None

try:
    from .common import is_valid_qobject, _flatten_ids, make_unique_feature_key
except ImportError:
    from common import is_valid_qobject, _flatten_ids, make_unique_feature_key

FIX_ID = "delete_selected_features"
FIX_NAME = "Delete selected features"
FIX_DESCRIPTION = (
    "Batch marks checked features as deleted (sets is_deleted to True) and synchronizes "
    "across table rows, in-memory layers, and the primary building points layer."
)


def _is_deleted_val(val: Any) -> bool:
    """Check if a value represents a deleted / True state."""
    if val is True:
        return True
    if val is False or val is None or val == NULL:
        return False
    if isinstance(val, (int, float)):
        return val == 1
    s = str(val).strip().lower()
    return s in ("true", "1", "t", "yes", "y", "deleted")


def delete_selected_features(
    dialog: Any,
    *args,
    combo_actions: Optional[Any] = None,
    btn_actions: Optional[Any] = None,
    btn_update_selected: Optional[Any] = None,
    **kwargs,
) -> None:
    """Batch mark all checked features as deleted (setting is_deleted to True), deduplicated by unique (fid + map_uuid)."""
    if len(args) >= 2 and hasattr(args[1], "rowCount"):
        layer, table = args[0], args[1]
    elif len(args) >= 3 and hasattr(args[2], "rowCount"):
        layer, table = args[1], args[2]
    else:
        layer = kwargs.get("layer")
        table = kwargs.get("table")

    val_id = args[0] if (len(args) >= 3 and isinstance(args[0], str)) else "delete_selected_features"
    if not is_valid_qobject(dialog) or not is_valid_qobject(table):
        return
    checked_rows = []
    for r in range(table.rowCount()):
        if hasattr(table, "isRowHidden") and table.isRowHidden(r):
            continue
        item0 = table.item(r, 0)
        if item0 and item0.checkState() == Qt.Checked:
            checked_rows.append(r)

    if not checked_rows and hasattr(table, "selectionModel") and table.selectionModel():
        sel_rows = sorted(
            set(
                idx.row()
                for idx in table.selectionModel().selectedRows()
                if not (hasattr(table, "isRowHidden") and table.isRowHidden(idx.row()))
            )
        )
        if sel_rows:
            checked_rows = sel_rows

    if not checked_rows:
        if QMessageBox:
            QMessageBox.information(dialog, "Nothing Selected", "Please tick the box or select at least one row first.")
        return

    # Ensure main building points layer is loaded before confirmation so we can check Form 2 impact
    try:
        main_layer = dialog._get_or_load_main_building_layer() if hasattr(dialog, "_get_or_load_main_building_layer") else None
    except Exception as exc:
        if hasattr(dialog, "_log_error"):
            dialog._log_error(f"Error accessing main building points layer: {exc}")
        main_layer = None

    def _has_valid_id(v: Any) -> bool:
        return v is not None and str(v).strip().lower() not in ("", "null", "none", "nan")

    # Check if deleting the selected GeoJSON points would orphan active (non-deleted) Form 2 CSV records
    # (accounting for surviving non-deleted GeoJSON points that share the same map_uuid).
    row_uuid_by_row: Dict[int, str] = {}
    selected_count_per_uuid: Dict[str, int] = {}
    for r in checked_rows:
        it0 = table.item(r, 0)
        if not it0:
            continue
        sf_u_val = it0.data(Qt.UserRole + 7)
        if not _has_valid_id(sf_u_val):
            sf_u_val = it0.data(Qt.UserRole + 1)
        if _has_valid_id(sf_u_val):
            u_low = str(sf_u_val).strip().lower()
            row_uuid_by_row[r] = u_low
            selected_count_per_uuid[u_low] = selected_count_per_uuid.get(u_low, 0) + 1

    active_csv_per_uuid: Dict[str, int] = {}
    active_geojson_per_uuid: Dict[str, int] = {}
    if selected_count_per_uuid:
        # 1. Count active (non-deleted) Form 2 CSV records per selected map_uuid (NoGeometry, minimal attrs)
        try:
            form2_layer = dialog._find_existing_form2_layer() if hasattr(dialog, "_find_existing_form2_layer") else None
            if form2_layer is None and hasattr(dialog, "_get_or_load_form2_layer"):
                form2_layer = dialog._get_or_load_form2_layer()
            if form2_layer and form2_layer.isValid():
                f2_fields = form2_layer.fields()
                f2_u_idx = -1
                for cand in ("map_uuid", "df_map_uuid", "mapid", "df_mapid", "uuid"):
                    idx = f2_fields.lookupField(cand)
                    if idx != -1:
                        f2_u_idx = idx
                        break
                f2_st_idx = -1
                for cand in ("status", "df_status"):
                    idx = f2_fields.lookupField(cand)
                    if idx != -1:
                        f2_st_idx = idx
                        break
                if f2_u_idx != -1:
                    req = QgsFeatureRequest()
                    req.setFlags(QgsFeatureRequest.NoGeometry)
                    req.setSubsetOfAttributes([i for i in (f2_u_idx, f2_st_idx) if i != -1])
                    for f2_feat in form2_layer.getFeatures(req):
                        if f2_st_idx != -1:
                            st_v = f2_feat.attribute(f2_st_idx)
                            if st_v is not None and st_v != NULL and str(st_v).strip().lower() == "deleted":
                                continue
                        f2_u = f2_feat.attribute(f2_u_idx)
                        if _has_valid_id(f2_u):
                            u_low = str(f2_u).strip().lower()
                            if u_low in selected_count_per_uuid:
                                active_csv_per_uuid[u_low] = active_csv_per_uuid.get(u_low, 0) + 1
        except Exception:
            active_csv_per_uuid = {}

        # 2. Count active (non-is_deleted) GeoJSON points per map_uuid so deleting 1 of 2
        #    identical-map_uuid duplicates does not trigger a false orphan warning.
        if active_csv_per_uuid and main_layer and main_layer.isValid():
            try:
                m_fields = main_layer.fields()
                m_u_idx = -1
                for cand in ("map_uuid", "sf_map_uuid", "mapid", "uuid"):
                    idx = m_fields.lookupField(cand)
                    if idx != -1:
                        m_u_idx = idx
                        break
                m_del_idx = -1
                for cand in ("is_deleted", "sf_is_deleted"):
                    idx = m_fields.lookupField(cand)
                    if idx != -1:
                        m_del_idx = idx
                        break
                if m_u_idx != -1:
                    req = QgsFeatureRequest()
                    req.setFlags(QgsFeatureRequest.NoGeometry)
                    req.setSubsetOfAttributes([i for i in (m_u_idx, m_del_idx) if i != -1])
                    for m_feat in main_layer.getFeatures(req):
                        if m_del_idx != -1 and _is_deleted_val(m_feat.attribute(m_del_idx)):
                            continue
                        m_u = m_feat.attribute(m_u_idx)
                        if _has_valid_id(m_u):
                            u_low = str(m_u).strip().lower()
                            if u_low in active_csv_per_uuid:
                                active_geojson_per_uuid[u_low] = active_geojson_per_uuid.get(u_low, 0) + 1
            except Exception:
                active_geojson_per_uuid = {}

    # Identify rows whose deletion would leave 0 active GeoJSON points for a linked map_uuid
    orphaning_uuids: Dict[str, int] = {}
    for u_low, csv_cnt in active_csv_per_uuid.items():
        if csv_cnt <= 0:
            continue
        total_active_pts = active_geojson_per_uuid.get(u_low, selected_count_per_uuid.get(u_low, 1))
        surviving_pts = total_active_pts - selected_count_per_uuid.get(u_low, 0)
        if surviving_pts <= 0:
            orphaning_uuids[u_low] = csv_cnt

    safe_rows = [r for r in checked_rows if row_uuid_by_row.get(r, "") not in orphaning_uuids]
    orphaning_rows = [r for r in checked_rows if row_uuid_by_row.get(r, "") in orphaning_uuids]
    total_orphaned_datafiles = sum(orphaning_uuids.values())

    if QMessageBox:
        if orphaning_rows:
            sample_lines = []
            for u_low, csv_cnt in list(orphaning_uuids.items())[:5]:
                sample_lines.append(f"  • {u_low} — {csv_cnt} datafile(s)")
            if len(orphaning_uuids) > 5:
                sample_lines.append(f"  • ...and {len(orphaning_uuids) - 5} more map_uuid(s)")
            samples_block = "\n".join(sample_lines)

            warn_msg = (
                f"Warning: {len(orphaning_rows)} of {len(checked_rows)} selected point(s) are linked to "
                f"{total_orphaned_datafiles} active Form 2 datafile(s) with no other surviving map point:\n\n"
                f"{samples_block}\n\n"
                "Deleting them will trigger 'mv_2027_hp_1a_1101_map_uuid__missing' (Missing Map Points) after saving.\n"
                "Consider using 'Move Point on Canvas' instead.\n\n"
                "How would you like to proceed?"
            )
            msg_box = QMessageBox(dialog)
            msg_box.setIcon(QMessageBox.Warning)
            msg_box.setWindowTitle("Linked Form 2 Datafiles Detected")
            msg_box.setText(warn_msg)

            btn_cancel = msg_box.addButton("Cancel", QMessageBox.RejectRole)
            btn_unlinked = None
            if safe_rows:
                btn_unlinked = msg_box.addButton(
                    f"Delete Only Unlinked ({len(safe_rows)})", QMessageBox.ActionRole
                )
            btn_delete_all = msg_box.addButton(
                f"Delete All Selected ({len(checked_rows)})" if safe_rows else "Delete Anyway",
                QMessageBox.DestructiveRole,
            )
            msg_box.setDefaultButton(btn_cancel)
            msg_box.exec_()

            clicked = msg_box.clickedButton()
            if clicked == btn_cancel or clicked is None:
                return
            if btn_unlinked is not None and clicked == btn_unlinked:
                checked_rows = safe_rows
        else:
            confirm_msg = f"Mark {len(checked_rows)} selected record(s) as deleted?"
            reply = QMessageBox.question(
                dialog,
                "Delete Selected Records",
                confirm_msg,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reply != QMessageBox.Yes:
                return

    if main_layer and main_layer.isValid() and not main_layer.isEditable():
        try:
            main_layer.startEditing()
        except Exception as exc:
            if hasattr(dialog, "_log_error"):
                dialog._log_error(f"Error starting edit on main building points layer: {exc}")

    if layer and layer.isValid() and not layer.isEditable():
        try:
            layer.startEditing()
        except Exception:
            pass

    deleted_count = 0
    unmatched_count = 0
    seen_unique_keys = set()

    # Freeze table sorting, signals, and repaints during batch delete so row indices never shift mid-loop
    was_sorting_enabled = table.isSortingEnabled() if hasattr(table, "isSortingEnabled") else False
    if was_sorting_enabled:
        table.setSortingEnabled(False)
    was_signals_blocked = table.blockSignals(True) if hasattr(table, "blockSignals") else False
    if hasattr(table, "setProperty"):
        table.setProperty("is_populating", True)
    if hasattr(table, "setUpdatesEnabled"):
        table.setUpdatesEnabled(False)
    if hasattr(dialog, "_suppress_dirty_ui_refresh"):
        dialog._suppress_dirty_ui_refresh = True

    total_to_del = len(checked_rows)
    if hasattr(dialog, "_start_process_progress"):
        dialog._start_process_progress(
            f"Deleting {total_to_del:,} selected record(s)...",
            initial=0,
            total_items=total_to_del,
        )

    _del_main_layer = (
        dialog._get_or_load_main_building_layer()
        if (dialog and hasattr(dialog, "_get_or_load_main_building_layer"))
        else None
    )
    _del_main_edit = False
    _del_err_edit = False
    _del_main_blocked = False
    _del_err_blocked = False
    if _del_main_layer and _del_main_layer.isValid():
        try:
            if not _del_main_layer.isEditable():
                _del_main_layer.startEditing()
            if _del_main_layer.isEditable():
                _del_main_blocked = _del_main_layer.blockSignals(True)
                _del_main_layer.beginEditCommand("Delete Selected Features")
                _del_main_edit = True
        except Exception:
            pass
    if layer and layer.isValid() and layer is not _del_main_layer:
        try:
            if not layer.isEditable():
                layer.startEditing()
            if layer.isEditable():
                _del_err_blocked = layer.blockSignals(True)
                layer.beginEditCommand("Delete Selected Features")
                _del_err_edit = True
        except Exception:
            pass
    _del_step = max(1, total_to_del // 25)

    try:
        for idx_i, r in enumerate(checked_rows, start=1):
            item0 = table.item(r, 0)
            if not item0:
                continue
            s_fid = item0.data(Qt.UserRole)
            u_str = item0.data(Qt.UserRole + 1)
            e_fid = item0.data(Qt.UserRole + 3)
            df_f = item0.data(Qt.UserRole + 4)
            sf_f = item0.data(Qt.UserRole + 6)
            sf_u = item0.data(Qt.UserRole + 7)

            if _has_valid_id(sf_f):
                best_f = sf_f
                # When sf_fid is explicitly known, never pass df_map_uuid as map_uuid (prevents matching a different GeoJSON feature)
                best_u = str(sf_u).strip() if _has_valid_id(sf_u) else ""
            elif _has_valid_id(s_fid) and not _has_valid_id(df_f) and s_fid != e_fid:
                best_f = s_fid
                best_u = str(sf_u).strip() if _has_valid_id(sf_u) else (str(u_str).strip() if _has_valid_id(u_str) else "")
            else:
                best_f = None
                best_u = str(sf_u).strip() if _has_valid_id(sf_u) else ""

            ukey = make_unique_feature_key(best_f if best_f is not None else s_fid, best_u)

            # Find action button if present in row
            row_del_btn = None
            act_w = table.cellWidget(r, table.columnCount() - 1)
            if act_w:
                for child in act_w.findChildren(QPushButton):
                    if child.text() in ("Delete", "Deleted"):
                        row_del_btn = child
                        break

            was_marked = mark_feature_deleted(
                dialog,
                val_id,
                layer,
                table,
                source_fid=best_f,
                map_uuid=best_u,
                err_fid=e_fid,
                button=row_del_btn,
                prompt_confirm=False,
                target_status="deleted",
                target_row=r,
                _batch_mode=True,
            )
            item0.setCheckState(Qt.Unchecked)

            if was_marked is True:
                if ukey:
                    seen_unique_keys.add(ukey)
                    seen_unique_keys.add(ukey.lower())
                deleted_count += 1
            else:
                unmatched_count += 1
            if hasattr(dialog, "_update_process_progress") and (idx_i % _del_step == 0 or idx_i == total_to_del):
                dialog._update_process_progress(idx_i, total_items=total_to_del)

        # Synchronize all other rows in the table that share any seen_unique_keys
        if seen_unique_keys:
            for r in range(table.rowCount()):
                item0 = table.item(r, 0)
                if not item0:
                    continue
                r_sf_f = item0.data(Qt.UserRole + 6)
                r_s_fid = item0.data(Qt.UserRole)
                r_sf_u = item0.data(Qt.UserRole + 7)
                r_u = item0.data(Qt.UserRole + 1)
                r_f = r_sf_f if _has_valid_id(r_sf_f) else r_s_fid
                r_u_str = r_sf_u if _has_valid_id(r_sf_u) else (r_u if _has_valid_id(r_u) else "")
                r_ukey = make_unique_feature_key(r_f, r_u_str)
                if r_ukey and (r_ukey in seen_unique_keys or r_ukey.lower() in seen_unique_keys):
                    for c in range(1, table.columnCount() - 1):
                        h_it = table.horizontalHeaderItem(c)
                        h_text = h_it.text().strip().lower() if h_it else ""
                        if h_text in ("is_deleted", "sf_is_deleted"):
                            cell_item = table.item(r, c)
                            if cell_item:
                                cell_item.setText("true")
                                if hasattr(dialog, "_style_table_cell"):
                                    dialog._style_table_cell(cell_item, "deleted")
    finally:
        if _del_main_edit and _del_main_layer and _del_main_layer.isValid():
            try:
                _del_main_layer.endEditCommand()
            except Exception:
                pass
            try:
                _del_main_layer.blockSignals(_del_main_blocked)
            except Exception:
                pass
        if _del_err_edit and layer and layer.isValid():
            try:
                layer.endEditCommand()
            except Exception:
                pass
            try:
                layer.blockSignals(_del_err_blocked)
            except Exception:
                pass
        if hasattr(dialog, "_suppress_dirty_ui_refresh"):
            dialog._suppress_dirty_ui_refresh = False
        if was_sorting_enabled and hasattr(table, "setSortingEnabled"):
            table.setSortingEnabled(True)
        if hasattr(table, "blockSignals"):
            table.blockSignals(was_signals_blocked)
        if hasattr(table, "setUpdatesEnabled"):
            table.setUpdatesEnabled(True)
        if hasattr(table, "setProperty"):
            table.setProperty("is_populating", False)

    if combo_actions:
        combo_actions.setItemText(0, "Actions")
    elif btn_actions:
        btn_actions.setText("Actions ▾")
    if btn_update_selected:
        btn_update_selected.setText("Apply Fix Action")
        btn_update_selected.setEnabled(False)

    if deleted_count == 0:
        msg = (
            f"• Marked as deleted: 0 record(s)\n"
            f"• Not deleted: {len(checked_rows)} record(s)\n"
            "  Reason: These records do not have a matching point on the map layer."
        )
        if QMessageBox:
            QMessageBox.warning(dialog, "No Records Deleted", msg)
        if hasattr(dialog, "lbl_footer_status") and dialog.lbl_footer_status:
            dialog.lbl_footer_status.setText("No records were deleted (no matching point found on the map).")
        return False

    if hasattr(dialog, "_mark_unsaved_table_edit"):
        dialog._mark_unsaved_table_edit()
    if unmatched_count > 0:
        status_msg = (
            f"• Marked as deleted: {deleted_count} record(s)\n"
            f"• Not deleted: {unmatched_count} record(s)\n"
            "  Reason: Those records do not have a matching point on the map layer.\n\n"
            "These changes are not saved yet.\n"
            "Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo."
        )
        if QMessageBox:
            QMessageBox.warning(dialog, "Partially Deleted", status_msg)
        footer_txt = f"Marked {deleted_count} of {len(checked_rows)} record(s) as deleted. Click 'Save Changes' (Ctrl+S) to keep them."
    else:
        footer_txt = (
            f"Marked {deleted_count} record(s) as deleted. "
            "Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo."
        )
    if hasattr(dialog, "lbl_footer_status") and dialog.lbl_footer_status:
        dialog.lbl_footer_status.setText(footer_txt)
    if hasattr(dialog, "iface") and dialog.iface and dialog.iface.mapCanvas():
        dialog.iface.mapCanvas().refresh()
    return True


def mark_feature_deleted(
    dialog: Any,
    val_id: str,
    layer: Any,
    table: Any,
    source_fid: Any = None,
    map_uuid: Optional[str] = None,
    err_fid: Any = None,
    button: Optional[Any] = None,
    prompt_confirm: bool = True,
    target_status: Optional[str] = None,
    target_row: Optional[int] = None,
    _batch_mode: bool = False,
) -> None:
    """
    Mark a single feature as deleted by setting its boolean 'is_deleted' column to True
    (or False if restoring). Does not modify the status column.
    Updates the QTableWidget cell, the memory result layer, and the primary
    Geotagged Building Points layer (ready for Ctrl+S persistence).
    """
    if not is_valid_qobject(dialog) or not is_valid_qobject(table):
        return

    # 1. Locate target row in table dynamically to be immune against sorting/filtering
    if target_row is None:
        for r in range(table.rowCount()):
            item0 = table.item(r, 0)
            if not item0:
                continue
            r_err_fid = item0.data(Qt.UserRole + 3)
            r_source_fid = item0.data(Qt.UserRole)
            r_uuid = str(item0.data(Qt.UserRole + 1) or "").strip()

            if err_fid is not None and r_err_fid == err_fid:
                target_row = r
                break
            if source_fid is not None and r_source_fid == source_fid:
                target_row = r
                break
            if map_uuid and r_uuid == str(map_uuid).strip():
                target_row = r
                break

    # 2. Locate is_deleted column in table
    del_col_indices = []
    for c in range(1, table.columnCount() - 1):
        h_it = table.horizontalHeaderItem(c)
        h_text = h_it.text().strip().lower() if h_it else ""
        if h_text in ("is_deleted", "sf_is_deleted"):
            del_col_indices.append(c)

    # If table doesn't have is_deleted column, insert it before Action
    if not del_col_indices:
        act_col = table.columnCount() - 1
        table.insertColumn(act_col)
        if QTableWidgetItem:
            table.setHorizontalHeaderItem(act_col, QTableWidgetItem("is_deleted"))
        del_col_indices.append(act_col)
        prev_pop_col = table.property("is_populating") if hasattr(table, "property") else False
        table.setProperty("is_populating", True)
        try:
            for r in range(table.rowCount()):
                b_item = QTableWidgetItem("false") if QTableWidgetItem else None
                if b_item:
                    b_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                    b_item.setData(Qt.UserRole + 2, "is_deleted")
                    item0 = table.item(r, 0)
                    if item0:
                        b_item.setData(Qt.UserRole, item0.data(Qt.UserRole))
                        b_item.setData(Qt.UserRole + 1, item0.data(Qt.UserRole + 1))
                        b_item.setData(Qt.UserRole + 3, item0.data(Qt.UserRole + 3))
                        b_item.setData(Qt.UserRole + 6, item0.data(Qt.UserRole + 6))
                        b_item.setData(Qt.UserRole + 7, item0.data(Qt.UserRole + 7))
                    table.setItem(r, act_col, b_item)
        finally:
            table.setProperty("is_populating", bool(prev_pop_col))

    # 3. Determine current status and decide to_delete
    is_currently_deleted = False
    if target_row is not None:
        for c in del_col_indices:
            c_item = table.item(target_row, c)
            if c_item and _is_deleted_val(c_item.text()):
                is_currently_deleted = True
                break

    if target_status is not None:
        if isinstance(target_status, bool):
            to_delete = target_status
        elif str(target_status).strip().lower() in ("deleted", "true", "1"):
            to_delete = True
        else:
            to_delete = False
    elif is_currently_deleted:
        if prompt_confirm and QMessageBox:
            reply = QMessageBox.question(
                dialog,
                "Restore Record?",
                f"Record #{source_fid if source_fid is not None else err_fid} is currently marked as deleted.\n\n"
                f"Do you want to restore it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
        to_delete = False
    else:
        to_delete = True

    bool_val = True if to_delete else False
    bool_str = "true" if to_delete else "false"

    # 6. Update Primary Geotagged Building Points Layer (main_layer) FIRST so we verify persistence
    main_layer = dialog._get_or_load_main_building_layer() if hasattr(dialog, "_get_or_load_main_building_layer") else None
    has_main_layer = bool(main_layer and hasattr(main_layer, "isValid") and main_layer.isValid())
    main_updated = False
    if has_main_layer:
        main_feat = dialog._find_main_feature(main_layer, fid=source_fid, map_uuid=map_uuid) if hasattr(dialog, "_find_main_feature") else None
        if main_feat and main_feat.isValid():
            if not main_layer.isEditable():
                try:
                    main_layer.startEditing()
                except Exception:
                    pass

            m_del_indices = [
                main_layer.fields().indexOf(fld.name())
                for fld in main_layer.fields()
                if fld.name().lower() in ("is_deleted", "sf_is_deleted")
            ]
            if not m_del_indices:
                try:
                    new_fld = QgsField("is_deleted", QVariant.Bool)
                    if hasattr(main_layer, "addAttribute") and main_layer.isEditable() and getattr(main_layer, "providerType", lambda: "memory")() != "memory":
                        main_layer.addAttribute(new_fld)
                    else:
                        main_layer.dataProvider().addAttributes([new_fld])
                        main_layer.updateFields()
                    idx = main_layer.fields().indexOf("is_deleted")
                    if idx != -1:
                        m_del_indices.append(idx)
                except Exception:
                    pass

            for m_idx in m_del_indices:
                f_type = main_layer.fields().at(m_idx).type()
                val_to_set = bool_val if f_type == QVariant.Bool else bool_str
                if main_layer.changeAttributeValue(main_feat.id(), m_idx, val_to_set):
                    main_updated = True

        if not main_updated:
            # Do not falsify table/dirty state when the Building Points layer had no matching feature
            return False

    # 4. Update QTableWidget is_deleted cells
    if target_row is not None:
        prev_pop_cell = table.property("is_populating") if hasattr(table, "property") else False
        if hasattr(table, "setProperty"):
            table.setProperty("is_populating", True)
        try:
            for c in del_col_indices:
                cell_item = table.item(target_row, c)
                if not cell_item and QTableWidgetItem:
                    cell_item = QTableWidgetItem()
                    cell_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                    table.setItem(target_row, c, cell_item)
                if cell_item:
                    cell_item.setText(bool_str)
                    if hasattr(dialog, "_style_table_cell"):
                        dialog._style_table_cell(cell_item, "deleted" if to_delete else "normal")
        finally:
            if hasattr(table, "setProperty"):
                table.setProperty("is_populating", bool(prev_pop_cell))

    # 5. Update Result Memory Layer
    if layer and hasattr(layer, "isValid") and layer.isValid():
        target_f_id = err_fid if err_fid is not None else source_fid
        if target_f_id is not None:
            if not layer.isEditable():
                try:
                    layer.startEditing()
                except Exception:
                    pass

            del_f_indices = [
                layer.fields().indexOf(fld.name())
                for fld in layer.fields()
                if fld.name().lower() in ("is_deleted", "sf_is_deleted")
            ]
            if not del_f_indices:
                try:
                    layer.dataProvider().addAttributes([QgsField("sf_is_deleted", QVariant.Bool)])
                    layer.updateFields()
                    idx = layer.fields().indexOf("sf_is_deleted")
                    if idx != -1:
                        del_f_indices.append(idx)
                except Exception:
                    pass

            try:
                tfid_int = int(str(target_f_id).strip()) if str(target_f_id).strip().lstrip("-").isdigit() else target_f_id
            except Exception:
                tfid_int = target_f_id
            for f_idx in del_f_indices:
                f_type = layer.fields().at(f_idx).type()
                val_to_set = bool_val if f_type == QVariant.Bool else bool_str
                try:
                    layer.changeAttributeValue(tfid_int, f_idx, val_to_set)
                except Exception:
                    pass

    # 7. Update Button Text & Style
    if not button and target_row is not None:
        act_w = table.cellWidget(target_row, table.columnCount() - 1)
        if act_w:
            for child in act_w.findChildren(QPushButton):
                if child.text() in ("Delete", "Deleted"):
                    button = child
                    break

    if button:
        button.setText("Deleted" if to_delete else "Delete")
        if hasattr(dialog, "_style_row_delete_button"):
            dialog._style_row_delete_button(button, is_deleted=to_delete)

    # 8. Update Footer Status (skip per-row refresh in batch mode; caller refreshes once at end)
    if not _batch_mode:
        disp_fid = source_fid if source_fid is not None else err_fid
        if hasattr(dialog, "_mark_unsaved_table_edit"):
            dialog._mark_unsaved_table_edit()
        if hasattr(dialog, "lbl_footer_status") and dialog.lbl_footer_status:
            if to_delete:
                dialog.lbl_footer_status.setText(
                    f"Marked record #{disp_fid} as deleted (is_deleted = true). Click 'Save Changes' (Ctrl+S) to keep it, or 'Discard' to undo."
                )
            else:
                dialog.lbl_footer_status.setText(
                    f"Restored record #{disp_fid} (is_deleted = false). Click 'Save Changes' (Ctrl+S) to keep it, or 'Discard' to undo."
                )

        if hasattr(dialog, "iface") and dialog.iface and dialog.iface.mapCanvas():
            dialog.iface.mapCanvas().refresh()
    return True


def sync_feature_status(
    dialog: Any,
    val_id: str,
    source_fid: Any = None,
    map_uuid: Optional[str] = None,
    new_status: Any = "deleted",
) -> None:
    """
    Synchronize a deletion status update initiated from outside the table (e.g. Review Dock)
    into the corresponding result layer tab's QTableWidget is_deleted cell.
    """
    tabs = getattr(dialog, "results_tab_widget", None) or getattr(dialog, "tab_results", None)
    if not tabs:
        return

    to_delete = _is_deleted_val(new_status)
    bool_str = "true" if to_delete else "false"

    target_table = None
    for table in tabs.findChildren(QTableWidget):
        p = table.parent()
        while p and p != tabs:
            if p.property("val_id") == val_id:
                target_table = table
                break
            p = p.parent()
        if target_table:
            break

    if target_table:
        table = target_table
        for r in range(table.rowCount()):
            item0 = table.item(r, 0)
            if not item0:
                continue
            r_fid = item0.data(Qt.UserRole)
            r_uuid = str(item0.data(Qt.UserRole + 1) or "").strip()
            if (source_fid is not None and str(r_fid) == str(source_fid)) or (map_uuid and r_uuid == str(map_uuid).strip()):
                table.setProperty("is_populating", True)
                try:
                    for c in range(1, table.columnCount() - 1):
                        h_it = table.horizontalHeaderItem(c)
                        h_text = h_it.text().strip().lower() if h_it else ""
                        if h_text in ("is_deleted", "sf_is_deleted"):
                            cell_item = table.item(r, c)
                            if not cell_item and QTableWidgetItem:
                                cell_item = QTableWidgetItem()
                                cell_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                                table.setItem(r, c, cell_item)
                            if cell_item:
                                cell_item.setText(bool_str)
                                if hasattr(dialog, "_style_table_cell"):
                                    dialog._style_table_cell(cell_item, "deleted" if to_delete else "normal")
                finally:
                    table.setProperty("is_populating", False)

                # Update row action button if present
                act_w = table.cellWidget(r, table.columnCount() - 1)
                if act_w:
                    for child in act_w.findChildren(QPushButton):
                        if child.text() in ("Delete", "Deleted"):
                            child.setText("Deleted" if to_delete else "Delete")
                            if hasattr(dialog, "_style_row_delete_button"):
                                dialog._style_row_delete_button(child, is_deleted=to_delete)
                            break
                break
    if hasattr(dialog, "_mark_unsaved_table_edit"):
        dialog._mark_unsaved_table_edit()


def run_fix(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    target_keys: Optional[Any] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Execute automated fix for soft delete (sets is_deleted to True). Does not modify status column."""
    if not main_layer or not main_layer.isValid():
        return {"success": False, "message": "The map layer is missing or could not be opened.", "fixed_count": 0, "updated_values": {}}

    target_keys_set = set(target_keys) if target_keys else set()
    target_keys_lower = {str(k).strip().lower() for k in target_keys_set if k}
    is_targeted = (target_fids is not None) or (target_uuids is not None) or bool(target_keys_set)
    target_set = _flatten_ids(target_fids) | _flatten_ids(target_uuids)

    if not main_layer.isEditable() and not main_layer.startEditing():
        return {"success": False, "message": "The map layer could not be opened for editing.", "fixed_count": 0, "updated_values": {}}

    # Locate or create is_deleted column
    del_idx = -1
    for fld in main_layer.fields():
        if fld.name().lower() in ("is_deleted", "sf_is_deleted"):
            del_idx = main_layer.fields().indexOf(fld.name())
            break
    if del_idx == -1:
        new_fld = QgsField("is_deleted", QVariant.Bool)
        if hasattr(main_layer, "addAttribute") and main_layer.isEditable() and getattr(main_layer, "providerType", lambda: "memory")() != "memory":
            main_layer.addAttribute(new_fld)
        else:
            main_layer.dataProvider().addAttributes([new_fld])
            main_layer.updateFields()
        del_idx = main_layer.fields().indexOf("is_deleted")

    f_type = main_layer.fields().at(del_idx).type() if del_idx != -1 else QVariant.Bool
    val_to_set = True if f_type == QVariant.Bool else "true"

    fixed_count = 0
    updated_values = {}
    for feat in main_layer.getFeatures():
        f_id = feat.id()
        attr_ids = set()
        feat_uuid = ""
        for col in ("sf_fid", "fid", "df_fid", "sf_map_uuid", "map_uuid", "uuid"):
            if col in main_layer.fields().names():
                try:
                    val = feat.attribute(col)
                    if val is not None and val != NULL:
                        attr_ids.update(_flatten_ids(val))
                        if not feat_uuid and col in ("sf_map_uuid", "map_uuid", "uuid"):
                            feat_uuid = str(val).strip()
                except Exception:
                    pass
        feat_ids = set(attr_ids) if attr_ids else _flatten_ids(f_id)

        cand_keys = {make_unique_feature_key(fid_val, feat_uuid) for fid_val in feat_ids}
        cand_keys.discard("")
        cand_keys_lower = {k.lower() for k in cand_keys}

        if is_targeted:
            matched = bool(target_set and (feat_ids & target_set))
            if not matched and target_keys_set:
                matched = bool(cand_keys & target_keys_set) or bool(cand_keys_lower & target_keys_lower)
            if not matched:
                continue

        if del_idx != -1:
            main_layer.changeAttributeValue(f_id, del_idx, val_to_set)

        del_payload = {
            "is_deleted": True,
            "sf_is_deleted": True,
        }
        for k in feat_ids:
            updated_values[k] = del_payload
        for ck in cand_keys:
            updated_values[ck] = del_payload
            updated_values[ck.lower()] = del_payload
        fixed_count += 1

    return {
        "success": True,
        "fixed_count": fixed_count,
        "updated_values": updated_values,
        "message": f"Marked {fixed_count} record(s) as deleted (is_deleted = true).",
    }


def restore_selected_features(
    dialog: Any,
    main_layer: Optional[QgsVectorLayer],
    table: Any,
    btn_restore_selected: Optional[Any] = None,
    prompt_confirm: bool = True,
) -> bool:
    """
    Batch restore checked/selected soft-deleted features in the Building Points (.geojson) layer
    by setting their 'is_deleted' column back to False (never touches status or other columns).
    Uses exact native main_layer feature IDs stored in Qt.UserRole.
    """
    if not is_valid_qobject(dialog) or not is_valid_qobject(table):
        return False

    checked_rows = []
    for r in range(table.rowCount()):
        if hasattr(table, "isRowHidden") and table.isRowHidden(r):
            continue
        item0 = table.item(r, 0)
        if item0 and item0.checkState() == Qt.Checked:
            checked_rows.append(r)

    if not checked_rows and hasattr(table, "selectionModel") and table.selectionModel():
        sel_rows = sorted(
            set(
                idx.row()
                for idx in table.selectionModel().selectedRows()
                if not (hasattr(table, "isRowHidden") and table.isRowHidden(idx.row()))
            )
        )
        if sel_rows:
            checked_rows = sel_rows

    if not checked_rows:
        if QMessageBox:
            QMessageBox.information(dialog, "Nothing Selected", "Please tick the box or select at least one deleted row to restore.")
        return False

    if prompt_confirm and QMessageBox:
        reply = QMessageBox.question(
            dialog,
            "Restore Deleted Records",
            f"Restore {len(checked_rows)} selected deleted record(s) back to active?\n\n"
            "Click 'Save Changes' (Ctrl+S) afterwards to keep these changes.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return False

    if (main_layer is None or not main_layer.isValid()) and hasattr(dialog, "_get_or_load_main_building_layer"):
        main_layer = dialog._get_or_load_main_building_layer()
    if not main_layer or not main_layer.isValid():
        if QMessageBox:
            QMessageBox.critical(dialog, "Map Layer Missing", "The Building Points (.geojson) layer is not loaded.")
        return False

    if not main_layer.isEditable():
        try:
            main_layer.startEditing()
        except Exception as exc:
            if QMessageBox:
                QMessageBox.critical(dialog, "Edit Failed", f"Could not open Building Points layer for editing:\n{exc}")
            return False

    m_del_indices = [
        main_layer.fields().indexOf(fld.name())
        for fld in main_layer.fields()
        if fld.name().lower() in ("is_deleted", "sf_is_deleted")
    ]
    if not m_del_indices:
        if QMessageBox:
            QMessageBox.warning(dialog, "Restore Not Applied", "No 'is_deleted' field was found on the Building Points layer.")
        return False

    del_col_indices = []
    for c in range(1, table.columnCount()):
        h_it = table.horizontalHeaderItem(c)
        h_text = h_it.text().strip().lower() if h_it else ""
        if h_text in ("is_deleted", "sf_is_deleted"):
            del_col_indices.append(c)

    restored_count = 0
    unmatched_count = 0

    was_sorting = table.isSortingEnabled() if hasattr(table, "isSortingEnabled") else False
    if was_sorting:
        table.setSortingEnabled(False)
    was_blocked = table.blockSignals(True) if hasattr(table, "blockSignals") else False
    if hasattr(table, "setProperty"):
        table.setProperty("is_populating", True)
    if hasattr(table, "setUpdatesEnabled"):
        table.setUpdatesEnabled(False)
    if hasattr(dialog, "_suppress_dirty_ui_refresh"):
        dialog._suppress_dirty_ui_refresh = True

    total_to_restore = len(checked_rows)
    if hasattr(dialog, "_start_process_progress"):
        dialog._start_process_progress(
            f"Restoring {total_to_restore:,} selected record(s)...",
            initial=0,
            total_items=total_to_restore,
        )

    main_edit_started = False
    prev_main_blocked = False
    if main_layer and main_layer.isValid() and main_layer.isEditable():
        try:
            prev_main_blocked = main_layer.blockSignals(True)
            main_layer.beginEditCommand("Restore Selected Features")
            main_edit_started = True
        except Exception:
            pass
    _res_step = max(1, total_to_restore // 25)
    try:
        for idx_i, r in enumerate(checked_rows, start=1):
            item0 = table.item(r, 0)
            if not item0:
                continue
            raw_fid = item0.data(Qt.UserRole)
            raw_uuid = str(item0.data(Qt.UserRole + 1) or "").strip()

            feat = None
            if raw_fid is not None and str(raw_fid).strip().lstrip("-").isdigit():
                try:
                    cand = main_layer.getFeature(int(str(raw_fid).strip()))
                    if cand and cand.isValid():
                        feat = cand
                except Exception:
                    feat = None
            if (not feat or not feat.isValid()) and hasattr(dialog, "_find_main_feature"):
                feat = dialog._find_main_feature(main_layer, fid=raw_fid, map_uuid=raw_uuid or None)

            if not feat or not feat.isValid():
                unmatched_count += 1
                item0.setCheckState(Qt.Unchecked)
                continue

            row_ok = False
            for m_idx in m_del_indices:
                f_type = main_layer.fields().at(m_idx).type()
                val_to_set = False if f_type == QVariant.Bool else "false"
                if main_layer.changeAttributeValue(feat.id(), m_idx, val_to_set):
                    row_ok = True

            if row_ok:
                restored_count += 1
                for c in del_col_indices:
                    cell_item = table.item(r, c)
                    if cell_item:
                        cell_item.setText("false")
                        if hasattr(dialog, "_style_table_cell"):
                            dialog._style_table_cell(cell_item, "fixed")
            else:
                unmatched_count += 1

            item0.setCheckState(Qt.Unchecked)
            if hasattr(dialog, "_update_process_progress") and (idx_i % _res_step == 0 or idx_i == total_to_restore):
                dialog._update_process_progress(idx_i, total_items=total_to_restore)
    finally:
        if main_edit_started and main_layer and main_layer.isValid():
            try:
                main_layer.endEditCommand()
            except Exception:
                pass
            try:
                main_layer.blockSignals(prev_main_blocked)
            except Exception:
                pass
        if hasattr(dialog, "_suppress_dirty_ui_refresh"):
            dialog._suppress_dirty_ui_refresh = False
        if was_sorting and hasattr(table, "setSortingEnabled"):
            table.setSortingEnabled(True)
        if hasattr(table, "blockSignals"):
            table.blockSignals(was_blocked)
        if hasattr(table, "setUpdatesEnabled"):
            table.setUpdatesEnabled(True)
        if hasattr(table, "setProperty"):
            table.setProperty("is_populating", False)

    if btn_restore_selected:
        btn_restore_selected.setText("Restore Selected")
        btn_restore_selected.setEnabled(False)

    if restored_count == 0:
        if QMessageBox:
            QMessageBox.warning(
                dialog,
                "No Records Restored",
                f"• Restored: 0 record(s)\n"
                f"• Not restored: {len(checked_rows)} record(s)\n"
                "  Reason: No matching deleted point was found on the map layer.",
            )
        return False

    if hasattr(dialog, "_mark_unsaved_table_edit"):
        dialog._mark_unsaved_table_edit()

    if unmatched_count > 0:
        if QMessageBox:
            QMessageBox.warning(
                dialog,
                "Partially Restored",
                f"• Restored: {restored_count} record(s)\n"
                f"• Not restored: {unmatched_count} record(s)\n"
                "  Reason: Those records could not be found on the map layer.\n\n"
                "These changes are not saved yet.\n"
                "Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo.",
            )
        status_msg = (
            f"Restored {restored_count} of {len(checked_rows)} record(s). "
            "Click 'Save Changes' (Ctrl+S) to keep them."
        )
    else:
        status_msg = (
            f"Restored {restored_count} record(s). "
            "Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo."
        )
    if hasattr(dialog, "lbl_footer_status") and dialog.lbl_footer_status:
        dialog.lbl_footer_status.setText(status_msg)
    if hasattr(dialog, "iface") and dialog.iface and dialog.iface.mapCanvas():
        dialog.iface.mapCanvas().refresh()
    return True
