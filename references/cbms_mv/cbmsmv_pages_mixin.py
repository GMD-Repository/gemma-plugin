# -*- coding: utf-8 -*-
"""
CBMS MV Deleted Features & Recenter Points pages mixin.
"""
try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403

class CbmsmvPagesMixin:
    def _get_deleted_building_features(
        self, count_only: bool = False, silent: bool = True
    ) -> Tuple[Optional[QgsVectorLayer], List[QgsFeature]]:
        """
        Fast, NoGeometry query returning (main_layer, list of soft-deleted features where is_deleted is True).
        Uses native QgsFeatureRequest expression filtering + NoGeometry + attribute subset to avoid lag.
        """
        main_layer = (
            self._get_or_load_main_building_layer(silent=silent)
            if hasattr(self, "_get_or_load_main_building_layer")
            else None
        )
        if not main_layer or not main_layer.isValid():
            return None, []

        del_col = None
        del_idx = -1
        for idx, fld in enumerate(main_layer.fields()):
            if fld.name().lower() in ("is_deleted", "sf_is_deleted"):
                del_col = fld.name()
                del_idx = idx
                break
        if not del_col:
            return main_layer, []

        req = QgsFeatureRequest()
        req.setFlags(QgsFeatureRequest.NoGeometry)
        req.setFilterExpression(
            f'"{del_col}" IS TRUE OR lower(to_string("{del_col}")) IN (\'true\', \'1\', \'1.0\', \'t\', \'yes\', \'y\', \'deleted\')'
        )
        if count_only and del_idx != -1:
            req.setSubsetOfAttributes([del_idx])

        try:
            deleted_feats = list(main_layer.getFeatures(req))
        except Exception:
            try:
                from .cbms_mv_fix.delete_selected_features_fix import _is_deleted_val
            except ImportError:
                from cbms_mv_fix.delete_selected_features_fix import _is_deleted_val
            fb_req = QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry)
            if count_only and del_idx != -1:
                fb_req.setSubsetOfAttributes([del_idx])
            deleted_feats = [f for f in main_layer.getFeatures(fb_req) if _is_deleted_val(f[del_col])]

        return main_layer, deleted_feats

    def _refresh_deleted_records_button(self, force: bool = False) -> int:
        """Update the top-bar 'Deleted Features (N)' button count (cached across clean view switches)."""
        if not is_valid_qobject(self) or not hasattr(self, "btn_restore_deleted"):
            return 0
        main_layer = self._get_or_load_main_building_layer(silent=True) if hasattr(self, "_get_or_load_main_building_layer") else None
        cache_key = (
            main_layer.source() if (main_layer and main_layer.isValid()) else "",
            bool(main_layer.isModified()) if (main_layer and main_layer.isValid()) else False,
            int(main_layer.featureCount()) if (main_layer and main_layer.isValid()) else 0,
        )
        if not force and getattr(self, "_deleted_count_cache_key", None) == cache_key and getattr(self, "_cached_deleted_count", None) is not None:
            del_count = int(self._cached_deleted_count)
        else:
            _, deleted_feats = self._get_deleted_building_features(count_only=True, silent=True)
            del_count = len(deleted_feats)
            self._deleted_count_cache_key = cache_key
            self._cached_deleted_count = del_count
        if hasattr(self, "main_stack") and self.main_stack.currentIndex() == 2:
            self.btn_restore_deleted.setText("Back to Results")
            return del_count
        restore_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not restore_ic.isNull():
            self.btn_restore_deleted.setIcon(restore_ic)
        self.btn_restore_deleted.setText(
            f"Deleted Features ({del_count:,})" if del_count > 0 else "Deleted Features"
        )
        self.btn_restore_deleted.setToolTip(
            f"{del_count:,} soft-deleted Building Point(s) (is_deleted = true). Click to review and restore."
            if del_count > 0
            else "No soft-deleted Building Points (is_deleted = true) found."
        )
        return del_count

    def _create_page_deleted(self) -> QWidget:
        """Create the lightweight, reusable in-window Restore Deleted View (Page 2 of main_stack)."""
        colors = self._get_theme_colors()
        page = QWidget()
        page.setObjectName("pageDeleted")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        # Header Card
        header_box = QFrame(page)
        header_box.setStyleSheet(f"""
            QFrame {{
                background-color: {colors['surface_elevated']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
            }}
        """)
        header_l = QVBoxLayout(header_box)
        header_l.setContentsMargins(10, 8, 10, 8)
        header_l.setSpacing(2)

        lbl_title = QLabel("Soft-Deleted Building Points (is_deleted = true)")
        lbl_title.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {colors['title']}; border: none;")
        header_l.addWidget(lbl_title)

        self._lbl_deleted_sub = QLabel("No soft-deleted features loaded.")
        self._lbl_deleted_sub.setWordWrap(True)
        self._lbl_deleted_sub.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']}; border: none;")
        header_l.addWidget(self._lbl_deleted_sub)
        layout.addWidget(header_box)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._edit_deleted_filter = QLineEdit(page)
        self._edit_deleted_filter.setPlaceholderText("Filter deleted rows...")
        self._edit_deleted_filter.setClearButtonEnabled(True)
        self._edit_deleted_filter.setMaximumWidth(240)
        toolbar.addWidget(self._edit_deleted_filter)

        self._btn_deleted_select_all = QPushButton("Select All", page)
        sel_all_ic = QgsApplication.getThemeIcon("mActionSelectAll.svg")
        if not sel_all_ic.isNull():
            self._btn_deleted_select_all.setIcon(sel_all_ic)
        self._btn_deleted_select_all.setCursor(Qt.PointingHandCursor)
        toolbar.addWidget(self._btn_deleted_select_all)

        self._btn_deleted_restore = QPushButton("Restore Selected", page)
        restore_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not restore_ic.isNull():
            self._btn_deleted_restore.setIcon(restore_ic)
        self._btn_deleted_restore.setCursor(Qt.PointingHandCursor)
        self._btn_deleted_restore.setEnabled(False)
        self._btn_deleted_restore.setToolTip("Set is_deleted = false for all checked/selected rows")
        self._btn_deleted_restore.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                font-weight: bold;
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid {colors['accent_light_border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            QPushButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
        """)
        toolbar.addWidget(self._btn_deleted_restore)

        self._btn_deleted_discard = QPushButton("Discard", page)
        self._btn_deleted_discard.setObjectName("btnDiscardChanges")
        if not restore_ic.isNull():
            self._btn_deleted_discard.setIcon(restore_ic)
        self._btn_deleted_discard.setVisible(False)
        self._btn_deleted_discard.setEnabled(False)
        self._btn_deleted_discard.setCursor(Qt.PointingHandCursor)
        self._btn_deleted_discard.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['danger_bg']};
                color: {colors['danger_text']};
                font-weight: bold;
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid {colors['danger_border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['danger_hover']};
                color: {colors['danger_active_text']};
            }}
        """)
        def _on_del_discard_clicked():
            if hasattr(self, "_prompt_discard_confirmation") and self._prompt_discard_confirmation():
                self._cached_deleted_count = None
                self._populate_deleted_page()

        self._btn_deleted_discard.clicked.connect(_on_del_discard_clicked)
        toolbar.addWidget(self._btn_deleted_discard)

        self._btn_deleted_save = QPushButton("Save Changes", page)
        self._btn_deleted_save.setObjectName("btnSaveChanges")
        save_ic = QgsApplication.getThemeIcon("mActionSaveEdits.svg")
        if not save_ic.isNull():
            self._btn_deleted_save.setIcon(save_ic)
        self._btn_deleted_save.setCursor(Qt.PointingHandCursor)
        self._btn_deleted_save.setToolTip("Save restored building point changes to disk (Ctrl+S)")
        self._btn_deleted_save.setEnabled(False)
        self._btn_deleted_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                font-weight: bold;
                padding: 5px 12px;
                border-radius: 4px;
                border: 1px solid {colors['accent_light_border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            QPushButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
        """)
        toolbar.addWidget(self._btn_deleted_save)

        toolbar.addStretch(1)

        btn_back = QPushButton("Back to Results", page)
        back_ic = QgsApplication.getThemeIcon("mActionShowTable.svg")
        if not back_ic.isNull():
            btn_back.setIcon(back_ic)
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.clicked.connect(self._switch_to_results)
        toolbar.addWidget(btn_back)

        layout.addLayout(toolbar)

        # Reusable Table (lazily populated when switching to Page 2)
        self._deleted_table = QTableWidget(0, 0, page)
        self._deleted_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._deleted_table.setAlternatingRowColors(True)
        self._deleted_table.verticalHeader().setVisible(True)
        self._deleted_table.verticalHeader().setCursor(Qt.PointingHandCursor)
        self._deleted_table.verticalHeader().setToolTip("Click row number to select row, toggle checkbox, and zoom to feature")
        self._deleted_main_layer = None

        def _sync_restore_btn():
            t = self._deleted_table
            if not is_valid_qobject(t) or not is_valid_qobject(self._btn_deleted_restore):
                return
            cnt = sum(
                1 for r in range(t.rowCount())
                if not t.isRowHidden(r) and t.item(r, 0) and t.item(r, 0).checkState() == Qt.Checked
            )
            self._btn_deleted_restore.setText(f"Restore Selected ({cnt})" if cnt > 0 else "Restore Selected")
            self._btn_deleted_restore.setEnabled(cnt > 0)

        self._sync_deleted_restore_btn = _sync_restore_btn

        def _zoom_to_del_row(r: int):
            t = self._deleted_table
            ml = self._deleted_main_layer
            it0 = t.item(r, 0)
            if not it0 or not ml or not ml.isValid():
                return
            fid_val = it0.data(Qt.UserRole)
            try:
                fid_int = int(fid_val)
                feat_obj = ml.getFeature(fid_int)
                if self._is_builtin_map_view_visible():
                    if feat_obj and feat_obj.isValid():
                        self._schedule_feature_preview(ml, feat_obj)
                    self.lbl_footer_status.setText(f"Focused deleted feature FID #{fid_int} in Map View")
                elif self.iface:
                    canvas = self.iface.mapCanvas()
                    self.iface.setActiveLayer(ml)
                    ml.selectByIds([fid_int])
                    if ml.isSpatial() and feat_obj and feat_obj.isValid():
                        self._zoom_main_canvas_to_feature(ml, feat_obj)
                        canvas.flashFeatureIds(ml, [fid_int])
                    self.lbl_footer_status.setText(f"Zoomed to deleted feature FID #{fid_int} in '{ml.name()}'")
            except Exception:
                pass

        def _sync_del_row_checkbox(row_idx: int, from_header: bool = False):
            t = self._deleted_table
            if t.property("is_populating"):
                return
            item0 = t.item(row_idx, 0)
            if not item0:
                return
            modifiers = QApplication.keyboardModifiers() if QApplication else Qt.NoModifier
            is_multi_modifier = bool(modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
            sel_rows = (
                sorted(set(idx.row() for idx in t.selectionModel().selectedRows()))
                if t.selectionModel()
                else [row_idx]
            )
            is_multi_selection = is_multi_modifier or (len(sel_rows) > 1 and row_idx in sel_rows)

            t.setProperty("is_populating", True)
            try:
                if is_multi_selection:
                    rows_to_check = sel_rows if (row_idx in sel_rows and len(sel_rows) > 1) else [row_idx]
                    for r in rows_to_check:
                        it = t.item(r, 0)
                        if it:
                            it.setCheckState(Qt.Checked)
                else:
                    is_already_only_checked = (
                        item0.checkState() == Qt.Checked
                        and sum(
                            1 for r in range(t.rowCount())
                            if t.item(r, 0) and t.item(r, 0).checkState() == Qt.Checked
                        ) == 1
                    )
                    if from_header and is_already_only_checked:
                        item0.setCheckState(Qt.Unchecked)
                    else:
                        for r in range(t.rowCount()):
                            it = t.item(r, 0)
                            if it:
                                it.setCheckState(Qt.Checked if r == row_idx else Qt.Unchecked)
            finally:
                t.setProperty("is_populating", False)

            _sync_restore_btn()
            _zoom_to_del_row(row_idx)

        def _on_del_item_changed(item):
            if self._deleted_table.property("is_populating"):
                return
            if item.column() == 0:
                _sync_restore_btn()

        def _on_del_row_clicked(item):
            if item.column() > 0:
                _sync_del_row_checkbox(item.row(), from_header=False)
            else:
                _zoom_to_del_row(item.row())

        def _on_del_select_all():
            t = self._deleted_table
            visible = [r for r in range(t.rowCount()) if not t.isRowHidden(r)]
            all_chk = all(t.item(r, 0) and t.item(r, 0).checkState() == Qt.Checked for r in visible) if visible else False
            state = Qt.Unchecked if all_chk else Qt.Checked
            t.setProperty("is_populating", True)
            try:
                for r in visible:
                    it0 = t.item(r, 0)
                    if it0:
                        it0.setCheckState(state)
            finally:
                t.setProperty("is_populating", False)
            self._btn_deleted_select_all.setText("Select None" if state == Qt.Checked else "Select All")
            _sync_restore_btn()

        def _on_del_filter(text: str):
            t = self._deleted_table
            q = text.strip().lower()
            t.setUpdatesEnabled(False)
            try:
                for r in range(t.rowCount()):
                    if not q:
                        t.setRowHidden(r, False)
                        continue
                    hit = any(
                        t.item(r, c) and q in t.item(r, c).text().lower()
                        for c in range(1, t.columnCount())
                    )
                    t.setRowHidden(r, not hit)
            finally:
                t.setUpdatesEnabled(True)
            _sync_restore_btn()

        def _on_restore_clicked():
            t = self._deleted_table
            _restore_total = 0
            if is_valid_qobject(t):
                for _r in range(t.rowCount()):
                    if t.isRowHidden(_r):
                        continue
                    _it0 = t.item(_r, 0)
                    if _it0 is not None and _it0.checkState() == Qt.Checked:
                        _restore_total += 1
            self._start_process_progress(
                "Restoring selected deleted features...",
                initial=0,
                total_items=max(_restore_total, 1),
            )
            try:
                from .cbms_mv_fix.delete_selected_features_fix import restore_selected_features
                restore_selected_features(
                    self, self._deleted_main_layer, self._deleted_table, btn_restore_selected=self._btn_deleted_restore
                )
                self._cached_deleted_count = None
                _sync_restore_btn()
                getattr(self, "_update_save_discard_ui_state", lambda: None)()
            finally:
                self._finish_process_progress()

        self._deleted_filter_timer = QTimer(self)
        self._deleted_filter_timer.setSingleShot(True)
        self._deleted_filter_timer.setInterval(150)
        self._deleted_filter_timer.timeout.connect(lambda: _on_del_filter(self._edit_deleted_filter.text()))

        self._deleted_table.itemChanged.connect(_on_del_item_changed)
        self._deleted_table.itemClicked.connect(_on_del_row_clicked)
        self._deleted_table.verticalHeader().sectionClicked.connect(lambda row: _sync_del_row_checkbox(row, from_header=True))
        self._deleted_table.horizontalHeader().sectionClicked.connect(lambda col: _on_del_select_all() if col == 0 else None)
        self._btn_deleted_select_all.clicked.connect(_on_del_select_all)
        self._btn_deleted_restore.clicked.connect(_on_restore_clicked)
        self._btn_deleted_save.clicked.connect(lambda: self._prompt_save_confirmation(None))
        self._edit_deleted_filter.textChanged.connect(lambda _t: self._deleted_filter_timer.start())

        layout.addWidget(self._deleted_table, stretch=1)
        return page

    def _populate_deleted_page(self) -> None:
        """Lazily populate the in-window Restore Deleted table using fast NoGeometry filtering."""
        if not is_valid_qobject(self) or not hasattr(self, "_deleted_table"):
            return
        colors = self._get_theme_colors()
        main_layer, deleted_feats = self._get_deleted_building_features(count_only=False)
        self._deleted_main_layer = main_layer
        t = self._deleted_table

        t.setUpdatesEnabled(False)
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.setProperty("is_populating", True)
        try:
            t.clearContents()
            if not main_layer or not main_layer.isValid():
                t.setRowCount(0)
                t.setColumnCount(0)
                self._lbl_deleted_sub.setText(
                    "Please select a valid Building Points (.geojson) file in Configuration first."
                )
                self._btn_deleted_select_all.setEnabled(False)
                return

            all_fields = [f.name() for f in main_layer.fields()]
            priority_order = ["map_uuid", "bsn_geoid", "ea_geocode", "is_deleted", "longitude", "latitude", "en_code", "remarks"]
            ordered_fields = [fn for fn in priority_order if fn in all_fields]
            for fn in all_fields:
                if fn not in ordered_fields:
                    ordered_fields.append(fn)

            headers = ["", "fid"] + ordered_fields
            t.setColumnCount(len(headers))
            t.setHorizontalHeaderLabels(headers)
            t.setRowCount(len(deleted_feats))
            t.setColumnWidth(0, 38)

            flds_lower = {fn.lower(): fn for fn in ordered_fields}
            uuid_col_name = flds_lower.get("map_uuid") or flds_lower.get("sf_map_uuid") or flds_lower.get("uuid")

            for r_idx, feat in enumerate(deleted_feats):
                f_id = feat.id()
                u_raw = feat[uuid_col_name] if uuid_col_name else ""
                u_str = "" if (u_raw is None or u_raw == NULL) else str(u_raw).strip()

                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                chk.setCheckState(Qt.Unchecked)
                chk.setData(Qt.UserRole, f_id)
                chk.setData(Qt.UserRole + 1, u_str)
                chk.setData(Qt.UserRole + 6, f_id)
                chk.setData(Qt.UserRole + 7, u_str)
                t.setItem(r_idx, 0, chk)

                fid_item = FeatureTableWidgetItem(str(f_id))
                fid_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                t.setItem(r_idx, 1, fid_item)

                for c_offset, fname in enumerate(ordered_fields):
                    raw_v = feat[fname]
                    val_str = "" if (raw_v is None or raw_v == NULL) else str(raw_v)
                    it = QTableWidgetItem(val_str)
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                    if fname.lower() in ("is_deleted", "sf_is_deleted"):
                        self._style_table_cell(it, "deleted")
                    t.setItem(r_idx, c_offset + 2, it)

            self._lbl_deleted_sub.setText(
                f"<b style='color:{colors['danger_text']};'>{len(deleted_feats):,}</b> deleted feature(s) in Building Points (.geojson). "
                "Click a row to select & zoom on the map; click 'Restore Selected', then 'Save Changes'."
                if deleted_feats
                else "No soft-deleted Building Points (is_deleted = true) found."
            )
            self._btn_deleted_select_all.setText("Select All")
            self._btn_deleted_select_all.setEnabled(len(deleted_feats) > 0)
            self._cached_deleted_count = len(deleted_feats)
            _prev_flt_blk = self._edit_deleted_filter.blockSignals(True)
            try:
                self._edit_deleted_filter.clear()
            finally:
                self._edit_deleted_filter.blockSignals(_prev_flt_blk)
        finally:
            t.setSortingEnabled(True)
            t.setProperty("is_populating", False)
            t.blockSignals(False)
            t.setUpdatesEnabled(True)

        self._sync_deleted_restore_btn()
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _create_page_recenter(self) -> QWidget:
        """Create the lightweight, low-RAM in-window Recenter Points view (Page 3 of main_stack)."""
        colors = self._get_theme_colors()
        page = QWidget()
        page.setObjectName("pageRecenter")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        # Header Card
        header_box = QFrame(page)
        header_box.setStyleSheet(f"""
            QFrame {{
                background-color: {colors['surface_elevated']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
            }}
        """)
        header_l = QVBoxLayout(header_box)
        header_l.setContentsMargins(10, 8, 10, 8)
        header_l.setSpacing(2)

        lbl_title = QLabel("Recenter Building Points (Active Features)")
        lbl_title.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {colors['title']}; border: none;")
        header_l.addWidget(lbl_title)

        self._lbl_recenter_sub = QLabel(
            "0 / 0 reviewed • 0 moved • Shortcuts: Ctrl+Space (Next), Ctrl+Shift+Space (Prev), Ctrl+M (Move Point)"
        )
        self._lbl_recenter_sub.setWordWrap(True)
        self._lbl_recenter_sub.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']}; border: none;")
        header_l.addWidget(self._lbl_recenter_sub)
        layout.addWidget(header_box)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._edit_recenter_filter = QLineEdit(page)
        self._edit_recenter_filter.setPlaceholderText("Filter FID, map_uuid, ea_geocode, bsn, remarks...")
        self._edit_recenter_filter.setClearButtonEnabled(True)
        self._edit_recenter_filter.setMinimumWidth(160)
        self._recenter_filter_timer = QTimer(self)
        self._recenter_filter_timer.setSingleShot(True)
        self._recenter_filter_timer.setInterval(150)
        self._recenter_filter_timer.timeout.connect(self._apply_recenter_filter)
        self._edit_recenter_filter.textChanged.connect(lambda _t: self._recenter_filter_timer.start())
        toolbar.addWidget(self._edit_recenter_filter, stretch=1)

        self._combo_recenter_state = QComboBox(page)
        self._combo_recenter_state.addItem("All", "all")
        self._combo_recenter_state.addItem("Pending Only", "pending")
        self._combo_recenter_state.addItem("Moved Only", "moved")
        self._combo_recenter_state.addItem("Reviewed Only", "reviewed")
        self._combo_recenter_state.setToolTip("Filter features by recentering session state")
        self._combo_recenter_state.currentIndexChanged.connect(self._apply_recenter_filter)
        toolbar.addWidget(self._combo_recenter_state)

        self._btn_recenter_prev = QPushButton("Prev", page)
        prev_ic = QgsApplication.getThemeIcon("mActionBack.svg")
        if not prev_ic.isNull():
            self._btn_recenter_prev.setIcon(prev_ic)
        self._btn_recenter_prev.setCursor(Qt.PointingHandCursor)
        self._btn_recenter_prev.setToolTip("Go to previous visible feature (Ctrl+Shift+Space)")
        self._btn_recenter_prev.clicked.connect(lambda: self._recenter_step_row(-1))
        toolbar.addWidget(self._btn_recenter_prev)

        self._btn_recenter_next = QPushButton("Next", page)
        next_ic = QgsApplication.getThemeIcon("mActionForward.svg")
        if not next_ic.isNull():
            self._btn_recenter_next.setIcon(next_ic)
        self._btn_recenter_next.setCursor(Qt.PointingHandCursor)
        self._btn_recenter_next.setToolTip("Go to next visible feature (Ctrl+Space)")
        self._btn_recenter_next.clicked.connect(lambda: self._recenter_step_row(1))
        toolbar.addWidget(self._btn_recenter_next)

        is_dirty = self._has_unsaved_changes()

        self._btn_recenter_discard = QPushButton("Discard", page)
        self._btn_recenter_discard.setObjectName("btnDiscardChanges")
        discard_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not discard_ic.isNull():
            self._btn_recenter_discard.setIcon(discard_ic)
        self._btn_recenter_discard.setCursor(Qt.PointingHandCursor)
        self._btn_recenter_discard.setToolTip("Discard all unsaved edits and restore records to their last saved state")
        self._btn_recenter_discard.setVisible(is_dirty)
        self._btn_recenter_discard.setEnabled(is_dirty)
        self._btn_recenter_discard.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['danger_bg']};
                color: {colors['danger_text']};
                font-weight: bold;
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid {colors['danger_border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['danger_hover']};
                color: {colors['danger_active_text']};
            }}
            QPushButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
        """)
        self._btn_recenter_discard.clicked.connect(self._on_recenter_discard_clicked)
        toolbar.addWidget(self._btn_recenter_discard)

        self._btn_recenter_save = QPushButton("Save Changes", page)
        self._btn_recenter_save.setObjectName("btnSaveChanges")
        save_ic = QgsApplication.getThemeIcon("mActionSaveEdits.svg")
        if not save_ic.isNull():
            self._btn_recenter_save.setIcon(save_ic)
        self._btn_recenter_save.setCursor(Qt.PointingHandCursor)
        self._btn_recenter_save.setToolTip("Commit edits on GeoJSON to disk (Ctrl+S)")
        self._btn_recenter_save.setEnabled(is_dirty)
        self._btn_recenter_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                font-weight: bold;
                padding: 5px 12px;
                border-radius: 4px;
                border: 1px solid {colors['accent_light_border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            QPushButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
        """)
        self._btn_recenter_save.clicked.connect(lambda: self._prompt_save_confirmation(None))
        toolbar.addWidget(self._btn_recenter_save)

        layout.addLayout(toolbar)

        # Compact 8-column Table (low-RAM friendly)
        self._recenter_table = QTableWidget(page)
        self._recenter_table.setColumnCount(8)
        self._recenter_table.setHorizontalHeaderLabels([
            "State",
            "FID",
            "map_uuid",
            "ea_geocode",
            "bsn",
            "longitude",
            "latitude",
            "remarks",
        ])
        self._recenter_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self._recenter_table.horizontalHeader().setStretchLastSection(True)
        self._recenter_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._recenter_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._recenter_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._recenter_table.setAlternatingRowColors(True)
        self._recenter_table.verticalHeader().setVisible(True)
        self._recenter_table.setSortingEnabled(True)
        enable_shift_scroll(self._recenter_table)

        self._recenter_table.cellClicked.connect(lambda r, _c: self._recenter_focus_row(r))
        self._recenter_table.verticalHeader().sectionClicked.connect(lambda r: self._recenter_focus_row(r))
        layout.addWidget(self._recenter_table, stretch=1)

        self._recenter_main_layer: Optional[QgsVectorLayer] = None
        self._recenter_states: Dict[int, str] = {}  # fid -> "Pending" | "Reviewed" | "Moved"
        self._recenter_moved_coords: Dict[int, Tuple[str, str, str]] = {}  # fid -> (map_uuid, lon, lat)
        self._recenter_current_fid: Optional[int] = None

        return page

    def _on_recenter_discard_clicked(self) -> None:
        """Discard unsaved GeoJSON edits from Recenter Points and refresh table coordinates & Map View."""
        if self._prompt_discard_confirmation(None):
            if hasattr(self, "_recenter_moved_coords"):
                self._recenter_moved_coords.clear()
            if hasattr(self, "_recenter_states") and isinstance(self._recenter_states, dict):
                for _fid in [k for k, v in self._recenter_states.items() if v == "Moved"]:
                    self._recenter_states[_fid] = "Pending"
            self._populate_recenter_page()
            if self._is_builtin_map_view_visible() and self._preview_canvas is not None and is_valid_qobject(self._preview_canvas):
                if self._preview_last_target:
                    self._update_feature_preview(force_reset_zoom=False)
                else:
                    self._preview_canvas.refresh()

    def _populate_recenter_page(self) -> None:
        """Load all active (non-deleted) features from the Building Points GeoJSON into the Recenter table."""
        if not hasattr(self, "_recenter_table") or not is_valid_qobject(self._recenter_table):
            return

        main_layer = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
        self._recenter_main_layer = main_layer
        table = self._recenter_table

        if not main_layer or not main_layer.isValid():
            table.setRowCount(0)
            self._lbl_recenter_sub.setText(
                "No Building Points (.geojson) layer loaded. Select a Building Points file in Configuration first."
            )
            return

        flds = main_layer.fields()
        def _lookup(*cands: str) -> int:
            for c in cands:
                idx = flds.lookupField(c)
                if idx != -1:
                    return idx
            return -1

        del_idx = _lookup("is_deleted", "sf_is_deleted")
        uuid_idx = _lookup("map_uuid", "sf_map_uuid", "mapid", "uuid")
        ea_idx = _lookup("ea_geocode", "sf_ea_geocode", "geocode")
        bsn_idx = _lookup("bsn", "sf_bsn")
        lon_idx = _lookup("longitude", "sf_longitude", "longitud")
        lat_idx = _lookup("latitude", "sf_latitude", "latitud")
        rem_idx = _lookup("remarks", "sf_remarks")

        subset = [i for i in (del_idx, uuid_idx, ea_idx, bsn_idx, lon_idx, lat_idx, rem_idx) if i != -1]
        req = QgsFeatureRequest()
        req.setFlags(QgsFeatureRequest.NoGeometry)
        req.setSubsetOfAttributes(subset)

        rows_data = []
        for feat in main_layer.getFeatures(req):
            if del_idx != -1:
                dv = feat.attribute(del_idx)
                if dv is True or (
                    dv is not None
                    and dv != NULL
                    and str(dv).strip().lower() in ("true", "1", "1.0", "t", "yes", "y", "deleted")
                ):
                    continue
            fid_int = int(feat.id())
            def _fmt(idx: int) -> str:
                if idx == -1:
                    return ""
                v = feat.attribute(idx)
                return "" if (v is None or v == NULL) else str(v).strip()

            rows_data.append((
                fid_int,
                _fmt(uuid_idx),
                _fmt(ea_idx),
                _fmt(bsn_idx),
                _fmt(lon_idx),
                _fmt(lat_idx),
                _fmt(rem_idx),
            ))

        rows_data.sort(key=lambda x: x[0])

        theme_colors = self._get_theme_colors()
        table.setProperty("is_populating", True)
        table.setSortingEnabled(False)
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(rows_data))
            for r, (fid_int, u_s, ea_s, bsn_s, lon_s, lat_s, rem_s) in enumerate(rows_data):
                state = self._recenter_states.get(fid_int, "Pending")

                st_item = SortableTableWidgetItem(state)
                st_item.setData(Qt.UserRole, state.lower())
                st_item.setData(Qt.UserRole + 1, fid_int)
                st_item.setTextAlignment(Qt.AlignCenter)
                self._apply_recenter_state_style(st_item, state, colors=theme_colors)
                table.setItem(r, 0, st_item)

                fid_item = SortableTableWidgetItem(str(fid_int))
                fid_item.setData(Qt.UserRole, fid_int)
                fid_item.setTextAlignment(Qt.AlignCenter)
                table.setItem(r, 1, fid_item)

                u_item = SortableTableWidgetItem(u_s)
                u_item.setData(Qt.UserRole, u_s.lower())
                table.setItem(r, 2, u_item)

                ea_item = SortableTableWidgetItem(ea_s)
                ea_item.setData(Qt.UserRole, ea_s.lower())
                table.setItem(r, 3, ea_item)

                bsn_item = SortableTableWidgetItem(bsn_s)
                bsn_item.setData(Qt.UserRole, bsn_s.lower())
                bsn_item.setTextAlignment(Qt.AlignCenter)
                table.setItem(r, 4, bsn_item)

                lon_item = SortableTableWidgetItem(lon_s)
                lon_item.setData(Qt.UserRole, lon_s)
                table.setItem(r, 5, lon_item)

                lat_item = SortableTableWidgetItem(lat_s)
                lat_item.setData(Qt.UserRole, lat_s)
                table.setItem(r, 6, lat_item)

                rem_item = SortableTableWidgetItem(rem_s)
                rem_item.setData(Qt.UserRole, rem_s.lower())
                table.setItem(r, 7, rem_item)
        finally:
            table.setSortingEnabled(True)
            table.setUpdatesEnabled(True)
            table.setProperty("is_populating", False)

        # Compact default column widths
        table.setColumnWidth(0, 82)
        table.setColumnWidth(1, 64)
        table.setColumnWidth(2, 175)
        table.setColumnWidth(3, 125)
        table.setColumnWidth(4, 70)
        table.setColumnWidth(5, 105)
        table.setColumnWidth(6, 105)

        self._apply_recenter_filter()
        self._update_recenter_progress_label()

    def _apply_recenter_state_style(self, item: QTableWidgetItem, state: str, colors: Optional[Dict[str, str]] = None) -> None:
        """Apply subtle status color to the Recenter table State cell."""
        s = str(state or "Pending").strip().lower()
        if s == "moved":
            item.setForeground(QColor("#4ADE80" if self.is_dark else "#15803D"))
            item.setFont(QFont("Segoe UI", 9, QFont.Bold))
        elif s == "reviewed":
            item.setForeground(QColor("#60A5FA" if self.is_dark else "#1D4ED8"))
            item.setFont(QFont("Segoe UI", 9))
        else:
            c = colors if colors is not None else self._get_theme_colors()
            item.setForeground(QColor(c["text_secondary"]))
            item.setFont(QFont("Segoe UI", 9))

    def _mark_recenter_row_state(self, row: int, new_state: str) -> None:
        """Update session state ('Pending' | 'Reviewed' | 'Moved') for a Recenter table row."""
        table = getattr(self, "_recenter_table", None)
        if table is None or not is_valid_qobject(table) or not (0 <= row < table.rowCount()):
            return
        st_item = table.item(row, 0)
        if st_item is None:
            return
        fid_val = st_item.data(Qt.UserRole + 1)
        # Never downgrade 'Moved' back to 'Reviewed'
        cur_state = st_item.text().strip()
        if cur_state == "Moved" and new_state == "Reviewed":
            return
        if fid_val is not None:
            self._recenter_states[int(fid_val)] = new_state
        prev_pop = bool(table.property("is_populating"))
        was_sorting = table.isSortingEnabled() if hasattr(table, "isSortingEnabled") else False
        if was_sorting:
            table.setSortingEnabled(False)
        table.setProperty("is_populating", True)
        try:
            st_item.setText(new_state)
            st_item.setData(Qt.UserRole, new_state.lower())
            self._apply_recenter_state_style(st_item, new_state)
        finally:
            table.setProperty("is_populating", prev_pop)
            if was_sorting:
                table.setSortingEnabled(True)
        self._update_recenter_progress_label()

    def _update_recenter_progress_label(self) -> None:
        """Update the Recenter Points header counter with reviewed & moved counts."""
        table = getattr(self, "_recenter_table", None)
        lbl = getattr(self, "_lbl_recenter_sub", None)
        if table is None or lbl is None or not is_valid_qobject(table) or not is_valid_qobject(lbl):
            return
        total = table.rowCount()
        moved = 0
        reviewed = 0
        visible = 0
        for r in range(total):
            if not table.isRowHidden(r):
                visible += 1
            it = table.item(r, 0)
            st = it.text().strip().lower() if it else ""
            if st == "moved":
                moved += 1
                reviewed += 1
            elif st == "reviewed":
                reviewed += 1
        vis_part = f" • Showing {visible:,}" if visible != total else ""
        lbl.setText(
            f"{reviewed:,} / {total:,} reviewed • {moved:,} moved{vis_part} • "
            "Shortcuts: Ctrl+Space (Next), Ctrl+Shift+Space (Prev), Ctrl+M (Move Point)"
        )

    def _apply_recenter_filter(self, *_args) -> None:
        """Filter Recenter Points rows by text query and session state (batched without per-row repaints)."""
        table = getattr(self, "_recenter_table", None)
        if table is None or not is_valid_qobject(table):
            return
        search_txt = self._edit_recenter_filter.text().strip().lower() if hasattr(self, "_edit_recenter_filter") else ""
        state_mode = self._combo_recenter_state.currentData() if hasattr(self, "_combo_recenter_state") else "all"
        table.setUpdatesEnabled(False)
        try:
            col_cnt = table.columnCount()
            for r in range(table.rowCount()):
                st_item = table.item(r, 0)
                st_val = st_item.text().strip().lower() if st_item else "pending"
                match_state = (state_mode == "all") or (st_val == state_mode)
                match_text = True
                if match_state and search_txt:
                    match_text = False
                    for c in range(1, col_cnt):
                        it = table.item(r, c)
                        if it and search_txt in it.text().lower():
                            match_text = True
                            break
                table.setRowHidden(r, not (match_state and match_text))
        finally:
            table.setUpdatesEnabled(True)
        self._update_recenter_progress_label()

    def _recenter_focus_row(self, row: int) -> None:
        """Select and focus a Recenter Points row in Map View (or main canvas fallback if hidden)."""
        table = getattr(self, "_recenter_table", None)
        ml = getattr(self, "_recenter_main_layer", None)
        if table is None or not is_valid_qobject(table) or not (0 <= row < table.rowCount()):
            return
        if not ml or not ml.isValid():
            ml = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
            self._recenter_main_layer = ml
        if not ml or not ml.isValid():
            return

        st_item = table.item(row, 0)
        if st_item is None:
            return
        fid_val = st_item.data(Qt.UserRole + 1)
        if fid_val is None:
            return
        fid_int = int(fid_val)
        self._recenter_current_fid = fid_int

        table.selectRow(row)
        table.scrollToItem(st_item, QAbstractItemView.EnsureVisible)

        feat = ml.getFeature(fid_int)
        if not feat or not feat.isValid():
            return

        self._preview_last_row_ctx = (None, table, row)
        if self._is_builtin_map_view_visible():
            self._schedule_feature_preview(ml, feat)
            if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                self.lbl_footer_status.setText(f"Recenter: focused FID #{fid_int} in Map View")
        elif self.iface:
            try:
                canvas = self.iface.mapCanvas()
                self.iface.setActiveLayer(ml)
                ml.selectByIds([fid_int])
                if ml.isSpatial():
                    self._zoom_main_canvas_to_feature(ml, feat)
                    canvas.flashFeatureIds(ml, [fid_int])
                if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                    self.lbl_footer_status.setText(f"Recenter: zoomed to FID #{fid_int} on Map Canvas")
            except Exception:
                pass

    def _recenter_step_row(self, delta: int) -> None:
        """Advance (+1) or step back (-1) to the next/previous visible row in the Recenter table."""
        if not is_valid_qobject(self) or not hasattr(self, "main_stack") or self.main_stack.currentIndex() != 3:
            return
        table = getattr(self, "_recenter_table", None)
        if table is None or not is_valid_qobject(table) or table.rowCount() == 0:
            return

        visible_rows = [r for r in range(table.rowCount()) if not table.isRowHidden(r)]
        if not visible_rows:
            return

        cur_row = table.currentRow()
        if cur_row in visible_rows:
            pos = visible_rows.index(cur_row)
            next_pos = max(0, min(len(visible_rows) - 1, pos + delta))
            target_row = visible_rows[next_pos]
            if delta > 0:
                target_fid_item = table.item(target_row, 0)
                target_fid = target_fid_item.data(Qt.UserRole + 1) if target_fid_item is not None else None
                self._mark_recenter_row_state(cur_row, "Reviewed")
                if target_fid is not None:
                    # Re-locate target_row by FID in case sorting moved rows
                    for _r in range(table.rowCount()):
                        _it = table.item(_r, 0)
                        if _it is not None and _it.data(Qt.UserRole + 1) == target_fid:
                            target_row = _r
                            break
        else:
            target_row = visible_rows[0] if delta >= 0 else visible_rows[-1]

        self._recenter_focus_row(target_row)

    def _on_shortcut_toggle_move_point(self) -> None:
        """Keyboard shortcut (Ctrl+M): toggle Move Point mode in the built-in Map View."""
        if not is_valid_qobject(self):
            return
        btn = getattr(self, "_btn_preview_move_point", None)
        if btn is None or not is_valid_qobject(btn):
            return
        if hasattr(self, "_preview_panel") and not self._preview_panel.isVisible():
            self._toggle_feature_preview(force_visible=True)
        btn.setChecked(not btn.isChecked())

