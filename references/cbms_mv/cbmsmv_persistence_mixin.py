# -*- coding: utf-8 -*-
"""
CBMS MV Dirty State, CSV/GeoJSON Persistence, Save & Discard mixin.
"""
try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403

class CbmsmvPersistenceMixin:
    def _mark_feature_deleted(
        self,
        val_id: str,
        layer: QgsVectorLayer,
        table: QTableWidget,
        source_fid: Any = None,
        map_uuid: Optional[str] = None,
        err_fid: Any = None,
        button: Optional[QPushButton] = None,
        prompt_confirm: bool = True,
        target_status: Optional[str] = None,
    ):
        """Mark a single feature as 'deleted' via cbms_mv_fix."""
        if not is_valid_qobject(self) or not is_valid_qobject(table):
            return
        from .cbms_mv_fix import cbms_mv_fix
        cbms_mv_fix.mark_feature_deleted(
            self,
            val_id,
            layer,
            table,
            source_fid=source_fid,
            map_uuid=map_uuid,
            err_fid=err_fid,
            button=button,
            prompt_confirm=prompt_confirm,
            target_status=target_status,
        )
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _sync_feature_status(
        self,
        val_id: str,
        source_fid: Any = None,
        map_uuid: Optional[str] = None,
        new_status: str = "deleted",
    ):
        """Synchronize a status update into table via cbms_mv_fix."""
        from .cbms_mv_fix import cbms_mv_fix
        cbms_mv_fix.sync_feature_status(
            self,
            val_id,
            source_fid=source_fid,
            map_uuid=map_uuid,
            new_status=new_status,
        )
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _connect_layer_dirty_signals(self, layer: Optional[QgsVectorLayer]) -> None:
        """Connect edit-buffer signals on a QGIS vector layer to refresh Save/Discard buttons live."""
        if not layer or not hasattr(layer, "isValid") or not layer.isValid():
            return
        if not hasattr(self, "_dirty_watched_layer_ids"):
            self._dirty_watched_layer_ids = set()
        try:
            lid = layer.id()
        except Exception:
            return
        if not lid or lid in self._dirty_watched_layer_ids:
            return
        self._dirty_watched_layer_ids.add(lid)
        for sig_name in ("layerModified", "editingStarted", "editingStopped", "attributeValueChanged", "geometryChanged"):
            sig = getattr(layer, sig_name, None)
            if sig is not None and hasattr(sig, "connect"):
                try:
                    sig.connect(self._on_watched_layer_dirty_changed)
                except Exception:
                    pass

    def _on_watched_layer_dirty_changed(self, *args, **kwargs) -> None:
        """Slot called whenever a watched QGIS layer's edit buffer state changes."""
        if getattr(self, "_suppress_dirty_ui_refresh", False):
            return
        if is_valid_qobject(self):
            getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _has_unsaved_changes(self) -> bool:
        """Return True if any in-memory table, Form 2, or QGIS layer buffer has unsaved edits."""
        if not is_valid_qobject(self):
            return False
        if getattr(self, "_has_unsaved_table_edits", False):
            return True
        if getattr(self, "_pending_json_edits", None):
            return True
        main_layers = (
            self._find_all_main_building_layers()
            if hasattr(self, "_find_all_main_building_layers")
            else ([self._find_existing_main_building_layer()] if hasattr(self, "_find_existing_main_building_layer") else [])
        )
        for main_layer in main_layers:
            if main_layer and main_layer.isValid():
                self._connect_layer_dirty_signals(main_layer)
                if main_layer.isEditable() and main_layer.isModified():
                    return True
        form2_layers = (
            self._find_all_form2_layers()
            if hasattr(self, "_find_all_form2_layers")
            else ([self._find_existing_form2_layer()] if hasattr(self, "_find_existing_form2_layer") else [])
        )
        for form2_layer in form2_layers:
            if form2_layer and form2_layer.isValid():
                self._connect_layer_dirty_signals(form2_layer)
                if form2_layer.isEditable() and form2_layer.isModified():
                    return True
        result_layers = getattr(self, "_result_layers", None)
        if result_layers:
            for r_info in result_layers.values():
                if isinstance(r_info, dict):
                    r_lay = r_info.get("layer")
                    if r_lay and hasattr(r_lay, "isValid") and r_lay.isValid():
                        if r_lay.isEditable() and r_lay.isModified():
                            return True
        return False

    def _mark_unsaved_table_edit(self) -> None:
        """Mark that an in-memory table or fix edit occurred and refresh Save/Discard buttons."""
        self._has_unsaved_table_edits = True
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _update_save_discard_ui_state(self) -> None:
        """Show/hide contextual Discard button and enable/disable Save Changes across all result tabs."""
        if not is_valid_qobject(self):
            return
        dirty = self._has_unsaved_changes()
        roots = []
        central = getattr(self, "_central_container", None)
        if central is not None and is_valid_qobject(central):
            roots.append(central)
        if self not in roots:
            roots.append(self)
        seen_btns = set()
        for root in roots:
            if not hasattr(root, "findChildren"):
                continue
            try:
                for btn in root.findChildren(QPushButton, "btnDiscardChanges"):
                    if id(btn) not in seen_btns and is_valid_qobject(btn):
                        seen_btns.add(id(btn))
                        btn.setVisible(dirty)
                        btn.setEnabled(dirty)
                for btn in root.findChildren(QPushButton, "btnSaveChanges"):
                    if id(btn) not in seen_btns and is_valid_qobject(btn):
                        seen_btns.add(id(btn))
                        btn.setEnabled(dirty)
                        btn.setToolTip(
                            "Commit edits on GeoJSON and Form 2 data to disk and re-run check (Ctrl+S)"
                            if dirty
                            else "No unsaved changes to save"
                        )
            except Exception:
                pass
        dock = getattr(self, "_active_review_dock", None)
        if dock is not None and is_valid_qobject(dock) and hasattr(dock, "_update_save_discard_ui_state"):
            try:
                dock._update_save_discard_ui_state()
            except Exception:
                pass

    def _on_shortcut_save(self):
        """Handle Ctrl+S shortcut, strictly scoped to this dialog/dock and its child controls."""
        if not self._is_host_window_active():
            return
        self._prompt_save_confirmation()

    def _save_csv_changes(self) -> Tuple[bool, int, str]:
        """
        Commit pending attribute edits to the Form 2 CSV file on disk.
        Returns (success: bool, updated_count: int, message: str).
        """
        form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
        if not form2_path:
            return False, 0, "Form 2 CSV Data File path is not specified."
        if not os.path.exists(form2_path):
            return False, 0, f"Form 2 CSV Data File does not exist on disk:\n{form2_path}"

        if not self._pending_json_edits:
            return True, 0, "No pending Form 2 edits."

        try:
            with open(form2_path, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.reader(f)
                try:
                    header = next(reader)
                except StopIteration:
                    return False, 0, "CSV file is empty."
                rows = list(reader)
        except Exception as e:
            return False, 0, f"Failed to read Form 2 CSV file:\n{e}"

        header_lower = [h.strip().lower() for h in header]
        fid_idx = None
        for target in ("fid", "df_fid"):
            if target in header_lower:
                fid_idx = header_lower.index(target)
                break

        uuid_idx = None
        for target in ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid", "df_uuid"):
            if target in header_lower:
                uuid_idx = header_lower.index(target)
                break

        # Locate or append updated_columns column
        updated_var_idx = header_lower.index("updated_columns") if "updated_columns" in header_lower else None
        if updated_var_idx is None:
            header.append("updated_columns")
            header_lower.append("updated_columns")
            updated_var_idx = len(header) - 1
            for r in rows:
                r.append("")

        updated_count = 0
        for rec_k, record_info in self._pending_json_edits.items():
            t_fid = record_info.get("df_fid")
            t_uuid = str(record_info.get("uuid") or "").strip()
            props = record_info.get("props", {})

            target_row_idx = None

            # 1. Match by fid column if present
            if fid_idx is not None and t_fid is not None:
                t_fid_str = str(t_fid).strip()
                for r_idx, row in enumerate(rows):
                    if fid_idx < len(row) and str(row[fid_idx]).strip() == t_fid_str:
                        target_row_idx = r_idx
                        break

            # 2. Match by 1-based row index if no explicit fid column
            if target_row_idx is None and fid_idx is None and t_fid is not None:
                try:
                    row_num = int(t_fid) - 1
                    if 0 <= row_num < len(rows):
                        target_row_idx = row_num
                except (ValueError, TypeError):
                    pass

            # 3. Match by map_uuid
            if target_row_idx is None and uuid_idx is not None and t_uuid:
                for r_idx, row in enumerate(rows):
                    if uuid_idx < len(row) and str(row[uuid_idx]).strip() == t_uuid:
                        target_row_idx = r_idx
                        break

            if target_row_idx is not None:
                row = rows[target_row_idx]
                while len(row) < len(header):
                    row.append("")

                changed_cols_for_row = []
                for prop_name, new_val in props.items():
                    clean_p = prop_name.lower()
                    clean_df_p = f"df_{clean_p}"
                    col_idx = None
                    for idx, h in enumerate(header_lower):
                        if h == clean_p or h == clean_df_p:
                            col_idx = idx
                            break
                        # Map map_uuid / mapid to CSV column headers
                        if clean_p in ("map_uuid", "mapid", "uuid", "df_map_uuid", "df_mapid"):
                            if h in ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid"):
                                col_idx = idx
                                break
                        # Map bsn_geoid / df_bsn_geoid to CSV column headers
                        if clean_p in ("bsn_geoid", "df_bsn_geoid"):
                            if h in ("bsn_geoid", "df_bsn_geoid"):
                                col_idx = idx
                                break
                        # Map ea_geocode / df_ea_geocode to CSV column headers
                        if clean_p in ("ea_geocode", "df_ea_geocode"):
                            if h in ("ea_geocode", "df_ea_geocode"):
                                col_idx = idx
                                break
                        # Map bsn / df_bsn / bsn_code to CSV column headers
                        if clean_p in ("bsn", "df_bsn", "bsn_code", "df_bsn_code"):
                            if h in ("bsn", "df_bsn", "bsn_code", "df_bsn_code"):
                                col_idx = idx
                                break
                        # Map region_code / df_region_code / reg_code to CSV column headers
                        if clean_p in ("region_code", "df_region_code", "reg_code", "df_reg_code"):
                            if h in ("region_code", "df_region_code", "reg_code", "df_reg_code"):
                                col_idx = idx
                                break

                    # Preserve original Form 2 CSV schema: only update columns that already exist in the CSV header
                    if col_idx is not None:
                        actual_col_name = header[col_idx]
                        row[col_idx] = str(new_val) if new_val is not None else ""
                        if actual_col_name.lower() != "updated_columns":
                            var_name = actual_col_name[3:] if actual_col_name.lower().startswith("df_") else actual_col_name
                            changed_cols_for_row.append(var_name)

                if changed_cols_for_row and updated_var_idx is not None:
                    existing_val = str(row[updated_var_idx]).strip() if updated_var_idx < len(row) else ""
                    existing_tokens = [t.strip() for t in existing_val.split("|") if t.strip()]
                    combined = list(dict.fromkeys(existing_tokens + changed_cols_for_row))
                    row[updated_var_idx] = "|".join(combined)

                updated_count += 1

        # Write back to Form 2 CSV file (atomic attempt with fallback for Windows file locks)
        tmp_file = form2_path + ".tmp"
        try:
            with open(tmp_file, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(rows)
            try:
                os.replace(tmp_file, form2_path)
            except PermissionError:
                # On Windows, when QGIS holds an open OGR handle on the CSV layer,
                # os.replace fails with [WinError 5] Access is denied.
                # Direct overwrite succeeds because GDAL/OS permits shared write access.
                with open(form2_path, "w", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(header)
                    writer.writerows(rows)
        except PermissionError as e:
            return False, 0, (
                f"Permission denied while saving Form 2 CSV to disk:\n{e}\n\n"
                "Tip: The file is currently open and locked by another program (e.g., Microsoft Excel).\n"
                "Please close Microsoft Excel (or the application viewing this CSV) and try saving again."
            )
        except Exception as e:
            return False, 0, f"Error saving Form 2 CSV to disk:\n{e}"
        finally:
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except Exception:
                    pass

        self._pending_json_edits.clear()

        # If a Form 2 table layer is loaded into QGIS canvas, refresh it
        if self.project:
            for lyr in self.project.mapLayers().values():
                if lyr.name().startswith("Form 2 (") or (hasattr(lyr, "source") and lyr.source() == form2_path):
                    try:
                        lyr.dataProvider().forceReload()
                        lyr.updateFields()
                        lyr.triggerRepaint()
                    except Exception:
                        pass

        return True, updated_count, f"Successfully saved {updated_count} record(s) to Form 2 CSV."

    def _save_json_changes(self) -> Tuple[bool, int, str]:
        """
        Commit pending JSON attribute edits to the Form 2 JSON file on disk.
        Returns (success: bool, updated_count: int, message: str).
        """
        form2_path = self.file_form2.filePath().strip()
        if not form2_path:
            return False, 0, "Form 2 Data File path is not specified."
        if not os.path.exists(form2_path):
            return False, 0, f"Form 2 Data File does not exist on disk:\n{form2_path}"

        if not self._pending_json_edits:
            return True, 0, "No pending JSON edits."

        try:
            with open(form2_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            return False, 0, f"Failed to read/parse Form 2 JSON file:\n{e}"

        # Locate records container (mirroring load_cbms_json in gmdhelpers)
        records = []
        if isinstance(data, list):
            records = data
        elif isinstance(data, dict):
            for key in ["records", "features", "data", "cover_page"]:
                if key in data and isinstance(data[key], list):
                    records = data[key]
                    break
            if not records:
                records = [data]

        has_fid_in_props = False
        for rec in records:
            props = rec.get("properties", rec) if isinstance(rec, dict) else {}
            if isinstance(props, dict) and any(str(k).strip().lower() == "fid" for k in props.keys()):
                has_fid_in_props = True
                break

        updated_count = 0
        for rec_key, record_info in self._pending_json_edits.items():
            t_df_fid = record_info.get("df_fid")
            t_uuid = str(record_info.get("uuid") or "").strip()
            props_to_update = record_info.get("props", {})

            target_rec = None

            # 1. Match by 1-based index if no explicit fid property exists
            if not has_fid_in_props and t_df_fid is not None:
                try:
                    idx = int(t_df_fid) - 1
                    if 0 <= idx < len(records):
                        candidate = records[idx]
                        c_props = candidate.get("properties", candidate) if isinstance(candidate, dict) else candidate
                        if isinstance(c_props, dict):
                            c_uuid = str(c_props.get("map_uuid") or c_props.get("df_map_uuid") or c_props.get("mapid") or c_props.get("df_mapid") or c_props.get("uuid") or "").strip()
                            if not t_uuid or not c_uuid or c_uuid == t_uuid:
                                target_rec = candidate
                except (ValueError, TypeError):
                    pass

            # 2. Match by explicit 'fid' in record properties
            if target_rec is None and t_df_fid is not None:
                t_fid_str = str(t_df_fid).strip()
                for rec in records:
                    if not isinstance(rec, dict):
                        continue
                    c_props = rec.get("properties", rec) if isinstance(rec.get("properties"), dict) else rec
                    if not isinstance(c_props, dict):
                        continue
                    for k, v in c_props.items():
                        if str(k).strip().lower() in ("fid", "df_fid") and str(v).strip() == t_fid_str:
                            target_rec = rec
                            break
                    if target_rec is not None:
                        break

            # 3. Match by map_uuid or mapid
            if target_rec is None and t_uuid:
                for rec in records:
                    if not isinstance(rec, dict):
                        continue
                    c_props = rec.get("properties", rec) if isinstance(rec.get("properties"), dict) else rec
                    if not isinstance(c_props, dict):
                        continue
                    for k, v in c_props.items():
                        if str(k).strip().lower() in ("map_uuid", "df_map_uuid", "mapid", "df_mapid", "uuid") and str(v).strip() == t_uuid:
                            target_rec = rec
                            break
                    if target_rec is not None:
                        break

            if target_rec is not None and isinstance(target_rec, dict):
                target_dict = (
                    target_rec.get("properties", target_rec)
                    if isinstance(target_rec.get("properties"), dict)
                    else target_rec
                )
                for prop_name, new_val in props_to_update.items():
                    matched_key = None
                    for existing_k in target_dict.keys():
                        if existing_k == prop_name or existing_k.lower() == prop_name.lower():
                            matched_key = existing_k
                            break
                    if not matched_key:
                        for existing_k in target_dict.keys():
                            if existing_k == f"df_{prop_name}" or existing_k.lower() == f"df_{prop_name}".lower():
                                matched_key = existing_k
                                break
                    if not matched_key and prop_name.lower() in ("map_uuid", "mapid", "df_map_uuid", "df_mapid", "uuid"):
                        for existing_k in target_dict.keys():
                            if existing_k.lower() in ("map_uuid", "mapid", "df_map_uuid", "df_mapid", "uuid"):
                                matched_key = existing_k
                                break

                    final_key = matched_key if matched_key else prop_name

                    existing_val = target_dict.get(final_key)
                    typed_val = new_val
                    if existing_val is not None:
                        if isinstance(existing_val, bool):
                            typed_val = str(new_val).lower() in ("true", "1", "yes", "t")
                        elif isinstance(existing_val, int) and not isinstance(existing_val, bool):
                            try:
                                typed_val = int(new_val)
                            except (ValueError, TypeError):
                                typed_val = new_val
                        elif isinstance(existing_val, float):
                            try:
                                typed_val = float(new_val)
                            except (ValueError, TypeError):
                                typed_val = new_val
                    target_dict[final_key] = typed_val

                # Track updated_columns in JSON record
                updated_key = "updated_columns"
                existing_uv = str(target_dict.get(updated_key) or "").strip()
                existing_tokens = [t.strip() for t in existing_uv.split("|") if t.strip()]
                new_tokens = [
                    (p[3:] if p.lower().startswith("df_") else p)
                    for p in props_to_update.keys()
                    if p.lower() != "updated_columns"
                ]
                if new_tokens:
                    combined = list(dict.fromkeys(existing_tokens + new_tokens))
                    target_dict[updated_key] = "|".join(combined)

                updated_count += 1

        # Write back to Form 2 JSON file (atomic attempt with fallback for Windows file locks)
        tmp_file = form2_path + ".tmp"
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            try:
                os.replace(tmp_file, form2_path)
            except PermissionError:
                with open(form2_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
        except PermissionError as e:
            return False, 0, (
                f"Permission denied while saving Form 2 JSON to disk:\n{e}\n\n"
                "Tip: The file is currently open and locked by another program or text editor.\n"
                "Please close any application holding this file and try saving again."
            )
        except Exception as e:
            return False, 0, f"Error saving Form 2 JSON to disk:\n{e}"
        finally:
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except Exception:
                    pass

        self._pending_json_edits.clear()

        # If a Form 2 table layer is loaded into QGIS canvas, refresh it
        if self.project:
            for lyr in self.project.mapLayers().values():
                if lyr.name().startswith("Form 2 (") or (hasattr(lyr, "source") and lyr.source() == form2_path):
                    try:
                        lyr.dataProvider().forceReload()
                        lyr.triggerRepaint()
                    except Exception:
                        pass

        return True, updated_count, f"Successfully saved {updated_count} record(s) to Form 2 JSON."

    def _save_changes(self, target_val_id: Optional[str] = None, skip_rerun: bool = False) -> bool:
        """
        Commit pending edits on both the Geotagged Building Points (.geojson)
        and Form 2 Data (.json) files to disk, and automatically re-run the
        validation check for the current/target validation ID.
        """
        # Ensure any active cell editor in the table commits its value
        focus_w = QApplication.focusWidget()
        if focus_w:
            if isinstance(focus_w, QLineEdit):
                parent_table = None
                curr = focus_w.parent() if hasattr(focus_w, "parent") else None
                for _ in range(32):
                    if not curr:
                        break
                    if isinstance(curr, QTableWidget):
                        parent_table = curr
                        break
                    curr = curr.parent() if hasattr(curr, "parent") else None
                if parent_table:
                    parent_table.setFocus()
            focus_w.clearFocus()

        if hasattr(self, "results_tab_widget"):
            try:
                cur_tab = self.results_tab_widget.currentWidget()
                if cur_tab:
                    for tbl in cur_tab.findChildren(QTableWidget):
                        tbl.setCurrentCell(-1, -1)
            except Exception:
                pass

        main_layers = (
            self._find_all_main_building_layers()
            if hasattr(self, "_find_all_main_building_layers")
            else []
        )
        primary_main_layer = self._get_or_load_main_building_layer()
        if primary_main_layer and primary_main_layer not in main_layers:
            main_layers.insert(0, primary_main_layer)

        geojson_saved = False
        geojson_err = None

        self._start_process_progress("Saving changes to disk...", initial=0, total_items=3)

        # 1. Commit GeoJSON Layer changes if dirty across all matching main building layers
        for main_layer in main_layers:
            if main_layer and main_layer.isValid() and main_layer.isEditable() and main_layer.isModified():
                try:
                    success = main_layer.commitChanges()
                    if success:
                        main_layer.startEditing()  # Keep editable for continued workflow
                        geojson_saved = True
                    else:
                        errors = main_layer.commitErrors()
                        geojson_err = "\n".join(errors) if errors else "Unknown commit error."
                        break
                except Exception as exc:
                    geojson_err = str(exc)
                    break

        if geojson_err:
            self._finish_process_progress("Save failed.")
            QMessageBox.critical(
                self,
                "Save Failed",
                f"Could not save changes to the building points file:\n{geojson_err}",
            )
            return False

        self._update_process_progress(1, "Saving Form 2 data...", total_items=3)

        # Reload any other non-modified duplicate layer instances pointing to the same file
        if geojson_saved:
            for main_layer in main_layers:
                if main_layer and main_layer.isValid() and not main_layer.isModified():
                    try:
                        if hasattr(main_layer, "dataProvider") and main_layer.dataProvider():
                            main_layer.dataProvider().forceReload()
                        main_layer.triggerRepaint()
                    except Exception:
                        pass

        # 2. Commit Form 2 Data (CSV or JSON) changes if dirty
        form2_saved = False
        form2_updated_count = 0
        form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
        form2_layers = (
            self._find_all_form2_layers()
            if hasattr(self, "_find_all_form2_layers")
            else []
        )
        if isinstance(self, CbmsmvDialog) or "_find_existing_form2_layer" in getattr(self, "__dict__", {}):
            form2_layer = self._find_existing_form2_layer()
        else:
            form2_layer = None
        if form2_layer is None and "_get_or_load_form2_layer" in getattr(self, "__dict__", {}):
            form2_layer = self._get_or_load_form2_layer()
        if form2_layer and form2_layer not in form2_layers:
            form2_layers.insert(0, form2_layer)

        if form2_path.lower().endswith(".csv"):
            if self._pending_json_edits:
                ok, form2_updated_count, form2_msg = self._save_csv_changes()
                if not ok:
                    QMessageBox.critical(
                        self,
                        "Save Failed",
                        f"Could not save changes to the Form 2 file:\n{form2_msg}",
                    )
                    return False
                form2_saved = True
                for f2_lyr in form2_layers:
                    if f2_lyr and f2_lyr.isValid():
                        try:
                            if f2_lyr.isEditable() and f2_lyr.isModified():
                                if getattr(f2_lyr, "providerType", lambda: "ogr")() == "memory":
                                    f2_lyr.commitChanges()
                                else:
                                    f2_lyr.rollBack()
                            if hasattr(f2_lyr, "dataProvider") and f2_lyr.dataProvider():
                                f2_lyr.dataProvider().forceReload()
                            f2_lyr.triggerRepaint()
                        except Exception:
                            pass
            elif form2_layer and form2_layer.isValid() and form2_layer.isEditable() and form2_layer.isModified():
                try:
                    success = form2_layer.commitChanges()
                    if success:
                        form2_layer.startEditing()
                        form2_saved = True
                        form2_updated_count = len(self._pending_json_edits)
                        self._pending_json_edits.clear()
                    else:
                        errors = form2_layer.commitErrors()
                        form2_err = "\n".join(errors) if errors else "Unknown commit error."
                        QMessageBox.critical(
                            self,
                            "Save Failed",
                            f"Could not save changes to the Form 2 file:\n{form2_err}",
                        )
                        return False
                except Exception as exc:
                    QMessageBox.critical(
                        self,
                        "Save Failed",
                        f"Could not save changes to the Form 2 file:\n{exc}",
                    )
                    return False
        elif form2_path.lower().endswith(".json") and self._pending_json_edits:
            ok, form2_updated_count, form2_msg = self._save_json_changes()
            if not ok:
                QMessageBox.critical(
                    self,
                    "Save Failed",
                    f"Could not save changes to the Form 2 file:\n{form2_msg}",
                )
                return False
            form2_saved = True
        elif self._pending_json_edits:
            ok, form2_updated_count, form2_msg = self._save_csv_changes()
            if not ok:
                QMessageBox.critical(
                    self,
                    "Save Failed",
                    f"Could not save changes to the Form 2 file:\n{form2_msg}",
                )
                return False
            form2_saved = True

        # Clear cached reference / Form 2 indexes so subsequent fixes read fresh disk state
        self._cached_f2_index = None
        self._cached_ref_bldg_index = None
        if hasattr(self, "_uncommitted_fid_map") and isinstance(self._uncommitted_fid_map, dict):
            self._uncommitted_fid_map.clear()

        # 3. Assemble saved message
        saved_parts = []
        if geojson_saved:
            saved_parts.append("Building Points")
        if form2_saved:
            saved_parts.append(f"Form 2 Data ({form2_updated_count} record(s))")

        if saved_parts:
            saved_msg = f"Saved changes to: {' and '.join(saved_parts)}."
        else:
            saved_msg = "There were no changes to save."

        # Clear modified flags on in-memory result layers and reset dirty state
        if hasattr(self, "_result_layers") and self._result_layers:
            for r_info in self._result_layers.values():
                if isinstance(r_info, dict):
                    r_lay = r_info.get("layer")
                    if r_lay and hasattr(r_lay, "isValid") and r_lay.isValid() and r_lay.isEditable() and r_lay.isModified():
                        try:
                            r_lay.commitChanges()
                            r_lay.startEditing()
                        except Exception:
                            pass
        self._has_unsaved_table_edits = False
        self._clear_move_point_undo_stack()
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

        # 4. Determine validation ID to re-run
        val_id = target_val_id
        if not val_id and hasattr(self, "results_tab_widget"):
            cur_widget = self.results_tab_widget.currentWidget()
            if cur_widget:
                val_id = cur_widget.property("val_id")
                if not val_id:
                    stacked = cur_widget.findChild(QStackedWidget, "stackedCategoryTables")
                    if stacked and stacked.currentWidget():
                        val_id = stacked.currentWidget().property("val_id")
                if not val_id:
                    combo = cur_widget.findChild(QComboBox, "comboCategoryChecks")
                    if combo and combo.currentData():
                        val_id = combo.currentData()
            if not val_id and self.results_tab_widget.currentIndex() > 0:
                cur_text = self.results_tab_widget.tabText(self.results_tab_widget.currentIndex())
                for r in self._rules:
                    if r["id"] in cur_text:
                        val_id = r["id"]
                        break

        # 5. Re-run validation check if a valid val_id is active (skip when dialog is closing or caller handles rerun)
        if getattr(self, "_is_closing", False) or skip_rerun:
            self._refresh_deleted_records_button()
            self._finish_process_progress(saved_msg)
            return True

        # Keep top-bar Restore Deleted (N) button count synchronized
        self._refresh_deleted_records_button()
        self._update_process_progress(2, saved_msg, total_items=3)

        if val_id:
            self._rerun_validation_check(
                val_id,
                saved_msg=saved_msg,
                trigger_full_rerun_on_clean=True,
            )
        else:
            self._finish_process_progress(saved_msg)
            QMessageBox.information(
                self,
                "Changes Saved",
                saved_msg,
            )

        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        return True

    def _save_main_layer_changes(self):
        """Backwards compatible alias for _save_changes."""
        return self._save_changes()

    def _prompt_save_confirmation(self, target_val_id: Optional[str] = None) -> bool:
        """
        Prompt user with Save / Cancel confirmation when Save Changes (or Ctrl+S) is triggered.
        """
        if not is_valid_qobject(self):
            return False

        if not self._has_unsaved_changes():
            if hasattr(self, "lbl_footer_status") and self.lbl_footer_status:
                self.lbl_footer_status.setText("There are no unsaved changes to save.")
            getattr(self, "_update_save_discard_ui_state", lambda: None)()
            return False

        # Dedicated Save / Cancel confirmation when saving from the Deleted Features page
        is_deleted_page = hasattr(self, "main_stack") and self.main_stack.currentIndex() == 2
        if is_deleted_page:
            reply = QMessageBox.question(
                self,
                "Save Changes",
                "Do you want to save your restored building point changes to disk?",
                QMessageBox.Save | QMessageBox.Cancel,
                QMessageBox.Save,
            )
            if reply != QMessageBox.Save:
                return False

            ok = self._save_changes(target_val_id=None, skip_rerun=True)
            if ok:
                self._populate_deleted_page()
                rem = self._deleted_table.rowCount() if hasattr(self, "_deleted_table") else 0
                QMessageBox.information(
                    self,
                    "Restored & Saved",
                    "Restored building point(s) have been saved.\n"
                    f"Remaining deleted building point(s): {rem:,}.\n\n"
                    "Re-run validation to include the restored point(s) in the latest checks.",
                )
            return ok

        # Special Option-2 Post-Save Prompt when saving from the Recenter Points page
        is_recenter_page = hasattr(self, "main_stack") and self.main_stack.currentIndex() == 3
        if is_recenter_page:
            form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
            has_form2 = bool(form2_path and os.path.exists(form2_path))
            moved_snapshot = dict(getattr(self, "_recenter_moved_coords", {}) or {})
            moved_cnt = len(moved_snapshot)

            if has_form2:
                msg_box = QMessageBox(self)
                msg_box.setIcon(QMessageBox.Question)
                msg_box.setWindowTitle("Save Recentered Points")
                msg_box.setText(
                    f"Save your GeoJSON building point changes to disk"
                    + (f" ({moved_cnt:,} point(s) moved)" if moved_cnt > 0 else "")
                    + "?\n\n"
                    "You can run the coordinate mismatch check right after saving to review and sync your Form 2 CSV datafile."
                )
                btn_check = msg_box.addButton("Save && Run Mismatch Check", QMessageBox.AcceptRole)
                btn_save_only = msg_box.addButton("Save Only", QMessageBox.ActionRole)
                btn_cancel = msg_box.addButton(QMessageBox.Cancel)
                msg_box.setDefaultButton(btn_check)

                # Ensure custom button labels are never clipped by QMessageBox's internal grid sizing
                for b, txt in (
                    (btn_check, "Save & Run Mismatch Check"),
                    (btn_save_only, "Save Only"),
                    (btn_cancel, "Cancel"),
                ):
                    if b is not None:
                        w = max(b.sizeHint().width(), b.fontMetrics().horizontalAdvance(txt) + 52)
                        b.setMinimumWidth(w)

                msg_box.exec_()

                clicked = msg_box.clickedButton()
                if clicked == btn_cancel or clicked is None:
                    return False

                ok = self._save_changes(target_val_id=None, skip_rerun=True)
                if not ok:
                    return False

                if hasattr(self, "_recenter_moved_coords"):
                    self._recenter_moved_coords.clear()

                if clicked == btn_check:
                    if hasattr(self, "_switch_to_results"):
                        self._switch_to_results()
                    self._rerun_validation_check(
                        "mv_2027_hp_1a_1101_map_uuid__invalid",
                        saved_msg="GeoJSON changes saved.",
                        trigger_full_rerun_on_clean=False,
                    )
                    return True

                # Save Only
                if hasattr(self, "lbl_footer_status") and self.lbl_footer_status:
                    self.lbl_footer_status.setText("GeoJSON changes saved.")
                return True

            # No Form 2 CSV configured — simple Save / Cancel without validation re-run
            reply = QMessageBox.question(
                self,
                "Save Changes",
                "Do you want to save your GeoJSON building point changes to disk?",
                QMessageBox.Save | QMessageBox.Cancel,
                QMessageBox.Save,
            )
            if reply == QMessageBox.Save:
                ok = self._save_changes(target_val_id=None, skip_rerun=True)
                if ok and hasattr(self, "_recenter_moved_coords"):
                    self._recenter_moved_coords.clear()
                return ok
            return False

        reply = QMessageBox.question(
            self,
            "Save Changes",
            "Do you want to save your changes to disk?\n\n"
            "This will update the source file(s) and re-run the current validation check.",
            QMessageBox.Save | QMessageBox.Cancel,
            QMessageBox.Save,
        )

        if reply == QMessageBox.Save:
            return self._save_changes(target_val_id)
        return False

    def _prompt_discard_confirmation(self, target_val_id: Optional[str] = None) -> bool:
        """
        Prompt user with Discard / Cancel confirmation when the contextual Discard button is clicked.
        """
        if not is_valid_qobject(self):
            return False

        if not self._has_unsaved_changes():
            getattr(self, "_update_save_discard_ui_state", lambda: None)()
            return False

        reply = QMessageBox.question(
            self,
            "Discard Changes",
            "Do you want to discard all unsaved changes?\n\n"
            "All unsaved edits will be undone and restored to the last saved state.",
            QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )

        if reply == QMessageBox.Discard:
            return self._discard_changes(target_val_id)
        return False

    def _revert_table_cells_to_original(self, table: QTableWidget, val_id: Optional[str] = None):
        """Revert all cells in table to their cached Qt.UserRole + 20 original unedited values."""
        if not table or not is_valid_qobject(table):
            return
        table.setProperty("is_populating", True)
        was_sorting = table.isSortingEnabled() if hasattr(table, "isSortingEnabled") else False
        if was_sorting:
            table.setSortingEnabled(False)
        try:
            rule = next((r for r in self._rules if r["id"] == val_id), None) if val_id else None
            target_cols = [rule["target_column"]] if (rule and rule.get("target_column")) else []
            for r in range(table.rowCount()):
                chk_it = table.item(r, 0)
                if chk_it:
                    chk_it.setCheckState(Qt.Unchecked)
                for c in range(1, table.columnCount() - 1):
                    it = table.item(r, c)
                    if it:
                        orig = it.data(Qt.UserRole + 20)
                        if orig is not None:
                            it.setText(str(orig))
                        fname = it.data(Qt.UserRole + 2)
                        if fname and fname in target_cols:
                            self._style_table_cell(it, "target")
                        else:
                            self._style_table_cell(it, "default")
                # Reset action cell buttons if present
                act_w = table.cellWidget(r, table.columnCount() - 1)
                if act_w:
                    for btn in act_w.findChildren(QPushButton):
                        if btn.text() == "Fixed":
                            btn.setText("Fix")
                            btn.setEnabled(True)
                            if hasattr(self, "_style_row_fix_button"):
                                self._style_row_fix_button(btn, enabled=True, fixed=False)
                        elif btn.text() == "Deleted":
                            btn.setText("Delete")
                            btn.setEnabled(True)
        finally:
            if was_sorting and hasattr(table, "setSortingEnabled"):
                table.setSortingEnabled(True)
            table.setProperty("is_populating", False)

    def _discard_changes(self, target_val_id: Optional[str] = None, skip_rerun: bool = False) -> bool:
        """
        Discard pending in-memory and buffer edits, restoring layers and table to disk state.
        """
        if not is_valid_qobject(self):
            return False

        # 1. Roll back ALL GeoJSON main building layers and reload from original disk file
        main_layers = (
            self._find_all_main_building_layers()
            if hasattr(self, "_find_all_main_building_layers")
            else ([self._find_existing_main_building_layer()] if hasattr(self, "_find_existing_main_building_layer") else [])
        )
        for main_layer in main_layers:
            if main_layer and main_layer.isValid():
                try:
                    if main_layer.isEditable():
                        main_layer.rollBack()
                    if hasattr(main_layer, "dataProvider") and main_layer.dataProvider():
                        main_layer.dataProvider().forceReload()
                    main_layer.updateExtents()
                    main_layer.startEditing()
                    main_layer.triggerRepaint()
                except Exception:
                    pass

        # 2. Roll back ALL Form 2 layer edits and reload from original disk file
        form2_layers = (
            self._find_all_form2_layers()
            if hasattr(self, "_find_all_form2_layers")
            else []
        )
        if isinstance(self, CbmsmvDialog) or "_find_existing_form2_layer" in getattr(self, "__dict__", {}):
            form2_layer = self._find_existing_form2_layer()
        else:
            form2_layer = None
        if form2_layer is None and "_get_or_load_form2_layer" in getattr(self, "__dict__", {}):
            form2_layer = self._get_or_load_form2_layer()
        if form2_layer and form2_layer not in form2_layers:
            form2_layers.insert(0, form2_layer)

        for f2_lyr in form2_layers:
            if f2_lyr and f2_lyr.isValid():
                try:
                    if f2_lyr.isEditable():
                        f2_lyr.rollBack()
                    if hasattr(f2_lyr, "dataProvider") and f2_lyr.dataProvider() and getattr(f2_lyr, "providerType", lambda: "ogr")() != "memory":
                        f2_lyr.dataProvider().forceReload()
                    f2_lyr.startEditing()
                    f2_lyr.triggerRepaint()
                except Exception:
                    pass

        # 3. Roll back any result layers if modified in edit buffer
        if hasattr(self, "_result_layers") and self._result_layers:
            for r_info in self._result_layers.values():
                if isinstance(r_info, dict):
                    r_lay = r_info.get("layer")
                    if r_lay and r_lay.isValid() and r_lay.isEditable() and r_lay.isModified():
                        try:
                            r_lay.rollBack()
                            r_lay.startEditing()
                        except Exception:
                            pass

        # 4. Clear pending in-memory Form 2 edits, caches, and table dirty flag
        self._pending_json_edits.clear()
        self._has_unsaved_table_edits = False
        self._clear_move_point_undo_stack()
        self._cached_f2_index = None
        self._cached_ref_bldg_index = None
        if hasattr(self, "_uncommitted_fid_map") and isinstance(self._uncommitted_fid_map, dict):
            self._uncommitted_fid_map.clear()
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

        # 5. Refresh map canvas
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

        # 6. Resolve validation ID to re-run and refresh table to disk state
        val_id = target_val_id
        results_tab = None
        try:
            results_tab = getattr(self, "results_tab_widget", None)
        except RuntimeError:
            pass

        if not val_id and results_tab:
            cur_widget = results_tab.currentWidget()
            if cur_widget:
                val_id = cur_widget.property("val_id")
                if not val_id:
                    stacked = cur_widget.findChild(QStackedWidget, "stackedCategoryTables")
                    if stacked and stacked.currentWidget():
                        val_id = stacked.currentWidget().property("val_id")
                if not val_id:
                    combo = cur_widget.findChild(QComboBox, "comboCategoryChecks")
                    if combo and combo.currentData():
                        val_id = combo.currentData()
            if not val_id and self.results_tab_widget.currentIndex() > 0:
                cur_text = self.results_tab_widget.tabText(self.results_tab_widget.currentIndex())
                for r in self._rules:
                    if r["id"] in cur_text:
                        val_id = r["id"]
                        break

        # 7. Revert ALL table widgets across all category tabs in-memory as immediate zero-latency feedback
        try:
            if hasattr(self, "results_tab_widget") and self.results_tab_widget:
                for tbl in self.results_tab_widget.findChildren(QTableWidget):
                    tbl_val_id = None
                    p_w = tbl.parentWidget()
                    while p_w is not None and p_w != self.results_tab_widget:
                        if p_w.property("val_id"):
                            tbl_val_id = p_w.property("val_id")
                            break
                        p_w = p_w.parentWidget()
                    self._revert_table_cells_to_original(tbl, tbl_val_id or val_id)
        except Exception:
            pass

        if getattr(self, "_is_closing", False) or skip_rerun:
            return True

        discard_msg = "Changes discarded. The files are back to how they were."
        if val_id:
            self._rerun_validation_check(
                val_id,
                saved_msg=discard_msg,
                trigger_full_rerun_on_clean=False,
            )
        else:
            self.lbl_footer_status.setText(discard_msg)
            QMessageBox.information(
                self,
                "Changes Discarded",
                "All unsaved changes were undone.",
            )

        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        return True

