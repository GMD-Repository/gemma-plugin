# -*- coding: utf-8 -*-
"""
CBMS MV Table Cell Editing, Feature Lookup, and Batch Fix Actions mixin.
"""
try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403

class CbmsmvActionsMixin:
    def _on_table_item_changed(
        self,
        val_id: str,
        layer: QgsVectorLayer,
        table: QTableWidget,
        item: QTableWidgetItem,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
    ):
        """Handle checkbox toggles and direct cell value editing."""
        if hasattr(table, "property") and table.property("is_populating"):
            return

        col = item.column()
        row = item.row()

        # Case 1: Checkbox toggled in Column 0
        if col == 0:
            checked_count = sum(
                1 for r in range(table.rowCount())
                if table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked
            )
            if combo_actions:
                combo_actions.setItemText(0, "Actions")
            elif btn_actions:
                btn_actions.setText("Actions ▾")
            if btn_update_selected:
                is_dedup_selected = bool(
                    combo_actions and str(combo_actions.currentData(Qt.UserRole) or "") == "deduplicate_features"
                )
                btn_update_selected.setText(f"Apply Fix Action ({checked_count})" if checked_count > 0 else "Apply Fix Action")
                btn_update_selected.setEnabled(checked_count > 0 or is_dedup_selected)
            return

        # Case 2: Action column
        if col >= table.columnCount() - 1:
            return

        # Case 3: Data attribute cell edited in-place
        field_name = item.data(Qt.UserRole + 2)
        if not field_name:
            h_it = table.horizontalHeaderItem(col)
            field_name = h_it.text().strip() if h_it else ""
            if field_name:
                item.setData(Qt.UserRole + 2, field_name)

        if not field_name:
            return

        fn_lower = str(field_name).strip().lower()
        if fn_lower in ("fid", "sf_fid", "df_fid", "ref_fid", "x_geometry", "y_geometry", "distance_m", "action", "") or fn_lower.startswith("ref_"):
            return

        chk_item = table.item(row, 0)
        target_fid = item.data(Qt.UserRole) if item.data(Qt.UserRole) is not None else (chk_item.data(Qt.UserRole) if chk_item else None)
        orig_map_uuid = item.data(Qt.UserRole + 1) or (chk_item.data(Qt.UserRole + 1) if chk_item else None)
        err_fid = item.data(Qt.UserRole + 3) if item.data(Qt.UserRole + 3) is not None else (chk_item.data(Qt.UserRole + 3) if chk_item else None)
        df_fid = item.data(Qt.UserRole + 4) if item.data(Qt.UserRole + 4) is not None else (chk_item.data(Qt.UserRole + 4) if chk_item else None)
        orig_df_uuid = item.data(Qt.UserRole + 5) or (chk_item.data(Qt.UserRole + 5) if chk_item else None)
        raw_sf_fid = next(
            (
                v for v in (
                    item.data(Qt.UserRole + 6),
                    chk_item.data(Qt.UserRole + 6) if chk_item else None,
                )
                if v is not None and str(v).strip() not in ("", "NULL", "None")
            ),
            None,
        )
        sf_fid = (
            raw_sf_fid
            if raw_sf_fid is not None
            else (
                target_fid
                if (df_fid is None or str(df_fid).strip() in ("", "NULL", "None")) and target_fid != err_fid
                else None
            )
        )
        orig_sf_uuid = item.data(Qt.UserRole + 7) or (chk_item.data(Qt.UserRole + 7) if chk_item else None) or orig_map_uuid

        new_val_str = item.text().strip()
        is_del_field = fn_lower in ("is_deleted", "sf_is_deleted")

        # Handle boolean is_deleted editing: parse any input gracefully
        if is_del_field:
            raw_clean = new_val_str.lower()
            is_del = raw_clean in ("true", "1", "t", "yes", "y", "deleted")
            normalized_str = "true" if is_del else "false"
            bool_to_save = is_del

            # Normalize the text in the cell if user typed something else (e.g. "yes", "T", "random text")
            if item.text() != normalized_str:
                table.setProperty("is_populating", True)
                try:
                    item.setText(normalized_str)
                finally:
                    table.setProperty("is_populating", False)

            # Style the cell based on deletion state
            self._style_table_cell(item, "deleted" if is_del else "normal")

            # Update row action button if present
            act_w = table.cellWidget(row, table.columnCount() - 1)
            if act_w:
                for child in act_w.findChildren(QPushButton):
                    if child.text() in ("Delete", "Deleted"):
                        child.setText("Deleted" if is_del else "Delete")
                        self._style_row_delete_button(child, is_deleted=is_del)

            # 1. Update in results memory layer
            if layer and layer.isValid():
                f_idx = layer.fields().indexOf(field_name)
                if f_idx != -1:
                    if not layer.isEditable():
                        layer.startEditing()
                    f_type = layer.fields().at(f_idx).type()
                    val_to_set_layer = bool_to_save if f_type == QVariant.Bool else normalized_str
                    layer.changeAttributeValue(err_fid if err_fid is not None else target_fid, f_idx, val_to_set_layer)

            # 2. Update main building points layer
            main_layer = self._get_or_load_main_building_layer()
            if main_layer and main_layer.isValid():
                main_feat = self._find_main_feature(main_layer, fid=sf_fid, map_uuid=orig_sf_uuid or orig_map_uuid)
                if main_feat:
                    target_m_name = (
                        field_name[3:]
                        if (field_name.startswith("sf_") and field_name not in [f.name() for f in main_layer.fields()])
                        else field_name
                    )
                    m_idx = main_layer.fields().indexOf(target_m_name)
                    if m_idx != -1:
                        if not main_layer.isEditable():
                            main_layer.startEditing()
                        m_type = main_layer.fields().at(m_idx).type()
                        val_to_set_main = bool_to_save if m_type == QVariant.Bool else normalized_str
                        main_layer.changeAttributeValue(main_feat.id(), m_idx, val_to_set_main)

            getattr(self, "_mark_unsaved_table_edit", lambda: None)()
            self.lbl_footer_status.setText(
                f"Set '{field_name}' = '{normalized_str}' ({'deleted' if is_del else 'active'}) for feature FID #{sf_fid} (Press Ctrl+S to save)"
            )
            return

        # 1. Update in results memory layer
        if layer and layer.isValid():
            f_idx = layer.fields().indexOf(field_name)
            if f_idx != -1:
                if not layer.isEditable():
                    layer.startEditing()
                layer.changeAttributeValue(err_fid if err_fid is not None else target_fid, f_idx, new_val_str)

        # Check if this column is a UUID/mapid column
        UUID_FIELD_NAMES = ("map_uuid", "mapid", "sf_map_uuid", "df_map_uuid", "df_mapid", "sf_mapid", "uuid")
        is_uuid_edit = fn_lower in UUID_FIELD_NAMES

        applied_to_form2 = False
        applied_to_main = False

        # 2. Update Form 2 layer and buffer for disk save if it's a df_ column OR a uuid edit
        if fn_lower.startswith("df_") or is_uuid_edit:
            clean_prop = field_name[3:] if fn_lower.startswith("df_") else field_name
            form2_layer = self._get_or_load_form2_layer()
            if form2_layer and form2_layer.isValid():
                form2_feat = self._find_form2_feature(
                    form2_layer, fid=df_fid, map_uuid=orig_df_uuid or orig_map_uuid
                )
                if form2_feat:
                    target_f_name = None
                    if is_uuid_edit:
                        for cand in ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid"):
                            idx = form2_layer.fields().lookupField(cand)
                            if idx != -1:
                                target_f_name = form2_layer.fields().at(idx).name()
                                break
                    if not target_f_name:
                        for cand in (clean_prop, field_name, f"df_{clean_prop}"):
                            idx = form2_layer.fields().lookupField(cand)
                            if idx != -1:
                                target_f_name = form2_layer.fields().at(idx).name()
                                break
                    if target_f_name:
                        f_idx = form2_layer.fields().indexOf(target_f_name)
                        if f_idx != -1:
                            if not form2_layer.isEditable():
                                form2_layer.startEditing()
                            form2_layer.changeAttributeValue(form2_feat.id(), f_idx, new_val_str)
                            applied_to_form2 = True

            # Always anchor pending edits by original disk uuid/fid so disk save matches record correctly
            disk_uuid = orig_df_uuid or orig_map_uuid
            rec_k = f"fid_{df_fid}" if df_fid is not None else f"uuid_{disk_uuid}"
            if rec_k not in self._pending_json_edits:
                self._pending_json_edits[rec_k] = {
                    "df_fid": df_fid,
                    "uuid": disk_uuid,
                    "props": {},
                }
            if is_uuid_edit:
                # Store under all common key aliases so both CSV (mapid) and GeoJSON/JSON (map_uuid) match
                self._pending_json_edits[rec_k]["props"]["map_uuid"] = new_val_str
                self._pending_json_edits[rec_k]["props"]["mapid"] = new_val_str
                self._pending_json_edits[rec_k]["props"]["df_map_uuid"] = new_val_str
                self._pending_json_edits[rec_k]["props"]["df_mapid"] = new_val_str
            else:
                self._pending_json_edits[rec_k]["props"][clean_prop] = new_val_str

            if is_uuid_edit or fn_lower in ("df_map_uuid", "df_mapid"):
                item.setData(Qt.UserRole + 5, new_val_str)
                if chk_item:
                    chk_item.setData(Qt.UserRole + 5, new_val_str)

            if not is_uuid_edit:
                self.lbl_footer_status.setText(f"Updated '{clean_prop}' = '{new_val_str}' for Form 2 record (Press Ctrl+S to save)")

        # 3. Update main building points layer in memory if it's an sf_ / unprefixed column OR a uuid edit
        if (not fn_lower.startswith("df_")) or is_uuid_edit:
            main_layer = self._get_or_load_main_building_layer()
            if main_layer and main_layer.isValid():
                main_feat = self._find_main_feature(
                    main_layer,
                    fid=sf_fid,
                    map_uuid=orig_sf_uuid or orig_map_uuid or orig_df_uuid,
                    is_editing_uuid=is_uuid_edit,
                )
                if main_feat:
                    target_m_name = None
                    if is_uuid_edit:
                        for cand in ("map_uuid", "sf_map_uuid", "mapid", "uuid"):
                            idx = main_layer.fields().lookupField(cand)
                            if idx != -1:
                                target_m_name = main_layer.fields().at(idx).name()
                                break
                    if not target_m_name:
                        for cand in (field_name[3:] if field_name.startswith("sf_") else field_name, field_name):
                            idx = main_layer.fields().lookupField(cand)
                            if idx != -1:
                                target_m_name = main_layer.fields().at(idx).name()
                                break
                    if target_m_name:
                        m_idx = main_layer.fields().indexOf(target_m_name)
                        if m_idx != -1:
                            if not main_layer.isEditable():
                                main_layer.startEditing()
                            field_type = main_layer.fields().at(m_idx).type()
                            if field_type == QVariant.Bool:
                                val_to_set = new_val_str.strip().lower() in ("true", "1", "t", "yes", "deleted")
                            else:
                                val_to_set = new_val_str
                            main_layer.changeAttributeValue(main_feat.id(), m_idx, val_to_set)
                            applied_to_main = True

            if is_uuid_edit:
                item.setData(Qt.UserRole + 7, new_val_str)
                item.setData(Qt.UserRole + 1, new_val_str)
                if chk_item:
                    chk_item.setData(Qt.UserRole + 7, new_val_str)
                    chk_item.setData(Qt.UserRole + 1, new_val_str)

            if is_uuid_edit:
                status_targets = []
                if applied_to_main:
                    status_targets.append("Building Points")
                if applied_to_form2 or self._pending_json_edits:
                    status_targets.append("Form 2 Data")
                target_desc = " & ".join(status_targets) if status_targets else "layer(s)"
                self.lbl_footer_status.setText(f"Updated UUID/mapid = '{new_val_str}' for {target_desc} (Press Ctrl+S to save)")
            elif applied_to_main:
                self.lbl_footer_status.setText(f"Updated '{field_name}' = '{new_val_str}' for feature FID #{sf_fid} (Press Ctrl+S to save)")
            else:
                self._log_warning(f"Could not locate feature in main building layer for '{field_name}' = '{new_val_str}' (FID: {sf_fid}, UUID: {orig_sf_uuid}).")
                self.lbl_footer_status.setText(f"Updated '{field_name}' in table, but feature not found in building layer (Press Ctrl+S to save)")

        # Update cell styling for other fields
        if fn_lower in ("status", "sf_status"):
            is_del = (new_val_str.lower() == "deleted")
            self._style_table_cell(item, "deleted" if is_del else "modified")
            act_w = table.cellWidget(row, table.columnCount() - 1)
            if act_w:
                for child in act_w.findChildren(QPushButton):
                    if child.text() in ("Delete", "Deleted"):
                        child.setText("Deleted" if is_del else "Delete")
                        self._style_row_delete_button(child, is_deleted=is_del)
        else:
            # Subtle highlight to show cell was manually modified
            self._style_table_cell(item, "modified")
        getattr(self, "_mark_unsaved_table_edit", lambda: None)()

    def _find_main_feature(
        self,
        main_layer: QgsVectorLayer,
        fid: Any = None,
        map_uuid: Optional[str] = None,
        is_editing_uuid: bool = False,
    ) -> Optional[QgsFeature]:
        """
        Locate a feature in main_layer prioritizing fid, then fallback to map_uuid.
        Guarantees correct feature resolution even if duplicate map_uuids exist.
        """
        if not main_layer or not main_layer.isValid():
            return None

        # Clean fid to avoid checking string 'NULL' or None
        clean_fid = None
        if fid is not None and fid != NULL:
            s = str(fid).strip()
            if s and s.lower() not in ("null", "none"):
                clean_fid = int(s) if s.isdigit() else fid

        m_flds = {f.name().lower(): f.name() for f in main_layer.fields()}
        u_col = m_flds.get("map_uuid") or m_flds.get("sf_map_uuid") or m_flds.get("mapid") or m_flds.get("uuid")

        # 1. Primary: Locate by native QGIS internal feature ID ($id)
        fid_fallback_feat = None
        if clean_fid is not None:
            try:
                feat = main_layer.getFeature(int(clean_fid))
                if feat.isValid():
                    fid_fallback_feat = feat
                    clean_u = str(map_uuid).strip() if (map_uuid is not None and map_uuid != NULL) else ""
                    if clean_u.lower() in ("null", "none", "nan"):
                        clean_u = ""
                    if not clean_u or not u_col:
                        return feat
                    raw_feat_u = feat[u_col]
                    feat_u = "" if (raw_feat_u is None or raw_feat_u == NULL) else str(raw_feat_u).strip()
                    if feat_u.lower() in ("null", "none", "nan"):
                        feat_u = ""
                    if not feat_u or feat_u.lower() == clean_u.lower():
                        return feat
            except Exception:
                pass

        # 2. Fallback: Locate by map_uuid / mapid across all alias columns
        if map_uuid is not None and map_uuid != NULL:
            clean_uuid = str(map_uuid).strip().replace("'", "''")
            if clean_uuid and clean_uuid.lower() not in ("null", "none", "nan"):
                for cand_col in ("map_uuid", "sf_map_uuid", "mapid", "sf_mapid", "uuid"):
                    if cand_col in m_flds:
                        real_col = m_flds[cand_col]
                        try:
                            for f in main_layer.getFeatures(QgsFeatureRequest().setFilterExpression(f'"{real_col}" = \'{clean_uuid}\'')):
                                return f
                        except Exception:
                            pass

        # 3. Fallback: Locate by fid / sf_fid attribute if present in main_layer
        if clean_fid is not None:
            for fid_key in ("fid", "sf_fid"):
                if fid_key in m_flds:
                    try:
                        fid_attr = m_flds[fid_key]
                        if isinstance(clean_fid, int):
                            expr = f'"{fid_attr}" = {clean_fid}'
                        else:
                            expr = f'"{fid_attr}" = \'{str(clean_fid).replace(chr(39), chr(39)+chr(39))}\''
                        for f in main_layer.getFeatures(QgsFeatureRequest().setFilterExpression(expr)):
                            return f
                    except Exception:
                        pass

        # 4. Final fallback: if native FID matched a valid feature even when map_uuid differed (e.g. df_map_uuid mismatch)
        if fid_fallback_feat is not None and fid_fallback_feat.isValid():
            return fid_fallback_feat

        return None

    def _find_form2_feature(
        self,
        form2_layer: QgsVectorLayer,
        fid: Any = None,
        map_uuid: Optional[str] = None,
    ) -> Optional[QgsFeature]:
        """
        Locate a feature in form2_layer prioritizing fid, then fallback to map_uuid.
        """
        if not form2_layer or not form2_layer.isValid():
            return None

        f_names_lower = [f.name().lower() for f in form2_layer.fields()]

        # 1. Locate by fid attribute if 'fid' or 'df_fid' exists
        for fid_name in ("fid", "df_fid"):
            if fid is not None and fid_name in f_names_lower:
                try:
                    if isinstance(fid, int) or (isinstance(fid, str) and str(fid).isdigit()):
                        expr = f'"{fid_name}" = {int(fid)}'
                    else:
                        expr = f'"{fid_name}" = \'{str(fid).replace(chr(39), chr(39)+chr(39))}\''
                    for f in form2_layer.getFeatures(QgsFeatureRequest().setFilterExpression(expr)):
                        return f
                except Exception:
                    pass

        # 2. Locate by QGIS internal feature ID
        if fid is not None:
            try:
                feat = form2_layer.getFeature(int(fid))
                if feat.isValid():
                    return feat
            except Exception:
                pass

        # 3. Fallback: Locate by map_uuid or mapid
        if map_uuid:
            clean_uuid = str(map_uuid).strip().replace("'", "''")
            for uuid_col in ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid"):
                if uuid_col in f_names_lower:
                    try:
                        for f in form2_layer.getFeatures(QgsFeatureRequest().setFilterExpression(f'"{uuid_col}" = \'{clean_uuid}\'')):
                            return f
                    except Exception:
                        pass

        return None

    def _toggle_select_all(
        self,
        table: QTableWidget,
        btn_select_all: QPushButton,
        val_id: Optional[str] = None,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
    ):
        """Toggle checking/unchecking all visible rows in the table."""
        if not is_valid_qobject(self) or not is_valid_qobject(table):
            return
        visible_rows = [r for r in range(table.rowCount()) if not table.isRowHidden(r)]
        all_checked = all(
            table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked
            for r in visible_rows
        ) if visible_rows else False

        target_state = Qt.Unchecked if all_checked else Qt.Checked
        table.setProperty("is_populating", True)
        for r in visible_rows:
            it = table.item(r, 0)
            if it:
                it.setCheckState(target_state)
        table.setProperty("is_populating", False)

        checked_count = len(visible_rows) if target_state == Qt.Checked else 0
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            is_dedup_selected = bool(
                combo_actions and str(combo_actions.currentData(Qt.UserRole) or "") == "deduplicate_features"
            )
            btn_update_selected.setText(f"Apply Fix Action ({checked_count})" if checked_count > 0 else "Apply Fix Action")
            btn_update_selected.setEnabled(checked_count > 0 or is_dedup_selected)
        btn_select_all.setText("Select None" if target_state == Qt.Checked else "Select All")
        toggle_ic = QgsApplication.getThemeIcon(
            "mActionDeselectAll.svg" if target_state == Qt.Checked else "mActionSelectAll.svg"
        )
        if not toggle_ic.isNull():
            btn_select_all.setIcon(toggle_ic)

    def _delete_selected_features(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly mark checked features as 'deleted' regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        if not is_valid_qobject(table):
            return

        _del_total = sum(
            1 for _r in range(table.rowCount())
            if table.item(_r, 0) is not None and table.item(_r, 0).checkState() == Qt.Checked
        )
        self._start_process_progress(
            "Marking selected features as deleted...",
            initial=0,
            total_items=max(_del_total, 1),
        )
        try:
            from .cbms_mv_fix import cbms_mv_fix
            cbms_mv_fix.delete_selected_features(
                self,
                layer,
                table,
                combo_actions=combo_actions,
                btn_actions=btn_actions,
                btn_update_selected=btn_update_selected,
            )
            getattr(self, "_update_save_discard_ui_state", lambda: None)()
        finally:
            self._finish_process_progress()

    def _on_concatenate_ea_geocode(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly concatenate EA geocode on checked features regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("concatenate_ea_geocode", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_concatenate_bsn_geoid(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly concatenate BSN GEOID on checked features regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("concatenate_bsn_geoid", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_copy_geometry_to_coordinates(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly copy point geometry to coordinates on checked features regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("copy_geometry_to_coordinates", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_update_datafile_coordinates(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly update datafile coordinates (df_longitude, df_latitude) based on sf_longitude and sf_latitude."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("update_datafiles_coordinates", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_generate_point_geometry(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly generate point geometry for checked features regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("generate_point_geometry", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_update_point_geometry(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Directly update point geometry using sf_longitude and sf_latitude for selected/checked features."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        self._fix_selected_features("update_point_geometry", layer, table)
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)

    def _on_update_values_by_expression(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Prompt for a QGIS expression and target column, then apply to selected/checked rows."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        if not is_valid_qobject(table):
            return

        from .cbms_mv_fix.update_values_by_expression_fix import update_values_by_expression
        res = update_values_by_expression(self, layer, table)
        if res and res.get("cancelled"):
            return

        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _on_add_justification(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        **kwargs,
    ):
        """Prompt for a justification reason and append '[Justified: <val_id>] <reason>' to sf_remarks."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        if not is_valid_qobject(table):
            return

        from .cbms_mv_fix.add_justification_fix import add_justification
        res = add_justification(self, layer, table)
        if res and res.get("cancelled"):
            return

        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _on_deduplicate_features(
        self,
        *args,
        combo_actions: Optional[QComboBox] = None,
        btn_actions: Optional[Any] = None,
        btn_update_selected: Optional[QPushButton] = None,
        process_all: bool = False,
        **kwargs,
    ):
        """Directly deduplicate features regardless of validation check or file."""
        if not is_valid_qobject(self):
            return
        if len(args) >= 2 and hasattr(args[1], "rowCount"):
            layer, table = args[0], args[1]
        elif len(args) >= 3 and hasattr(args[2], "rowCount"):
            layer, table = args[1], args[2]
        else:
            layer = kwargs.get("layer")
            table = kwargs.get("table")

        if not is_valid_qobject(table):
            return

        _dup_checked = sum(
            1 for _r in range(table.rowCount())
            if table.item(_r, 0) is not None and table.item(_r, 0).checkState() == Qt.Checked
        )
        _dup_total = table.rowCount() if (process_all or _dup_checked == 0) else _dup_checked
        self._start_process_progress(
            "Checking and removing duplicates...",
            initial=0,
            total_items=max(_dup_total, 1),
        )
        try:
            from .cbms_mv_fix.deduplicate_features_fix import deduplicate_features
            deduplicate_features(
                self,
                layer,
                table,
                combo_actions=combo_actions,
                btn_actions=btn_actions,
                btn_update_selected=btn_update_selected,
                process_all=process_all,
            )
        finally:
            self._finish_process_progress()
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        elif btn_actions:
            btn_actions.setText("Actions ▾")
        if btn_update_selected:
            btn_update_selected.setText("Apply Fix Action")
            btn_update_selected.setEnabled(False)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _fix_selected_features(self, val_id: str, layer: QgsVectorLayer, table: QTableWidget):
        """Batch execute fix for all checked rows in the table, deduplicated by unique (fid + map_uuid)."""
        if not is_valid_qobject(self):
            return

        def _has_id(v: Any) -> bool:
            return v is not None and str(v).strip() not in ("", "NULL", "None", "null", "none")

        target_fids = []
        target_uuids = []
        target_rows = []
        target_err_fids = []
        target_keys = set()
        seen_keys = set()

        def _collect_row_target(r: int, item0: Any) -> None:
            s_id = item0.data(Qt.UserRole)
            u = item0.data(Qt.UserRole + 1)
            e_id = item0.data(Qt.UserRole + 3)
            df_f = item0.data(Qt.UserRole + 4)
            df_u = item0.data(Qt.UserRole + 5)
            sf_f = item0.data(Qt.UserRole + 6)
            sf_u = item0.data(Qt.UserRole + 7)

            if _has_id(sf_f):
                spatial_fid = sf_f
            elif _has_id(s_id) and not _has_id(df_f) and s_id != e_id:
                spatial_fid = s_id
            else:
                spatial_fid = None

            if spatial_fid is not None:
                best_fid = spatial_fid
            elif _has_id(df_f):
                best_fid = df_f
            elif _has_id(s_id):
                best_fid = s_id
            else:
                best_fid = e_id

            best_uuid = ""
            for cand_u in (sf_u, u, df_u):
                if _has_id(cand_u):
                    best_uuid = str(cand_u).strip()
                    break

            ukey = make_unique_feature_key(best_fid, best_uuid)
            if ukey:
                target_keys.add(ukey)
                target_keys.add(ukey.lower())
            if spatial_fid is None and best_uuid:
                uuid_only_key = make_unique_feature_key(None, best_uuid)
                if uuid_only_key:
                    target_keys.add(uuid_only_key)
                    target_keys.add(uuid_only_key.lower())

            dedup_key = ukey if ukey else f"row_{r}"
            if dedup_key in seen_keys:
                return
            seen_keys.add(dedup_key)

            target_rows.append(r)
            if _has_id(e_id):
                target_err_fids.append(e_id)

            if spatial_fid is not None:
                target_fids.append(spatial_fid)
            elif not best_uuid and _has_id(best_fid):
                target_fids.append(best_fid)
            else:
                target_fids.append(None)
            target_uuids.append(best_uuid)

        for r in range(table.rowCount()):
            if table.isRowHidden(r):
                continue
            item0 = table.item(r, 0)
            if item0 and item0.checkState() == Qt.Checked:
                _collect_row_target(r, item0)

        if not target_rows:
            # Fallback: if no checkboxes are ticked, check if rows are highlighted / selected via selectionModel
            if hasattr(table, "selectionModel") and table.selectionModel():
                sel_rows = sorted(set(idx.row() for idx in table.selectionModel().selectedRows()))
                for r in sel_rows:
                    if table.isRowHidden(r):
                        continue
                    item0 = table.item(r, 0)
                    if item0:
                        _collect_row_target(r, item0)

        if not target_fids and not target_uuids and not target_rows:
            QMessageBox.information(self, "Nothing Selected", "Please tick the checkbox or select at least one row first.")
            return

        self._execute_fix(
            val_id,
            layer,
            table,
            target_fids=target_fids,
            target_uuids=target_uuids,
            target_rows=target_rows,
            target_keys=target_keys,
            target_err_fids=target_err_fids,
        )

    def _execute_fix(
        self,
        val_id: str,
        layer: QgsVectorLayer,
        table: QTableWidget,
        target_fids: Optional[List[Any]] = None,
        target_uuids: Optional[List[str]] = None,
        target_rows: Optional[List[int]] = None,
        target_keys: Optional[Any] = None,
        target_err_fids: Optional[List[Any]] = None,
    ):
        """Execute automated fix for one or more features using registered fix handler."""
        if not is_valid_qobject(self):
            return
        handler = get_fix_handler(val_id)
        if not handler:
            QMessageBox.warning(
                self,
                "No Automatic Fix",
                f"There is no automatic fix for this check ('{val_id}'). Please edit the values directly in the table.",
            )
            return

        main_layer = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
        active_target_layer = main_layer if (main_layer and main_layer.isValid()) else layer
        if not active_target_layer or not active_target_layer.isValid():
            QMessageBox.critical(
                self,
                "Map Layer Missing",
                "The fix cannot run because the building points layer is not loaded.",
            )
            return

        if active_target_layer and active_target_layer.isValid() and not active_target_layer.isEditable():
            try:
                active_target_layer.startEditing()
            except Exception:
                pass
        if layer and layer.isValid() and layer != active_target_layer and not layer.isEditable():
            try:
                layer.startEditing()
            except Exception:
                pass

        _fix_total = len(target_rows) if target_rows else (len(target_fids) if target_fids else 0)
        self._start_process_progress(
            f"Processing {_fix_total:,} selected record(s)..." if _fix_total > 0 else "Applying fix action...",
            initial=0,
            total_items=_fix_total if _fix_total > 0 else None,
        )
        prev_suppress_handler = getattr(self, "_suppress_dirty_ui_refresh", False)
        self._suppress_dirty_ui_refresh = True
        _blocked_layers: List[Tuple[Any, bool]] = []
        for _bl in (active_target_layer, layer):
            if _bl and _bl.isValid() and all(_bl is not x[0] for x in _blocked_layers):
                try:
                    _blocked_layers.append((_bl, _bl.blockSignals(True)))
                except Exception:
                    pass
        try:
            feedback = QgsProcessingFeedback()
            try:
                if _fix_total > 0:
                    feedback.progressChanged.connect(
                        lambda p: self._update_process_progress(int((float(p) / 100.0) * _fix_total), total_items=_fix_total)
                    )
                else:
                    feedback.progressChanged.connect(
                        lambda p: self._update_process_progress(10 + int(float(p) * 0.70))
                    )
            except Exception:
                pass
            try:
                res = handler(
                    active_target_layer,
                    target_fids=target_fids,
                    target_uuids=target_uuids,
                    feedback=feedback,
                    error_layer=layer,
                    table=table,
                    dialog=self,
                    target_rows=target_rows,
                    target_keys=target_keys,
                    target_err_fids=target_err_fids,
                )
            except TypeError as te:
                te_msg = str(te).lower()
                if "keyword argument" in te_msg or "positional argument" in te_msg or "takes" in te_msg:
                    res = handler(active_target_layer, target_uuids or target_fids, feedback=feedback)
                else:
                    raise te

        except Exception as exc:
            self._finish_process_progress()
            import traceback
            err_details = traceback.format_exc()
            try:
                from qgis.core import Qgis, QgsMessageLog
                QgsMessageLog.logMessage(f"Fix execution error for '{val_id}':\n{err_details}", "CBMS MV", Qgis.Critical)
            except Exception:
                pass
            QMessageBox.critical(
                self,
                "Fix Failed",
                f"Something went wrong while applying the fix for '{val_id}':\n{exc}",
            )
            return
        finally:
            for _bl, _prev_b in _blocked_layers:
                try:
                    if _bl and _bl.isValid():
                        _bl.blockSignals(_prev_b)
                except Exception:
                    pass
            self._suppress_dirty_ui_refresh = prev_suppress_handler

        if not res.get("success"):
            self._finish_process_progress()
            if res.get("cancelled"):
                return
            QMessageBox.warning(
                self,
                res.get("title", "Fix Not Applied"),
                res.get("message", "The fix could not be applied."),
            )
            return

        self._update_process_progress(
            max(1, _fix_total - 1) if _fix_total > 1 else (1 if _fix_total == 1 else 85),
            f"Updating table ({_fix_total:,} record(s))..." if _fix_total > 0 else "Updating table...",
        )

        updated_values = res.get("updated_values", {})
        fixed_count = res.get("fixed_count", len(updated_values))

        def _non_empty(v: Any) -> bool:
            return v is not None and str(v).strip().lower() not in ("", "null", "none", "nan")

        target_rows_set = set(target_rows) if target_rows else set()
        target_err_set = {str(x).strip() for x in (target_err_fids or []) if _non_empty(x)}
        has_any_err_keys = any(isinstance(k, str) and k.startswith("err_") for k in updated_values)
        has_structured_keys = any(
            isinstance(k, str) and (k.startswith(("sf_", "err_", "df_", "row_", "uuid_")) or "_" in k)
            for k in updated_values
        )
        # Synchronize table cells and layer across all rows matching unique features
        table.setProperty("is_populating", True)
        was_table_signals_blocked = table.blockSignals(True) if hasattr(table, "blockSignals") else False
        was_sorting_enabled = table.isSortingEnabled() if hasattr(table, "isSortingEnabled") else False
        if was_sorting_enabled:
            table.setSortingEnabled(False)
        self._suppress_dirty_ui_refresh = True
        if hasattr(table, "setUpdatesEnabled"):
            table.setUpdatesEnabled(False)
        try:
            if not layer.isEditable():
                layer.startEditing()
            _sync_layer_blocked = layer.blockSignals(True) if (layer and layer.isValid()) else False
            _sync_edit_cmd = False
            if layer and layer.isValid() and layer.isEditable():
                try:
                    layer.beginEditCommand(f"Sync Fix Table ({val_id})")
                    _sync_edit_cmd = True
                except Exception:
                    pass

            layer_field_idx_map: Dict[str, int] = (
                {f.name(): idx for idx, f in enumerate(layer.fields())}
                if (layer and hasattr(layer, "fields"))
                else {}
            )
            layer_field_type_map: Dict[str, Any] = (
                {f.name(): f.type() for f in layer.fields()}
                if (layer and hasattr(layer, "fields"))
                else {}
            )
            rows_to_iter = target_rows if target_rows is not None else range(table.rowCount())
            col_count = table.columnCount()
            rows_updated_in_table = 0

            for r in rows_to_iter:
                item0 = table.item(r, 0)
                if not item0:
                    continue
                r_fid = item0.data(Qt.UserRole)
                r_uuid = str(item0.data(Qt.UserRole + 1)).strip() if _non_empty(item0.data(Qt.UserRole + 1)) else ""
                r_err_fid = item0.data(Qt.UserRole + 3)
                r_df_fid = item0.data(Qt.UserRole + 4)
                r_df_uuid = str(item0.data(Qt.UserRole + 5)).strip() if _non_empty(item0.data(Qt.UserRole + 5)) else ""
                r_sf_fid = item0.data(Qt.UserRole + 6)
                r_sf_uuid = str(item0.data(Qt.UserRole + 7)).strip() if _non_empty(item0.data(Qt.UserRole + 7)) else ""

                if _non_empty(r_sf_fid):
                    r_spatial_fid = r_sf_fid
                elif _non_empty(r_fid) and not _non_empty(r_df_fid) and r_fid != r_err_fid:
                    r_spatial_fid = r_fid
                else:
                    r_spatial_fid = None

                if r_spatial_fid is not None:
                    best_rfid = r_spatial_fid
                elif _non_empty(r_df_fid):
                    best_rfid = r_df_fid
                elif _non_empty(r_fid):
                    best_rfid = r_fid
                else:
                    best_rfid = r_err_fid

                best_ruuid = r_sf_uuid or r_uuid or r_df_uuid
                is_checked_row = (
                    (r in target_rows_set)
                    or (_non_empty(r_err_fid) and str(r_err_fid).strip() in target_err_set)
                    or (not target_rows_set and not target_err_set)
                )

                col_updates = None
                fid_candidates = []
                if is_checked_row:
                    fid_candidates.append(f"row_{r}")
                    if _non_empty(r_err_fid):
                        fid_candidates.append(f"err_{r_err_fid}")

                if r_spatial_fid is not None:
                    sf_uk = make_unique_feature_key(r_spatial_fid, best_ruuid)
                    if sf_uk:
                        fid_candidates.extend([f"sf_{sf_uk}", f"sf_{sf_uk.lower()}", sf_uk, sf_uk.lower()])
                else:
                    if _non_empty(r_df_fid):
                        df_uk = make_unique_feature_key(r_df_fid, r_df_uuid or best_ruuid)
                        if df_uk:
                            fid_candidates.extend([f"df_{df_uk}", f"df_{df_uk.lower()}"])
                    row_ukey = make_unique_feature_key(best_rfid, best_ruuid)
                    if row_ukey:
                        fid_candidates.extend([row_ukey, row_ukey.lower()])
                    if best_ruuid and (not has_any_err_keys or is_checked_row):
                        fid_candidates.append(f"uuid_{best_ruuid.lower()}")

                if is_checked_row and not has_structured_keys:
                    if r_spatial_fid is not None:
                        fid_candidates.extend([r_spatial_fid, str(r_spatial_fid)])
                    elif _non_empty(best_rfid):
                        fid_candidates.extend([best_rfid, str(best_rfid)])
                    if best_ruuid:
                        fid_candidates.extend([best_ruuid, best_ruuid.lower()])
                    fid_candidates.extend([r, str(r)])

                for cand in fid_candidates:
                    try:
                        if cand in updated_values:
                            col_updates = updated_values[cand]
                            break
                    except TypeError:
                        pass

                if col_updates:
                    rows_updated_in_table += 1
                    target_layer_fid = r_err_fid if r_err_fid is not None else r_fid
                    for c in range(1, col_count - 1):
                        c_item = table.item(r, c)
                        if c_item:
                            fname = c_item.data(Qt.UserRole + 2)
                            if fname in col_updates:
                                new_text = str(col_updates[fname])
                                c_item.setText(new_text)
                                # Highlight fixed cell in green
                                self._style_table_cell(c_item, "fixed")
                                # Also update result layer (coerce FID to int and match field type)
                                f_idx = layer_field_idx_map.get(fname, -1)
                                if f_idx != -1 and target_layer_fid is not None:
                                    try:
                                        _tfid_int = int(str(target_layer_fid).strip())
                                        _raw_v = col_updates[fname]
                                        _ft = layer_field_type_map.get(fname)
                                        if _ft == QVariant.Double:
                                            try:
                                                _typed_v = float(str(_raw_v).strip())
                                            except (ValueError, TypeError):
                                                _typed_v = new_text
                                        elif _ft in (QVariant.Int, QVariant.LongLong):
                                            try:
                                                _typed_v = int(float(str(_raw_v).strip()))
                                            except (ValueError, TypeError):
                                                _typed_v = new_text
                                        elif _ft == QVariant.Bool:
                                            _typed_v = str(_raw_v).strip().lower() in ("true", "1", "yes")
                                        else:
                                            _typed_v = new_text
                                        layer.changeAttributeValue(_tfid_int, f_idx, _typed_v)
                                    except (ValueError, TypeError):
                                        pass
                                # If fname is df_* or uuid/mapid, buffer into pending JSON edits
                                fname_l = fname.lower()
                                is_fix_uuid = fname_l in ("map_uuid", "mapid", "sf_map_uuid", "df_map_uuid", "df_mapid", "uuid")
                                if fname_l.startswith("df_") or is_fix_uuid:
                                    r_df_fid = c_item.data(Qt.UserRole + 4)
                                    r_df_uuid = c_item.data(Qt.UserRole + 5)
                                    rec_k = f"fid_{r_df_fid}" if r_df_fid is not None else f"uuid_{r_df_uuid or r_uuid}"
                                    if rec_k not in self._pending_json_edits:
                                        self._pending_json_edits[rec_k] = {
                                            "df_fid": r_df_fid,
                                            "uuid": r_df_uuid or r_uuid,
                                            "props": {},
                                        }
                                    if is_fix_uuid:
                                        self._pending_json_edits[rec_k]["props"]["map_uuid"] = new_text
                                        self._pending_json_edits[rec_k]["props"]["mapid"] = new_text
                                        self._pending_json_edits[rec_k]["props"]["df_map_uuid"] = new_text
                                        self._pending_json_edits[rec_k]["props"]["df_mapid"] = new_text
                                    else:
                                        self._pending_json_edits[rec_k]["props"][fname[3:] if fname_l.startswith("df_") else fname] = new_text

                    # Buffer Form 2 CSV/JSON persistence only for Form 2-targeted updates (never fall back to sf_fid as df_fid)
                    raw_df_fid_item = item0.data(Qt.UserRole + 4)
                    r_df_fid_buf = (
                        raw_df_fid_item
                        if (raw_df_fid_item is not None and str(raw_df_fid_item).strip() not in ("", "NULL", "None"))
                        else None
                    )
                    r_df_uuid_buf = str(item0.data(Qt.UserRole + 5) or "").strip()
                    if not r_df_uuid_buf and r_df_fid_buf is not None:
                        r_df_uuid_buf = str(r_uuid or "").strip()
                    rec_k_buf = f"fid_{r_df_fid_buf}" if r_df_fid_buf is not None else (f"uuid_{r_df_uuid_buf}" if r_df_uuid_buf else None)
                    is_form2_action = str(val_id or "").strip().lower() in (
                        "update_datafiles_coordinates",
                        "update_datafile_coordinates",
                        "generate_point_geometry",
                    )
                    if rec_k_buf and (is_form2_action or r_df_fid_buf is not None):
                        buf_props: Dict[str, str] = {}
                        for col_k, col_v in col_updates.items():
                            col_kl = str(col_k).lower()
                            if col_kl in ("map_uuid", "mapid", "df_map_uuid", "df_mapid", "uuid"):
                                buf_props["map_uuid"] = str(col_v)
                                buf_props["mapid"] = str(col_v)
                                buf_props["df_map_uuid"] = str(col_v)
                                buf_props["df_mapid"] = str(col_v)
                            elif col_kl in ("bsn_geoid", "df_bsn_geoid"):
                                buf_props["bsn_geoid"] = str(col_v)
                                buf_props["df_bsn_geoid"] = str(col_v)
                            elif col_kl in ("ea_geocode", "df_ea_geocode"):
                                buf_props["ea_geocode"] = str(col_v)
                                buf_props["df_ea_geocode"] = str(col_v)
                            elif col_kl in ("bsn", "df_bsn", "bsn_code", "df_bsn_code"):
                                buf_props["bsn"] = str(col_v)
                                buf_props["df_bsn"] = str(col_v)
                                buf_props["bsn_code"] = str(col_v)
                                buf_props["df_bsn_code"] = str(col_v)
                            elif col_kl in ("region_code", "df_region_code", "reg_code", "df_reg_code"):
                                buf_props["region_code"] = str(col_v)
                                buf_props["df_region_code"] = str(col_v)
                            elif col_kl in ("province_code", "df_province_code"):
                                buf_props["province_code"] = str(col_v)
                                buf_props["df_province_code"] = str(col_v)
                            elif col_kl in ("city_mun_code", "df_city_mun_code"):
                                buf_props["city_mun_code"] = str(col_v)
                                buf_props["df_city_mun_code"] = str(col_v)
                            elif col_kl in ("barangay_code", "df_barangay_code", "barangay__code", "df_barangay__code"):
                                buf_props["barangay_code"] = str(col_v)
                                buf_props["df_barangay_code"] = str(col_v)
                                buf_props["barangay__code"] = str(col_v)
                                buf_props["df_barangay__code"] = str(col_v)
                            elif col_kl in ("ean", "df_ean"):
                                buf_props["ean"] = str(col_v)
                                buf_props["df_ean"] = str(col_v)
                            elif col_kl in ("correspondence_code", "df_correspondence_code"):
                                buf_props["correspondence_code"] = str(col_v)
                                buf_props["df_correspondence_code"] = str(col_v)
                            elif col_kl.startswith("df_"):
                                buf_props[col_k[3:]] = str(col_v)
                                buf_props[col_k] = str(col_v)
                        if buf_props:
                            if rec_k_buf not in self._pending_json_edits:
                                self._pending_json_edits[rec_k_buf] = {
                                    "df_fid": r_df_fid_buf,
                                    "uuid": r_df_uuid_buf,
                                    "props": {},
                                }
                            self._pending_json_edits[rec_k_buf]["props"].update(buf_props)

                    # Uncheck row after successful fix
                    item0.setCheckState(Qt.Unchecked)

                    # Update the row's Fix button to show Fixed
                    action_cell = table.cellWidget(r, col_count - 1)
                    if action_cell:
                        for btn in action_cell.findChildren(QPushButton):
                            if btn.text() == "Fix":
                                btn.setText("Fixed")
                                btn.setEnabled(False)
                                self._style_row_fix_button(btn, enabled=False, fixed=True)
        finally:
            if locals().get("_sync_edit_cmd") and layer and layer.isValid():
                try:
                    layer.endEditCommand()
                except Exception:
                    pass
            if layer and layer.isValid() and "_sync_layer_blocked" in locals():
                try:
                    layer.blockSignals(_sync_layer_blocked)
                except Exception:
                    pass
            self._suppress_dirty_ui_refresh = False
            if was_sorting_enabled and hasattr(table, "setSortingEnabled"):
                table.setSortingEnabled(True)
            if hasattr(table, "blockSignals"):
                table.blockSignals(was_table_signals_blocked)
            if hasattr(table, "setUpdatesEnabled"):
                table.setUpdatesEnabled(True)
            table.setProperty("is_populating", False)

        # Refresh map canvas if available
        if self.iface:
            self.iface.mapCanvas().refresh()

        if target_rows is not None and rows_updated_in_table > 0:
            fixed_count = rows_updated_in_table
        selected_total = len(target_rows) if target_rows is not None else 0
        not_fixed_count = max(0, selected_total - fixed_count)

        # Jargon-free action label and plain-English explanation for unfixed records
        clean_act = str(val_id or "").strip().lower()
        friendly_action_map = {
            "concatenate_ea_geocode": "Fill EA Geocode",
            "concatenate_bsn_geoid": "Fill Building Serial Number ID",
            "generate_point_geometry": "Create Missing Map Points",
            "copy_geometry_to_coordinates": "Copy Map Location to Coordinates",
            "update_datafiles_coordinates": "Update Form 2 Coordinates",
            "update_datafile_coordinates": "Update Form 2 Coordinates",
            "update_point_geometry": "Move Map Point to Coordinates",
            "delete_selected_features": "Mark Selected Records as Deleted",
            "deduplicate_features": "Remove Duplicate Points",
        }
        action_label = friendly_action_map.get(clean_act, str(val_id or "Fix Action").replace("_", " ").title())

        default_skip_reason_map = {
            "concatenate_ea_geocode": (
                "One or more required location codes (Province, City/Municipality, Barangay, or EA Number) "
                "are blank, or no matching point was found on the map."
            ),
            "concatenate_bsn_geoid": (
                "The EA Geocode, Building Serial Number (BSN), or location codes are blank, "
                "or no matching point was found on the map."
            ),
            "generate_point_geometry": (
                "The record already has a point on the map, or its coordinates are missing or invalid."
            ),
            "copy_geometry_to_coordinates": (
                "No point is drawn on the map for that record yet, or no matching map point was found."
            ),
            "update_datafiles_coordinates": (
                "The map coordinates are missing or invalid, or the record is not linked to a Form 2 entry."
            ),
            "update_datafile_coordinates": (
                "The map coordinates are missing or invalid, or the record is not linked to a Form 2 entry."
            ),
            "update_point_geometry": (
                "The longitude or latitude is blank or invalid, or no matching point was found on the map."
            ),
        }
        default_skip_reason = default_skip_reason_map.get(
            clean_act,
            "Required information is missing or no matching record was found to update.",
        )
        null_cols_warn = str(res.get("null_columns_warning") or "").strip()
        custom_skip_reason = str(res.get("skip_reason") or "").strip()
        not_fixed_reason = custom_skip_reason or null_cols_warn or default_skip_reason

        if fixed_count == 0:
            self._finish_process_progress(f"No records were updated ({action_label}).")
            zero_msg = (
                f"Action: {action_label}\n\n"
                f"• Updated: 0 record(s)\n"
                f"• Not updated: {selected_total if selected_total > 0 else 'Selected'} record(s)\n"
                f"  Reason: {not_fixed_reason}"
            )
            QMessageBox.warning(
                self,
                "No Records Updated",
                zero_msg,
            )
            return

        getattr(self, "_mark_unsaved_table_edit", lambda: None)()
        count_summary = (
            f"{fixed_count} of {selected_total} selected record(s)"
            if (selected_total > fixed_count)
            else f"{fixed_count} record(s)"
        )
        self._finish_process_progress(
            f"Updated {count_summary} ({action_label}). Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo."
        )

        if not_fixed_count > 0 or null_cols_warn:
            partial_msg = (
                f"Action: {action_label}\n\n"
                f"• Updated: {fixed_count} record(s)\n"
                f"• Not updated: {not_fixed_count} record(s)\n"
                f"  Reason: {not_fixed_reason}\n\n"
                f"These changes are not saved yet.\n"
                f"Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo."
            )
            QMessageBox.warning(
                self,
                "Partially Applied",
                partial_msg,
            )
        else:
            QMessageBox.information(
                self,
                "Fix Applied",
                f"Action: {action_label}\n\n"
                f"• Updated: {fixed_count} record(s)\n\n"
                f"These changes are not saved yet.\n"
                f"Click 'Save Changes' (Ctrl+S) to keep them, or 'Discard' to undo.",
            )

