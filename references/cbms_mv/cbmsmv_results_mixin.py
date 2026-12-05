# -*- coding: utf-8 -*-
"""
CBMS MV Summary Scorecard & Validation Results Tabs mixin.
"""
try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403

class CbmsmvResultsMixin:
    def _create_summary_tab(
        self,
        execution_summary: List[Dict[str, Any]],
        result_layers: Dict[str, Dict[str, Any]],
    ) -> QWidget:
        """Create the Summary Scorecard tab showing all executed rules with search, filtering, and sorting."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # Top KPI Scorecards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        total_rules = len(execution_summary)
        flagged_rules = sum(1 for s in execution_summary if s.get("features_flagged", 0) > 0)
        clean_rules = sum(1 for s in execution_summary if s.get("features_flagged", 0) == 0 and not str(s.get("status", "")).startswith(("Error", "Failed")))
        total_flags = sum(s.get("features_flagged", 0) for s in execution_summary)
        error_rules = total_rules - flagged_rules - clean_rules

        colors = self._get_theme_colors()

        # Scorecards with click-to-filter capability
        kpi_colors = {
            "tested": "#4DA3FF" if self.is_dark else "#2980B9",
            "passed": "#48BB78" if self.is_dark else "#27AE60",
            "flagged": "#F56565" if self.is_dark else "#E53E3E",
            "total": "#FC8181" if self.is_dark else "#C53030",
        }
        self._create_kpi_card(kpi_row, "Rules Tested", str(total_rules), kpi_colors["tested"], on_click=lambda: combo_filter.setCurrentIndex(0))
        self._create_kpi_card(kpi_row, "Passed (Clean)", str(clean_rules), kpi_colors["passed"], on_click=lambda: combo_filter.setCurrentIndex(2))
        self._create_kpi_card(kpi_row, "Rules Flagged", str(flagged_rules), kpi_colors["flagged"], on_click=lambda: combo_filter.setCurrentIndex(1))
        self._create_kpi_card(kpi_row, "Total Issues", f"{total_flags:,}", kpi_colors["total"], on_click=lambda: combo_sort.setCurrentIndex(1))

        layout.addLayout(kpi_row)

        # Filter & Search Toolbar (styled same as category nav bar)
        filter_frame = QFrame()
        filter_frame.setObjectName("summaryFilterFrame")
        filter_frame.setStyleSheet(f"""
            #summaryFilterFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
            }}
        """)
        filter_bar = QHBoxLayout(filter_frame)
        filter_bar.setContentsMargins(8, 6, 8, 6)
        filter_bar.setSpacing(8)

        # 1. Search Box
        search_edit = QLineEdit()
        filter_icon = QgsApplication.getThemeIcon("mActionFilter.svg")
        if not filter_icon.isNull():
            search_edit.addAction(filter_icon, QLineEdit.LeadingPosition)
        search_edit.setPlaceholderText("Search validation ID or check name...")
        search_edit.setClearButtonEnabled(True)
        search_edit.setStyleSheet(f"""
            QLineEdit {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 8px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
            }}
            QLineEdit:focus {{
                border-color: {colors['border_focus']};
            }}
        """)
        filter_bar.addWidget(search_edit, stretch=2)

        # 2. Status Filter Combo
        combo_filter = QComboBox()
        combo_filter.addItem(f"Show: All Rules ({total_rules})", "all")
        crit_icon = QgsApplication.getThemeIcon("mIconCritical.svg")
        combo_filter.addItem(crit_icon if not crit_icon.isNull() else QIcon(), f"Flagged Only ({flagged_rules})", "flagged")
        succ_icon = QgsApplication.getThemeIcon("mIconSuccess.svg")
        combo_filter.addItem(succ_icon if not succ_icon.isNull() else QIcon(), f"Clean Only ({clean_rules})", "clean")
        if error_rules > 0:
            warn_icon = QgsApplication.getThemeIcon("mIconWarning.svg")
            combo_filter.addItem(warn_icon if not warn_icon.isNull() else QIcon(), f"Errors Only ({error_rules})", "error")
        combo_filter.setStyleSheet(f"""
            QComboBox {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 10px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
                min-width: 140px;
            }}
            QComboBox:focus {{
                border-color: {colors['border_focus']};
            }}
            QComboBox QAbstractItemView {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                selection-background-color: {colors['selected_item_bg']};
                selection-color: {colors['selected_item_text']};
            }}
        """)
        filter_bar.addWidget(combo_filter)

        # 3. Category Filter Combo
        combo_cat_filter = QComboBox()
        combo_cat_filter.addItem("Category: All", "all")
        used_cats = []
        for s in execution_summary:
            ck = s.get("category") or get_rule_category(s.get("id", ""))
            if ck not in used_cats:
                used_cats.append(ck)
        ordered_cats = [k for k in CBMS_MV_CATEGORIES.keys() if k in used_cats] + [k for k in used_cats if k not in CBMS_MV_CATEGORIES]
        for ck in ordered_cats:
            c_info = get_category_info(ck)
            c_count = sum(1 for s in execution_summary if (s.get("category") or get_rule_category(s.get("id", ""))) == ck)
            c_icon = QgsApplication.getThemeIcon(c_info["icon"])
            combo_cat_filter.addItem(c_icon if not c_icon.isNull() else QIcon(), f"{c_info['label']} ({c_count})", ck)
        combo_cat_filter.setStyleSheet(f"""
            QComboBox {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 10px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
                min-width: 145px;
            }}
            QComboBox:focus {{
                border-color: {colors['border_focus']};
            }}
            QComboBox QAbstractItemView {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                selection-background-color: {colors['selected_item_bg']};
                selection-color: {colors['selected_item_text']};
            }}
        """)
        filter_bar.addWidget(combo_cat_filter)

        # 4. Quick Sort Helper Combo
        combo_sort = QComboBox()
        combo_sort.addItem("Sort: Default", (7, Qt.AscendingOrder))
        combo_sort.addItem("Sort: Remaining Flags (High → Low)", (5, Qt.DescendingOrder))
        combo_sort.addItem("Sort: Remaining Flags (Low → High)", (5, Qt.AscendingOrder))
        combo_sort.addItem("Sort: Status (Flagged First)", (0, Qt.AscendingOrder))
        combo_sort.addItem("Sort: Category (A → Z)", (1, Qt.AscendingOrder))
        combo_sort.addItem("Sort: Validation ID (A → Z)", (2, Qt.AscendingOrder))
        combo_sort.addItem("Sort: Check Name (A → Z)", (3, Qt.AscendingOrder))
        combo_sort.setStyleSheet(f"""
            QComboBox {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 10px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
                min-width: 165px;
            }}
            QComboBox:focus {{
                border-color: {colors['border_focus']};
            }}
            QComboBox QAbstractItemView {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                selection-background-color: {colors['selected_item_bg']};
                selection-color: {colors['selected_item_text']};
            }}
        """)
        filter_bar.addWidget(combo_sort)

        # 5. Visible count label
        lbl_visible_count = QLabel(f"Showing {total_rules} of {total_rules} rules")
        lbl_visible_count.setStyleSheet(f"color: {colors['text_secondary']}; font-size: 10.5px; font-weight: 500;")
        filter_bar.addWidget(lbl_visible_count)

        layout.addWidget(filter_frame)

        # Scorecard Table
        tab.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        table = QTableWidget()
        table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        table.setColumnCount(8)
        table.setHorizontalHeaderLabels([
            "Status",
            "Category",
            "Validation ID",
            "Validation Check Name",
            "Description",
            "Issues Flagged",
            "Action",
            "Workflow Rank",
        ])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(False)
        table.setColumnHidden(7, True)
        table.setWordWrap(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setRowCount(len(execution_summary))

        rule_desc_map = {
            r.get("id", ""): r.get("desc", "")
            for r in getattr(self, "_rules", [])
            if isinstance(r, dict)
        }
        for r_vid, r_item in result_layers.items():
            if r_vid not in rule_desc_map and isinstance(r_item, dict):
                r_obj = r_item.get("rule")
                if isinstance(r_obj, dict) and r_obj.get("desc"):
                    rule_desc_map[r_vid] = r_obj.get("desc", "")

        ordered_summary = sorted(
            execution_summary,
            key=lambda item: get_rule_workflow_info(
                item.get("id", ""),
                flags=item.get("features_flagged", 0),
                status=item.get("status", ""),
            )[0]
        )

        for row, s in enumerate(ordered_summary):
            val_id = s.get("id", "")
            name = s.get("name", "")
            desc = (s.get("desc") or rule_desc_map.get(val_id, "") or "").strip()
            status = s.get("status", "")
            flags = s.get("features_flagged", 0)
            has_layer = val_id in result_layers

            # Workflow rank & phase label for dependency-based sorting
            wf_rank, wf_phase = get_rule_workflow_info(val_id, flags=flags, status=status)

            # 0. Status Badge
            if flags > 0:
                status_item = SortableTableWidgetItem("Flagged")
                crit_icon = QgsApplication.getThemeIcon("mIndicatorBadLayer.svg")
                if not crit_icon.isNull():
                    status_item.setIcon(crit_icon)
                status_item.setForeground(QColor("#FC8181" if self.is_dark else "#C53030"))
                status_item.setData(Qt.UserRole, 0)
            elif str(status).startswith(("Error", "Failed")):
                status_item = SortableTableWidgetItem("Error")
                warn_icon = QgsApplication.getThemeIcon("mIconWarning.svg")
                if not warn_icon.isNull():
                    status_item.setIcon(warn_icon)
                status_item.setForeground(QColor("#F6AD55" if self.is_dark else "#DD6B20"))
                status_item.setData(Qt.UserRole, 1)
            else:
                status_item = SortableTableWidgetItem("Clean")
                succ_icon = QgsApplication.getThemeIcon("mIconSuccess.svg")
                if not succ_icon.isNull():
                    status_item.setIcon(succ_icon)
                status_item.setForeground(QColor("#48BB78" if self.is_dark else "#27AE60"))
                status_item.setData(Qt.UserRole, 2)
            status_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            status_item.setTextAlignment(Qt.AlignCenter)
            status_item.setToolTip(f"Status: {status_item.text()}\nWorkflow Priority: {wf_phase}")
            table.setItem(row, 0, status_item)

            # 1. Category
            cat_key = s.get("category") or get_rule_category(val_id)
            cat_info = get_category_info(cat_key)
            cat_item = SortableTableWidgetItem(cat_info["label"])
            c_ic = QgsApplication.getThemeIcon(cat_info["icon"])
            if not c_ic.isNull():
                cat_item.setIcon(c_ic)
            cat_item.setData(Qt.UserRole, cat_key)
            cat_item.setFont(QFont("Segoe UI", 9))
            cat_item.setToolTip(f"Category: {cat_info['label']} — {cat_info['desc']}\nWorkflow Priority: {wf_phase}")
            table.setItem(row, 1, cat_item)

            # 2. Validation ID
            id_item = SortableTableWidgetItem(val_id)
            id_item.setFont(QFont("Consolas", 9))
            id_item.setData(Qt.UserRole, val_id)
            id_item.setToolTip(f"Validation ID: {val_id}\nWorkflow Priority: {wf_phase}")
            table.setItem(row, 2, id_item)

            # 3. Check Name
            name_item = SortableTableWidgetItem(name)
            name_item.setData(Qt.UserRole, name.lower())
            name_tooltip = f"{name}\n\n{desc}\n\nRecommended Order: {wf_phase}" if desc else f"{name}\n\nRecommended Order: {wf_phase}"
            name_item.setToolTip(name_tooltip)
            table.setItem(row, 3, name_item)

            # 4. Description
            desc_item = SortableTableWidgetItem(desc)
            desc_item.setData(Qt.UserRole, desc.lower())
            desc_item.setForeground(QColor(colors["text_secondary"]))
            desc_item.setToolTip(desc if desc else name)
            table.setItem(row, 4, desc_item)

            # 5. Issues Flagged (numeric comparison)
            flags_item = SortableTableWidgetItem(f"{flags:,}")
            flags_item.setTextAlignment(Qt.AlignCenter)
            flags_item.setData(Qt.UserRole, int(flags))
            if flags > 0:
                flags_item.setForeground(QColor("#FC8181" if self.is_dark else "#C53030"))
                flags_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            else:
                flags_item.setForeground(QColor("#48BB78" if self.is_dark else "#27AE60"))
            table.setItem(row, 5, flags_item)

            # 6. Action Item (clickable item avoids setCellWidget detachment bug during sorting)
            if flags > 0 and has_layer:
                act_item = SortableTableWidgetItem("View Tab")
                fwd_icon = QgsApplication.getThemeIcon("mActionForward.svg")
                if not fwd_icon.isNull():
                    act_item.setIcon(fwd_icon)
                act_item.setTextAlignment(Qt.AlignCenter)
                act_item.setForeground(QColor(colors["accent_light_text"]))
                act_item.setBackground(QColor(colors["accent_light"]))
                act_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
                act_item.setData(Qt.UserRole, 0)
                act_item.setToolTip(f"Click or double-click to switch to '{val_id}' results tab")
                table.setItem(row, 6, act_item)
            else:
                empty_act = SortableTableWidgetItem("—")
                empty_act.setTextAlignment(Qt.AlignCenter)
                empty_act.setForeground(QColor(colors["text_muted"]))
                empty_act.setData(Qt.UserRole, 1)
                table.setItem(row, 6, empty_act)

            # 7. Workflow Rank (Hidden column for native Qt item sorting)
            rank_item = SortableTableWidgetItem(str(wf_rank))
            rank_item.setData(Qt.UserRole, int(wf_rank))
            table.setItem(row, 7, rank_item)

            # Ensure all summary scorecard items are strictly read-only
            for col_i in range(8):
                it = table.item(row, col_i)
                if it:
                    it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

        # Filter logic
        def _apply_filter():
            search_txt = search_edit.text().strip().lower()
            mode = combo_filter.currentData()
            sel_cat = combo_cat_filter.currentData()
            visible = 0
            for r in range(table.rowCount()):
                st_item = table.item(r, 0)
                cat_item = table.item(r, 1)
                id_item = table.item(r, 2)
                name_item = table.item(r, 3)
                desc_item = table.item(r, 4)
                flag_item = table.item(r, 5)
                if not (st_item and cat_item and id_item and name_item and desc_item and flag_item):
                    continue
                flags_val = flag_item.data(Qt.UserRole) or 0
                st_rank = st_item.data(Qt.UserRole)
                cat_val = cat_item.data(Qt.UserRole) or ""

                match_mode = True
                if mode == "flagged":
                    match_mode = (flags_val > 0)
                elif mode == "clean":
                    match_mode = (flags_val == 0 and st_rank == 2)
                elif mode == "error":
                    match_mode = (st_rank == 1)

                match_cat = True
                if sel_cat and sel_cat != "all":
                    match_cat = (cat_val == sel_cat)

                match_search = True
                if search_txt:
                    match_search = (
                        search_txt in id_item.text().lower()
                        or search_txt in name_item.text().lower()
                        or search_txt in desc_item.text().lower()
                        or search_txt in cat_item.text().lower()
                    )

                show = match_mode and match_cat and match_search
                table.setRowHidden(r, not show)
                if show:
                    visible += 1

            lbl_visible_count.setText(f"Showing {visible} of {table.rowCount()} rules")

        search_edit.textChanged.connect(_apply_filter)
        combo_filter.currentIndexChanged.connect(_apply_filter)
        combo_cat_filter.currentIndexChanged.connect(_apply_filter)

        # Sort combo handler
        def _on_sort_changed(index):
            data = combo_sort.itemData(index)
            if data and isinstance(data, (tuple, list)):
                col, order = data
                if col >= 0:
                    table.sortItems(col, order)

        combo_sort.currentIndexChanged.connect(_on_sort_changed)

        # Connect cell click and double-click to jump to tab
        def _on_summary_cell_clicked(row, col):
            if col == 6:
                id_it = table.item(row, 2)
                if id_it:
                    self._jump_to_result_tab(id_it.text())

        def _on_summary_row_double_clicked(row, col):
            id_it = table.item(row, 2)
            if id_it:
                self._jump_to_result_tab(id_it.text())

        table.cellClicked.connect(_on_summary_cell_clicked)
        table.cellDoubleClicked.connect(_on_summary_row_double_clicked)

        # Enable sorting & horizontal scroll
        table.setSortingEnabled(True)
        enable_shift_scroll(table)

        # Default sort: Recommended Workflow (Phase 1 → 4) so operators follow the logical fix pipeline
        table.sortItems(7, Qt.AscendingOrder)

        # Size compact columns to contents and give Name/Description generous initial widths,
        # while keeping every column user-resizable via QHeaderView.Interactive.
        for col_i in (0, 1, 2, 5, 6):
            table.resizeColumnToContents(col_i)
            table.setColumnWidth(col_i, table.columnWidth(col_i) + 12)
        table.setColumnWidth(3, 240)
        table.setColumnWidth(4, 300)
        table.resizeRowsToContents()
        table.horizontalHeader().sectionResized.connect(lambda *_: table.resizeRowsToContents())
        combo_sort.setCurrentIndex(0)

        layout.addWidget(table, stretch=1)
        return tab

    def _jump_to_result_tab(self, val_id: str):
        """Switch results_tab_widget to the category tab and check matching val_id."""
        if not val_id:
            return
        target = str(val_id)
        for ti in range(1, self.results_tab_widget.count()):
            tab_widget = self.results_tab_widget.widget(ti)
            if not tab_widget:
                continue
            combo = tab_widget.findChild(QComboBox, "comboCategoryChecks")
            if combo:
                idx = combo.findData(target)
                if idx >= 0:
                    self.results_tab_widget.setCurrentIndex(ti)
                    combo.setCurrentIndex(idx)
                    return
            if target in self.results_tab_widget.tabText(ti):
                self.results_tab_widget.setCurrentIndex(ti)
                return

    def _create_result_layer_tab(
        self,
        val_id: str,
        check_name: str,
        layer: QgsVectorLayer,
        count: int,
        rule: Optional[Dict[str, Any]] = None,
    ) -> QWidget:
        """Create an interactive feature table tab with in-place cell editing, multiselect, and fix actions."""
        tab = QWidget()
        tab.setProperty("val_id", val_id)
        tab.setProperty("check_name", check_name)

        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Resolve target columns for highlighting, chips, and auto-scroll
        field_names = [f.name() for f in layer.fields()] if layer and layer.isValid() else []
        rule_target_fields = rule.get("target_fields") if rule else None
        target_cols = resolve_target_columns(val_id, field_names, rule_target_fields)
        has_auto_fix = bool(has_fix(val_id))

        tab.setProperty("target_cols", target_cols)
        tab.setProperty("field_names", field_names)

        # Title, description & count (Header above toolbar)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        colors = self._get_theme_colors()
        rule_desc = (rule.get("desc", "") if rule else "").strip()
        if not rule_desc:
            rule_desc = next(
                (r.get("desc", "").strip() for r in getattr(self, "_rules", []) if r.get("id") == val_id),
                "",
            )

        lbl_vname = QLabel(f"<b>{check_name}</b>")
        lbl_vname.setWordWrap(True)
        lbl_vname.setToolTip(
            f"{check_name}\n{rule_desc}\n(Validation ID: {val_id})"
            if rule_desc
            else f"{check_name}\n(Validation ID: {val_id})"
        )
        lbl_vname.setStyleSheet(f"font-size: 11px; color: {colors['title']};")
        title_box.addWidget(lbl_vname)

        if rule_desc and rule_desc.lower() != check_name.strip().lower():
            lbl_vdesc = QLabel(rule_desc)
            lbl_vdesc.setWordWrap(True)
            lbl_vdesc.setStyleSheet(f"font-size: 10.5px; color: {colors['text_secondary']};")
            title_box.addWidget(lbl_vdesc)
        
        success_col = "#3FB950" if self.is_dark else "#2F855A"
        danger_col = "#FC8181" if self.is_dark else "#C53030"
        if count == 0:
            lbl_vcount = QLabel(
                f"<span style='color: {success_col}; font-weight: bold;'>0 flagged features.</span> "
                "All issues for this validation check are resolved!"
            )
        else:
            lbl_vcount = QLabel(
                f"<span style='color: {danger_col}; font-weight: bold;'>{count:,}</span> flagged feature(s) detected. "
                f"Click row to zoom; double-click cell to edit in-place."
            )
        lbl_vcount.setWordWrap(False)
        lbl_vcount.setToolTip("Click row to zoom; double-click cell to edit in-place.")
        lbl_vcount.setStyleSheet(f"font-size: 10px; color: {colors['text_secondary']};")
        title_box.addWidget(lbl_vcount)
        layout.addLayout(title_box)

        # Mini Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        # Search filter
        edit_filter = QLineEdit()
        filter_icon = QgsApplication.getThemeIcon("mActionFilter.svg")
        if not filter_icon.isNull():
            edit_filter.addAction(filter_icon, QLineEdit.LeadingPosition)
        edit_filter.setPlaceholderText("Filter rows...")
        edit_filter.setClearButtonEnabled(True)
        edit_filter.setMinimumWidth(110)
        edit_filter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        edit_filter.setStyleSheet(f"""
            QLineEdit {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 8px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
            }}
            QLineEdit:focus {{
                border-color: {colors['border_focus']};
            }}
        """)
        toolbar.addWidget(edit_filter, stretch=1)

        # Select All / None toggle
        btn_select_all = QPushButton("Select All")
        sel_icon = QgsApplication.getThemeIcon("mActionSelectAll.svg")
        if not sel_icon.isNull():
            btn_select_all.setIcon(sel_icon)
        btn_select_all.setToolTip("Toggle select all or none of visible rows")
        btn_select_all.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        btn_select_all.setMinimumWidth(98)
        btn_select_all.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                font-weight: 600;
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid {colors['border']};
                font-size: 11px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)
        toolbar.addWidget(btn_select_all)

        # Actions Normal Dropdown (placed to the right of Select All)
        combo_actions = QComboBox()
        combo_actions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo_actions.setMinimumContentsLength(8)
        combo_actions.setMaximumWidth(210)
        combo_actions.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        if combo_actions.view():
            combo_actions.view().setMinimumWidth(420)
        dropdown_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
        if not dropdown_icon.isNull():
            combo_actions.addItem(dropdown_icon, "Actions")
        else:
            combo_actions.addItem("Actions")
        combo_actions.setItemData(0, "", Qt.UserRole)

        rule_suggested_fixes = resolve_suggested_fixes(rule.get("suggested_fixes") if rule else None)

        concat_ic = QgsApplication.getThemeIcon("mActionCalculateField.svg")
        del_icon_menu = QgsApplication.getThemeIcon("mActionDeleteSelected.svg")
        geom_ic = QgsApplication.getThemeIcon("mActionCapturePoint.svg")
        dup_ic = QgsApplication.getThemeIcon("mActionDeleteSelected.svg")
        concat_bsn_ic = QgsApplication.getThemeIcon("mActionCalculateField.svg")
        copy_geom_ic = QgsApplication.getThemeIcon("mActionEditCopy.svg")
        update_coord_ic = QgsApplication.getThemeIcon("mActionCalculateField.svg")
        update_geom_ic = QgsApplication.getThemeIcon("mActionMoveFeaturePoint.svg")
        if update_geom_ic.isNull():
            update_geom_ic = QgsApplication.getThemeIcon("mActionCapturePoint.svg")

        actions_catalog = [
            ("concatenate_ea_geocode", "Concatenate the ea_geocode", concat_ic),
            ("delete_selected_features", "Delete selected features", del_icon_menu),
            ("generate_point_geometry", "Generate point geometry", geom_ic),
            ("deduplicate_features", "Delete duplicate features (retain one)", dup_ic),
            ("concatenate_bsn_geoid", "Concatenate the bsn_geoid", concat_bsn_ic),
            ("copy_geometry_to_coordinates", "Copy the geometry and paste it into the longitude and latitude columns", copy_geom_ic),
            ("update_datafiles_coordinates", "Update Datafile's Coordinates", update_coord_ic),
            ("update_point_geometry", "Update point geometry using sf_longitude and sf_latitude", update_geom_ic),
            ("update_values_by_expression", "Update Values by Expression", update_coord_ic),
            ("add_justification", "Add Justification", copy_geom_ic),
        ]

        suggested_entries = []
        other_entries = []
        catalog_map = {aid: (aid, label, ic) for aid, label, ic in actions_catalog}
        for s_id in rule_suggested_fixes:
            if s_id in catalog_map:
                suggested_entries.append(catalog_map[s_id])
        for aid, label, ic in actions_catalog:
            if aid not in rule_suggested_fixes:
                other_entries.append((aid, label, ic))

        sug_bg = QColor("#1C3B2B" if self.is_dark else "#ECFDF5")
        sug_fg = QColor("#4ADE80" if self.is_dark else "#065F46")
        sug_font = QFont(combo_actions.font())
        sug_font.setBold(True)

        for act_id, label, ic in suggested_entries:
            display_label = f"(Suggested) {label}"
            if ic and not ic.isNull():
                combo_actions.addItem(ic, display_label)
            else:
                combo_actions.addItem(display_label)
            row_i = combo_actions.count() - 1
            combo_actions.setItemData(row_i, act_id, Qt.UserRole)
            combo_actions.setItemData(row_i, QBrush(sug_bg), Qt.BackgroundRole)
            combo_actions.setItemData(row_i, QBrush(sug_fg), Qt.ForegroundRole)
            combo_actions.setItemData(row_i, sug_font, Qt.FontRole)
            combo_actions.setItemData(row_i, f"Suggested fix action for '{val_id}': {label}", Qt.ToolTipRole)

        if suggested_entries and other_entries:
            combo_actions.insertSeparator(combo_actions.count())

        for act_id, label, ic in other_entries:
            if ic and not ic.isNull():
                combo_actions.addItem(ic, label)
            else:
                combo_actions.addItem(label)
            row_i = combo_actions.count() - 1
            combo_actions.setItemData(row_i, act_id, Qt.UserRole)

        combo_actions.setCursor(Qt.PointingHandCursor)
        if suggested_entries:
            sug_names = ", ".join(lbl for _, lbl, _ in suggested_entries)
            combo_actions.setToolTip(f"Suggested for this check: {sug_names}")
        else:
            combo_actions.setToolTip("Select an action to execute for checked features")

        arrow_icon_name = "arrow_down_dark.svg" if self.is_dark else "arrow_down.svg"
        arrow_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "icons", arrow_icon_name)
        ).replace("\\", "/")

        combo_actions.setStyleSheet(f"""
            QComboBox {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                font-weight: 600;
                padding: 5px 24px 5px 8px;
                border-radius: 4px;
                border: 1px solid {colors['border']};
                font-size: 11px;
                min-height: 18px;
                min-width: 200px;
                max-width: 250px;
            }}
            QComboBox:hover {{
                background-color: {colors['surface_hover']};
                border-color: {colors['border_focus']};
                color: {colors['title']};
            }}
            QComboBox:focus {{
                border-color: {colors['border_focus']};
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 20px;
                border-left: 1px solid {colors['border']};
                border-top-right-radius: 4px;
                border-bottom-right-radius: 4px;
                background-color: {colors['surface_elevated']};
            }}
            QComboBox::drop-down:hover {{
                background-color: {colors['surface_hover']};
            }}
            QComboBox::down-arrow {{
                image: url('{arrow_path}');
                width: 9px;
                height: 9px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 0px;
                font-size: 11px;
                selection-background-color: {colors['selected_item_bg']};
                selection-color: {colors['selected_item_text']};
            }}
            QComboBox QAbstractItemView::item {{
                padding: 6px 12px;
                min-height: 22px;
            }}
        """)

        # Update Selected Button (placed to the right of the Action dropdown button)
        btn_update_selected = QPushButton("Apply Fix Action")
        apply_icon = QgsApplication.getThemeIcon("mActionApply.svg")
        if not apply_icon.isNull():
            btn_update_selected.setIcon(apply_icon)
        else:
            calc_icon = QgsApplication.getThemeIcon("mActionCalculateField.svg")
            if not calc_icon.isNull():
                btn_update_selected.setIcon(calc_icon)
        btn_update_selected.setCursor(Qt.PointingHandCursor)
        btn_update_selected.setToolTip("Execute the selected action from the dropdown on all checked features")
        btn_update_selected.setEnabled(False)
        btn_update_selected.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        btn_update_selected.setMinimumWidth(138)
        btn_update_selected.setStyleSheet(f"""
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

        def _on_trigger_update_selected():
            if not is_valid_qobject(self):
                return
            checked_count = sum(
                1 for r in range(table.rowCount())
                if table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked
            )
            sel_count = (
                len(set(i.row() for i in table.selectionModel().selectedRows()))
                if hasattr(table, "selectionModel") and table.selectionModel()
                else 0
            )
            idx = combo_actions.currentIndex()
            act_id = str(combo_actions.itemData(idx, Qt.UserRole) or "").strip()
            act_text = combo_actions.itemText(idx).lower()
            if checked_count == 0 and sel_count == 0:
                if act_id == "deduplicate_features" or "duplicate" in act_text:
                    reply = QMessageBox.question(
                        self,
                        "Check All Records for Duplicates?",
                        "No rows are ticked.\n\n"
                        "Do you want to check all records in this tab for duplicates?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    )
                    if reply != QMessageBox.Yes:
                        return
                    self._on_deduplicate_features(
                        val_id, layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected, process_all=True
                    )
                    return

                QMessageBox.information(
                    self,
                    "Nothing Selected",
                    "Please tick the box of at least one row before clicking Apply Fix Action."
                )
                return

            if act_id == "concatenate_ea_geocode" or "ea_geocode" in act_text:
                self._on_concatenate_ea_geocode(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "delete_selected_features" or ("delete" in act_text and "duplicate" not in act_text):
                self._delete_selected_features(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "generate_point_geometry" or "generate point" in act_text:
                self._on_generate_point_geometry(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "deduplicate_features" or "duplicate" in act_text:
                self._on_deduplicate_features(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "concatenate_bsn_geoid" or "bsn_geoid" in act_text or "bsn" in act_text:
                self._on_concatenate_bsn_geoid(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "copy_geometry_to_coordinates" or ("copy" in act_text and ("geometry" in act_text or "longitude" in act_text or "latitude" in act_text)):
                self._on_copy_geometry_to_coordinates(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "update_datafiles_coordinates" or ("update" in act_text and "datafile" in act_text):
                self._on_update_datafile_coordinates(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "update_point_geometry" or ("update" in act_text and ("geometry" in act_text or "sf_longitude" in act_text)):
                self._on_update_point_geometry(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "update_values_by_expression" or ("expression" in act_text):
                self._on_update_values_by_expression(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            elif act_id == "add_justification" or ("justification" in act_text):
                self._on_add_justification(
                    layer, table, combo_actions=combo_actions, btn_update_selected=btn_update_selected
                )
            else:
                QMessageBox.information(
                    self,
                    "Choose an Action",
                    "Please choose an action from the Actions dropdown first."
                )

        btn_update_selected.clicked.connect(_on_trigger_update_selected)

        def _on_combo_actions_changed(idx: int):
            if not is_valid_qobject(self) or not is_valid_qobject(table):
                return
            act_id = str(combo_actions.itemData(idx, Qt.UserRole) or "").strip()
            action_text = combo_actions.itemText(idx).lower()
            if idx > 0 and combo_actions.itemText(idx):
                combo_actions.setToolTip(combo_actions.itemText(idx))
            if act_id == "deduplicate_features" or "duplicate" in action_text:
                # Automatically select/check all features in the tab
                table.setProperty("is_populating", True)
                visible_count = 0
                for r in range(table.rowCount()):
                    if not table.isRowHidden(r):
                        it = table.item(r, 0)
                        if it:
                            it.setCheckState(Qt.Checked)
                            visible_count += 1
                table.setProperty("is_populating", False)
                table.selectAll()
                btn_update_selected.setText(f"Apply Fix Action ({visible_count})" if visible_count > 0 else "Apply Fix Action")
                btn_update_selected.setEnabled(visible_count > 0)
                if btn_select_all:
                    btn_select_all.setText("Select None")
                    toggle_ic = QgsApplication.getThemeIcon("mActionDeselectAll.svg")
                    if not toggle_ic.isNull():
                        btn_select_all.setIcon(toggle_ic)
            else:
                checked_count = sum(
                    1 for r in range(table.rowCount())
                    if not table.isRowHidden(r) and table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked
                )
                sel_count = (
                    len(set(i.row() for i in table.selectionModel().selectedRows() if not table.isRowHidden(i.row())))
                    if hasattr(table, "selectionModel") and table.selectionModel()
                    else 0
                )
                active_sel_count = checked_count if checked_count > 0 else sel_count
                btn_update_selected.setText(f"Apply Fix Action ({active_sel_count})" if active_sel_count > 0 else "Apply Fix Action")
                btn_update_selected.setEnabled(active_sel_count > 0 and bool(act_id or idx > 0))

        combo_actions.currentIndexChanged.connect(_on_combo_actions_changed)
        combo_actions.activated.connect(_on_combo_actions_changed)

        toolbar.addWidget(combo_actions)
        toolbar.addWidget(btn_update_selected)

        is_dirty = self._has_unsaved_changes()

        # Contextual Discard Changes (hidden when clean, shown beside Save Changes when dirty)
        btn_discard_changes = QPushButton("Discard")
        btn_discard_changes.setObjectName("btnDiscardChanges")
        discard_icon = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not discard_icon.isNull():
            btn_discard_changes.setIcon(discard_icon)
        btn_discard_changes.setToolTip("Discard all unsaved edits and restore records to their last saved state")
        btn_discard_changes.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        btn_discard_changes.setMinimumWidth(88)
        btn_discard_changes.setVisible(is_dirty)
        btn_discard_changes.setEnabled(is_dirty)
        btn_discard_changes.setStyleSheet(f"""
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
        btn_discard_changes.clicked.connect(lambda checked=False, v=val_id: self._prompt_discard_confirmation(v))
        toolbar.addWidget(btn_discard_changes)

        # Save Layer Changes
        btn_save_changes = QPushButton("Save Changes")
        btn_save_changes.setObjectName("btnSaveChanges")
        save_icon = QgsApplication.getThemeIcon("mActionSaveEdits.svg")
        if not save_icon.isNull():
            btn_save_changes.setIcon(save_icon)
        btn_save_changes.setToolTip(
            "Commit edits on GeoJSON and Form 2 data to disk and re-run check (Ctrl+S)"
            if is_dirty
            else "No unsaved changes to save"
        )
        btn_save_changes.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        btn_save_changes.setMinimumWidth(125)
        btn_save_changes.setEnabled(is_dirty)
        btn_save_changes.setStyleSheet(f"""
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
        btn_save_changes.clicked.connect(lambda checked=False, v=val_id: self._prompt_save_confirmation(v))
        toolbar.addWidget(btn_save_changes)

        layout.addLayout(toolbar)

        # Feature Table
        table = QTableWidget()
        enable_shift_scroll(table)

        # Target Field Hint Bar with Quick Focus Chips
        if target_cols:
            hint_bar = QHBoxLayout()
            hint_bar.setContentsMargins(2, 0, 2, 2)
            hint_bar.setSpacing(6)

            lbl_hint = QLabel("<b>Target Field(s) to Review/Edit:</b>")
            lbl_hint.setStyleSheet(f"font-size: 11px; color: {colors['target_badge_text']};")
            hint_bar.addWidget(lbl_hint)

            for t_col in target_cols:
                btn_chip = QPushButton(t_col)
                pin_icon = QgsApplication.getThemeIcon("mActionHighlightFeature.svg")
                if not pin_icon.isNull():
                    btn_chip.setIcon(pin_icon)
                    btn_chip.setIconSize(QSize(12, 12))
                btn_chip.setCursor(Qt.PointingHandCursor)
                btn_chip.setToolTip(f"Click to scroll directly to '{t_col}' column")
                btn_chip.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {colors['target_badge_bg']};
                        color: {colors['target_badge_text']};
                        border: 1px solid {colors['target_badge_border']};
                        border-radius: 10px;
                        padding: 2px 8px;
                        font-size: 10.5px;
                        font-weight: 600;
                    }}
                    QPushButton:hover {{
                        background-color: {colors['accent_hover']};
                        color: #FFFFFF;
                        border-color: {colors['accent_hover']};
                    }}
                """)
                btn_chip.clicked.connect(lambda checked=False, c=t_col: self._scroll_to_column(table, c, field_names))
                hint_bar.addWidget(btn_chip)

            hint_bar.addStretch()
            layout.addLayout(hint_bar)

        # Ensure sf_status exists on layer if building point geojson status is present
        if layer and layer.isValid():
            has_status_field = any(f.name().lower() in ("status", "sf_status") for f in layer.fields())
            if not has_status_field:
                try:
                    layer.dataProvider().addAttributes([QgsField("sf_status", QVariant.String)])
                    layer.updateFields()
                except Exception:
                    pass

        headers = [""] + [fn for fn in field_names] + ["Action"]
        action_col = len(headers) - 1
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)

        h_item0 = table.horizontalHeaderItem(0)
        if h_item0:
            sel_icon = QgsApplication.getThemeIcon("mActionSelectAll.svg")
            if not sel_icon.isNull():
                h_item0.setIcon(sel_icon)
            h_item0.setToolTip("Select / Deselect All")

        for c_idx, fn in enumerate(field_names):
            if fn in target_cols:
                h_item = table.horizontalHeaderItem(c_idx + 1)
                if h_item:
                    pin_icon = QgsApplication.getThemeIcon("mActionHighlightFeature.svg")
                    if not pin_icon.isNull():
                        h_item.setIcon(pin_icon)
                    h_item.setToolTip(f"Target column for validation check '{val_id}' (review/edit this field)")
                    h_item.setForeground(QColor(colors["target_badge_text"]))

        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(True)
        table.verticalHeader().setCursor(Qt.PointingHandCursor)
        table.verticalHeader().setToolTip("Click row number to select row, toggle checkbox, and zoom to feature")

        table.setColumnWidth(0, 38)
        table.setColumnWidth(action_col, 80)
        table.setColumnHidden(action_col, True)

        table.setProperty("is_populating", True)

        if layer and layer.isValid():
            features = list(layer.getFeatures())

            # mv_2027_hp_4b_1101_longitude__duplicate uses native:joinbynearest (NEIGHBORS: 10), which
            # emits one row per nearby neighbor. Keep only the first row per sf_fid so each
            # Building Point feature appears once in the table.
            if str(val_id).strip().lower() in ("mv_2027_hp_4b_1101_longitude__duplicate", "mv_2027_hp_4a_longitude__duplicate"):
                _dedup_lmap = {f.name().lower(): f.name() for f in layer.fields()}
                _dedup_fid_col = _dedup_lmap.get("sf_fid") or _dedup_lmap.get("fid")
                _dedup_uuid_col = _dedup_lmap.get("sf_map_uuid") or _dedup_lmap.get("map_uuid")
                if _dedup_fid_col:
                    _seen_dedup_keys = set()
                    _unique_features = []
                    for _f in features:
                        _fv = _f[_dedup_fid_col]
                        if _fv is None or _fv == NULL or str(_fv).strip().lower() in ("", "null", "none"):
                            _uv = _f[_dedup_uuid_col] if _dedup_uuid_col else None
                            if _uv is None or _uv == NULL or str(_uv).strip().lower() in ("", "null", "none"):
                                # No sf_fid or map_uuid to identify the feature: keep the row as-is
                                _unique_features.append(_f)
                                continue
                            _key = f"uuid_{str(_uv).strip().lower()}"
                        else:
                            _key = f"fid_{str(_fv).strip()}"
                        if _key in _seen_dedup_keys:
                            continue
                        _seen_dedup_keys.add(_key)
                        _unique_features.append(_f)
                    features = _unique_features

            table.setRowCount(len(features))
            table.setSortingEnabled(False)

            field_names_lower = {f.name().lower(): f.name() for f in layer.fields()}
            sf_fid_col = field_names_lower.get("sf_fid") or field_names_lower.get("fid")
            df_fid_col = field_names_lower.get("df_fid")
            fid_col = sf_fid_col or df_fid_col

            sf_uuid_col = field_names_lower.get("sf_map_uuid") or field_names_lower.get("sf_mapid")
            df_uuid_col = field_names_lower.get("df_map_uuid") or field_names_lower.get("df_mapid")
            uuid_col = sf_uuid_col or field_names_lower.get("map_uuid") or field_names_lower.get("mapid") or df_uuid_col or field_names_lower.get("uuid")

            def _is_empty(v):
                if v is None or v == NULL:
                    return True
                s = str(v).strip()
                return not s or s.lower() in ("null", "none")

            for row_idx, feat in enumerate(features):
                err_fid = feat.id()
                # Resolve source IDs for GeoJSON (sf_) and Form 2 JSON (df_)
                raw_fid = feat[fid_col] if fid_col else None
                source_fid = raw_fid if (fid_col and not _is_empty(raw_fid)) else feat.id()
                raw_sf_fid = feat[sf_fid_col] if sf_fid_col else None
                sf_fid_val = raw_sf_fid if (sf_fid_col and not _is_empty(raw_sf_fid)) else None
                raw_df_fid = feat[df_fid_col] if df_fid_col else None
                df_fid_val = raw_df_fid if (df_fid_col and not _is_empty(raw_df_fid)) else None

                sf_uuid_val = feat[sf_uuid_col] if sf_uuid_col else None
                sf_uuid_str = str(sf_uuid_val).strip() if (sf_uuid_val is not None and not _is_empty(sf_uuid_val)) else ""
                df_uuid_val = feat[df_uuid_col] if df_uuid_col else None
                df_uuid_str = str(df_uuid_val).strip() if (df_uuid_val is not None and not _is_empty(df_uuid_val)) else ""
                uuid_val = feat[uuid_col] if uuid_col else None
                uuid_str = str(uuid_val).strip() if (uuid_val is not None and not _is_empty(uuid_val)) else ""
                if not uuid_str:
                    uuid_str = df_uuid_str or sf_uuid_str or ""

                # Column 0: Checkbox
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                chk_item.setCheckState(Qt.Unchecked)
                chk_item.setData(Qt.UserRole, source_fid)
                chk_item.setData(Qt.UserRole + 1, uuid_str)
                chk_item.setData(Qt.UserRole + 3, err_fid)
                chk_item.setData(Qt.UserRole + 4, df_fid_val)
                chk_item.setData(Qt.UserRole + 5, df_uuid_str)
                chk_item.setData(Qt.UserRole + 6, sf_fid_val)
                chk_item.setData(Qt.UserRole + 7, sf_uuid_str)
                table.setItem(row_idx, 0, chk_item)

                # Attribute Data Columns (1 to len(field_names))
                is_row_deleted = False
                for col_idx, fname in enumerate(field_names):
                    val = feat[fname]
                    val_str = "" if val is None else str(val)
                    fn_lower = fname.lower()
                    if fn_lower in ("sf_fid", "df_fid"):
                        item = FeatureTableWidgetItem(val_str)
                    else:
                        item = QTableWidgetItem(val_str)
                    if (fn_lower in ("status", "sf_status") and val_str.strip().lower() == "deleted") or (
                        fn_lower in ("is_deleted", "sf_is_deleted") and (val is True or val_str.strip().lower() in ("true", "1", "deleted"))
                    ):
                        is_row_deleted = True
                        self._style_table_cell(item, "deleted")
                    elif fn_lower in ("fid", "sf_fid", "df_fid", "ref_fid"):
                        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        item.setToolTip("Record FID (read-only primary key anchor)")
                        if fname in target_cols:
                            self._style_table_cell(item, "target")
                    elif fn_lower.startswith("ref_"):
                        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        item.setToolTip("Reference dataset attribute (read-only)")
                        if fname in target_cols:
                            self._style_table_cell(item, "target")
                    elif fn_lower in ("x_geometry", "y_geometry", "distance_m"):
                        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                        item.setToolTip("Derived geometry value (read-only)")
                        if fname in target_cols:
                            self._style_table_cell(item, "target")
                    else:
                        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsEditable)
                        if fname in target_cols:
                            self._style_table_cell(item, "target")
                            item.setToolTip(f"Target field for '{val_id}' — review or edit this value")
                    item.setData(Qt.UserRole, source_fid)
                    item.setData(Qt.UserRole + 1, uuid_str)
                    item.setData(Qt.UserRole + 2, fname)
                    item.setData(Qt.UserRole + 3, err_fid)
                    item.setData(Qt.UserRole + 4, df_fid_val)
                    item.setData(Qt.UserRole + 5, df_uuid_str)
                    item.setData(Qt.UserRole + 6, sf_fid_val)
                    item.setData(Qt.UserRole + 7, sf_uuid_str)
                    item.setData(Qt.UserRole + 20, val_str)
                    table.setItem(row_idx, col_idx + 1, item)

                # Column Action: Edit button only (commented out until a dedicated workflow is defined)
                # action_widget = QWidget()
                # action_layout = QHBoxLayout(action_widget)
                # action_layout.setContentsMargins(4, 2, 4, 2)
                # action_layout.setSpacing(4)
                # action_layout.setAlignment(Qt.AlignCenter)
                #
                # btn_row_edit = QPushButton("Edit")
                # btn_row_edit.setToolTip(f"Open Navigation Review Dock / Feature Form for feature #{row_idx + 1}")
                # self._style_row_edit_button(btn_row_edit)
                # btn_row_edit.clicked.connect(
                #     lambda checked=False, s_id=source_fid, u=uuid_str, df_u=df_uuid_str, sf_u=sf_uuid_str: self._launch_review_dock(
                #         val_id, check_name, layer, target_fid=s_id, target_uuid=u or df_u or sf_u
                #     )
                # )
                # action_layout.addWidget(btn_row_edit)
                #
                # table.setCellWidget(row_idx, action_col, action_widget)

            table.setSortingEnabled(True)
            if (
                field_names
                and field_names[0].lower() in ("df_fid", "sf_fid")
                and "duplicate" not in str(val_id).lower()
            ):
                table.sortItems(1, Qt.AscendingOrder)

        table.setProperty("is_populating", False)

        # Wire Signals
        table.itemChanged.connect(
            lambda item: self._on_table_item_changed(
                val_id, layer, table, item, combo_actions=combo_actions, btn_update_selected=btn_update_selected
            )
        )
        table.itemClicked.connect(
            lambda item: self._on_table_row_clicked(
                layer, table, item.row(), col=item.column(), combo_actions=combo_actions, btn_update_selected=btn_update_selected
            )
        )
        table.verticalHeader().sectionClicked.connect(
            lambda row: self._on_vertical_header_section_clicked(
                layer, table, row, combo_actions=combo_actions, btn_update_selected=btn_update_selected
            )
        )
        table.horizontalHeader().sectionClicked.connect(
            lambda col: self._toggle_select_all(
                table, btn_select_all, val_id=val_id, combo_actions=combo_actions, btn_update_selected=btn_update_selected
            ) if col == 0 else None
        )
        btn_select_all.clicked.connect(
            lambda: self._toggle_select_all(
                table, btn_select_all, val_id=val_id, combo_actions=combo_actions, btn_update_selected=btn_update_selected
            )
        )
        edit_filter.textChanged.connect(
            lambda text: self._filter_feature_table(table, text)
        )

        layout.addWidget(table, stretch=1)

        # Keep table anchored at Column 0 so row checkboxes and primary IDs are immediately visible
        if hasattr(table, "horizontalScrollBar") and table.horizontalScrollBar():
            QTimer.singleShot(50, lambda: table.horizontalScrollBar().setValue(0) if is_valid_qobject(self) and is_valid_qobject(table) else None)

        return tab

