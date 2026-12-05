# -*- coding: utf-8 -*-
"""
CBMS MV Embedded Map View, Move Point, Undo, and Hover Snap mixin.
"""
try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403

class CbmsmvMapViewMixin:
    def _create_feature_preview_panel(self) -> QWidget:
        """
        Create the collapsible right-hand Features Preview card with live QGIS project layers
        (including basemap/satellite imagery), Selected/Nearby legend, Labels dropdown, and footer.
        """
        colors = self._get_theme_colors()
        panel = QFrame()
        panel.setObjectName("featurePreviewPanel")
        panel.setMinimumWidth(290)
        panel.setStyleSheet(f"""
            QFrame#featurePreviewPanel {{
                background-color: {colors['surface_bg']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
            }}
        """)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Header Row: Title + Responsive Tool Buttons (icon-only when narrow, icon+text when wide)
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(5)
        lbl_hdr = QLabel("Map View")
        lbl_hdr.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {colors['title']}; border: none;")
        hdr_row.addWidget(lbl_hdr)
        hdr_row.addStretch(1)

        preview_tool_btn_qss = f"""
            QToolButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
                padding: 3px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QToolButton[compact="true"] {{
                padding: 3px;
                min-width: 28px;
            }}
            QToolButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
                border-color: {colors['border_focus']};
            }}
            QToolButton:checked {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                border-color: {colors['accent_light_border']};
            }}
            QToolButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
        """

        self._btn_preview_move_point = QToolButton()
        self._btn_preview_move_point.setText("Move Point")
        self._btn_preview_move_point.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._btn_preview_move_point.setCheckable(True)
        self._btn_preview_move_point.setCursor(Qt.PointingHandCursor)
        self._btn_preview_move_point.setFixedHeight(28)
        move_ic = QgsApplication.getThemeIcon("mActionMoveVertex.svg")
        if move_ic.isNull():
            move_ic = QgsApplication.getThemeIcon("mActionCapturePoint.svg")
        if not move_ic.isNull():
            self._btn_preview_move_point.setIcon(move_ic)
            self._btn_preview_move_point.setIconSize(QSize(15, 15))
        self._btn_preview_move_point.setToolTip(
            "Move Point (Ctrl+M): Left-click to move the selected point; "
            "Right-click another point to switch selection; Esc to exit."
        )
        self._btn_preview_move_point.setStyleSheet(preview_tool_btn_qss)
        self._btn_preview_move_point.toggled.connect(self._on_preview_move_point_toggled)
        hdr_row.addWidget(self._btn_preview_move_point)

        self._btn_preview_undo_move = QToolButton()
        self._btn_preview_undo_move.setText("Undo")
        self._btn_preview_undo_move.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._btn_preview_undo_move.setCursor(Qt.PointingHandCursor)
        self._btn_preview_undo_move.setFixedHeight(28)
        self._btn_preview_undo_move.setEnabled(False)
        undo_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not undo_ic.isNull():
            self._btn_preview_undo_move.setIcon(undo_ic)
            self._btn_preview_undo_move.setIconSize(QSize(15, 15))
        self._btn_preview_undo_move.setToolTip("Undo last point move (Ctrl+Z)")
        self._btn_preview_undo_move.setStyleSheet(preview_tool_btn_qss)
        self._btn_preview_undo_move.clicked.connect(self._on_preview_undo_move)
        hdr_row.addWidget(self._btn_preview_undo_move)

        self._btn_preview_reset_zoom = QToolButton()
        self._btn_preview_reset_zoom.setText("Reset Zoom")
        self._btn_preview_reset_zoom.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._btn_preview_reset_zoom.setCursor(Qt.PointingHandCursor)
        self._btn_preview_reset_zoom.setFixedHeight(28)
        rz_ic = QgsApplication.getThemeIcon("mActionZoomToSelected.svg")
        if rz_ic.isNull():
            rz_ic = QgsApplication.getThemeIcon("mActionZoomIn.svg")
        if not rz_ic.isNull():
            self._btn_preview_reset_zoom.setIcon(rz_ic)
            self._btn_preview_reset_zoom.setIconSize(QSize(15, 15))
        self._btn_preview_reset_zoom.setToolTip(
            "Reset Zoom — return to the default ~45 m close-up around the selected point"
        )
        self._btn_preview_reset_zoom.setStyleSheet(preview_tool_btn_qss)
        self._btn_preview_reset_zoom.clicked.connect(self._reset_preview_zoom)
        hdr_row.addWidget(self._btn_preview_reset_zoom)

        # Compact Split Button for 1-click Auto-Style & Full Package Style Loader
        self._btn_preview_styles = QToolButton()
        self._btn_preview_styles.setText("Styles")
        self._btn_preview_styles.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._btn_preview_styles.setPopupMode(QToolButton.MenuButtonPopup)
        self._btn_preview_styles.setCursor(Qt.PointingHandCursor)
        self._btn_preview_styles.setFixedHeight(28)
        st_ic = QgsApplication.getThemeIcon("symbology.svg")
        if st_ic.isNull():
            st_ic = QgsApplication.getThemeIcon("mActionStyleManager.svg")
        if not st_ic.isNull():
            self._btn_preview_styles.setIcon(st_ic)
            self._btn_preview_styles.setIconSize(QSize(15, 15))
        self._btn_preview_styles.setToolTip(
            "Styles — Click to auto-style all loaded layers with official QML styles (Ctrl+Shift+L).\n"
            "Click the arrow to open the Full Style Loader."
        )
        self._btn_preview_styles.setStyleSheet(f"""
            QToolButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
                padding: 3px 18px 3px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QToolButton[compact="true"] {{
                padding: 3px 16px 3px 6px;
                min-width: 24px;
            }}
            QToolButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
                border-color: {colors['border_focus']};
            }}
            QToolButton::menu-button {{
                border-left: 1px solid {colors['border']};
                width: 15px;
                border-top-right-radius: 5px;
                border-bottom-right-radius: 5px;
            }}
        """)
        styles_menu = QMenu(self._btn_preview_styles)
        act_auto = styles_menu.addAction("Auto-Style All Layers (Ctrl+Shift+L)")
        act_auto.triggered.connect(lambda: self._quick_auto_style_layers(reorder=False))
        styles_menu.addSeparator()
        act_full = styles_menu.addAction("Open Full Style Loader...")
        act_full.triggered.connect(self._open_package_style_loader)
        self._btn_preview_styles.setMenu(styles_menu)
        self._btn_preview_styles.clicked.connect(lambda: self._quick_auto_style_layers(reorder=False))
        hdr_row.addWidget(self._btn_preview_styles)

        self._btn_preview_close = QToolButton()
        self._btn_preview_close.setText("Close")
        self._btn_preview_close.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._btn_preview_close.setCursor(Qt.PointingHandCursor)
        self._btn_preview_close.setFixedHeight(28)
        close_ic = QgsApplication.getThemeIcon("mIconClose.svg")
        if close_ic.isNull():
            close_ic = self.style().standardIcon(QStyle.SP_TitleBarCloseButton)
        if not close_ic.isNull():
            self._btn_preview_close.setIcon(close_ic)
            self._btn_preview_close.setIconSize(QSize(14, 14))
        self._btn_preview_close.setToolTip("Close Map View panel")
        self._btn_preview_close.setStyleSheet(preview_tool_btn_qss)
        self._btn_preview_close.clicked.connect(lambda: self._toggle_feature_preview(force_visible=False))
        hdr_row.addWidget(self._btn_preview_close)
        layout.addLayout(hdr_row)

        self._preview_header_buttons = [
            self._btn_preview_move_point,
            self._btn_preview_undo_move,
            self._btn_preview_reset_zoom,
            self._btn_preview_styles,
            self._btn_preview_close,
        ]
        self._preview_header_compact_mode: Optional[bool] = None
        panel.installEventFilter(self)
        QTimer.singleShot(0, self._update_preview_header_responsive_mode)

        # Legend Row: Selected + Nearby
        legend_row = QHBoxLayout()
        legend_row.setSpacing(12)
        lbl_leg = QLabel(
            "<span style='color:#10B981; font-size:13px;'>&#9679;</span> "
            f"<span style='color:{colors['text_secondary']}; font-size:11px;'>Selected</span>"
            "&nbsp;&nbsp;&nbsp;"
            "<span style='color:#94A3B8; font-size:13px;'>&#9679;</span> "
            f"<span style='color:{colors['text_secondary']}; font-size:11px;'>Nearby (50m)</span>"
        )
        lbl_leg.setStyleSheet("border: none;")
        legend_row.addWidget(lbl_leg)
        legend_row.addStretch(1)
        layout.addLayout(legend_row)

        # Inspect Layer Selector Row (controls which layer snaps & shows details in the bubble)
        layer_row = QHBoxLayout()
        layer_row.setSpacing(6)
        lbl_lyr = QLabel("Inspect Layer")
        lbl_lyr.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']}; border: none;")
        layer_row.addWidget(lbl_lyr)

        self._combo_preview_layer = QComboBox()
        self._combo_preview_layer.setToolTip("Choose which vector layer to snap to and inspect in the hover bubble")
        self._combo_preview_layer.addItem("Auto (Active / Building Points)", "")
        self._combo_preview_layer.currentIndexChanged.connect(lambda _: self._hide_preview_snap_bubble())
        layer_row.addWidget(self._combo_preview_layer, stretch=1)
        layout.addLayout(layer_row)

        # Embedded Native QgsMapCanvas
        self._preview_canvas = None
        self._preview_pan_tool = None
        self._preview_move_tool = None
        self._preview_rb_selected = None
        self._preview_rb_ring = None
        self._preview_rb_nearby = None
        self._preview_rb_snap = None
        self._preview_bubble = None
        self._preview_bubble_lbl = None
        self._preview_last_snap_key = None
        self._preview_hover_pt = None
        self._preview_last_target = None  # Tuple (source_layer, QgsFeature)
        self._preview_last_row_ctx = None  # Tuple (error_layer, table, row)
        self._preview_has_focused_feature = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(60)
        self._preview_timer.timeout.connect(self._update_feature_preview)

        self._preview_hover_timer = QTimer(self)
        self._preview_hover_timer.setSingleShot(True)
        self._preview_hover_timer.setInterval(30)
        self._preview_hover_timer.timeout.connect(self._process_preview_hover_snap)

        if QgsMapCanvas is not None:
            canvas = QgsMapCanvas(panel)
            canvas.setCanvasColor(QColor("#1E1E1E" if self.is_dark else "#FFFFFF"))
            canvas.enableAntiAliasing(True)
            canvas.setRenderFlag(False)
            canvas.setMinimumHeight(240)
            canvas.setStyleSheet(f"border: 1px solid {colors['border']}; border-radius: 4px;")
            if QgsMapToolPan is not None:
                self._preview_pan_tool = QgsMapToolPan(canvas)
                canvas.setMapTool(self._preview_pan_tool)
            if QgsMapToolEmitPoint is not None:
                self._preview_move_tool = QgsMapToolEmitPoint(canvas)
                self._preview_move_tool.canvasClicked.connect(self._on_preview_move_point_clicked)
            self._syncing_preview_extent = False

            def _on_preview_xy_moved(map_pt):
                if not self._preview_panel.isVisible():
                    return
                self._preview_hover_pt = map_pt
                self._preview_hover_timer.start()

            canvas.xyCoordinates.connect(_on_preview_xy_moved)
            self._preview_pan_press_pos = None
            canvas.installEventFilter(self)
            if canvas.viewport() is not None:
                canvas.viewport().installEventFilter(self)
            self._preview_canvas = canvas
            layout.addWidget(canvas, stretch=1)

            # Floating Cloud / Bubble Callout for snapped point attributes
            bubble = QFrame(self, Qt.ToolTip | Qt.FramelessWindowHint)
            bubble.setObjectName("previewPointBubble")
            bubble.setAttribute(Qt.WA_ShowWithoutActivating, True)
            bubble.setStyleSheet(f"""
                QFrame#previewPointBubble {{
                    background-color: {colors['surface_elevated']};
                    border: 1px solid {colors['border_focus']};
                    border-radius: 10px;
                }}
            """)
            b_layout = QVBoxLayout(bubble)
            b_layout.setContentsMargins(10, 8, 10, 8)
            b_lbl = QLabel(bubble)
            b_lbl.setTextFormat(Qt.RichText)
            b_lbl.setWordWrap(False)
            b_lbl.setStyleSheet(f"border: none; color: {colors['text_primary']}; font-size: 11px;")
            b_layout.addWidget(b_lbl)
            bubble.hide()
            self._preview_bubble = bubble
            self._preview_bubble_lbl = b_lbl

            if QgsRubberBand is not None:
                # Outer ring around selected point
                rb_ring = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
                rb_ring.setColor(QColor(16, 185, 129, 210))
                rb_ring.setFillColor(QColor(16, 185, 129, 55))
                rb_ring.setIcon(QgsRubberBand.ICON_CIRCLE)
                rb_ring.setIconSize(22)
                rb_ring.setWidth(2)
                self._preview_rb_ring = rb_ring

                # Core selected point marker
                rb_sel = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
                rb_sel.setColor(QColor("#065F46"))
                rb_sel.setFillColor(QColor("#10B981"))
                rb_sel.setIcon(QgsRubberBand.ICON_CIRCLE)
                rb_sel.setIconSize(10)
                rb_sel.setWidth(2)
                self._preview_rb_selected = rb_sel

                # Nearby points within 50m
                rb_near = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
                rb_near.setColor(QColor("#64748B"))
                rb_near.setFillColor(QColor(148, 163, 184, 150))
                rb_near.setIcon(QgsRubberBand.ICON_CIRCLE)
                rb_near.setIconSize(7)
                rb_near.setWidth(1)
                self._preview_rb_nearby = rb_near

                # Magnetic 12px hover snap ring
                rb_snap = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
                rb_snap.setColor(QColor("#F59E0B"))
                rb_snap.setFillColor(QColor(245, 158, 11, 60))
                rb_snap.setIcon(QgsRubberBand.ICON_CIRCLE)
                rb_snap.setIconSize(18)
                rb_snap.setWidth(2)
                self._preview_rb_snap = rb_snap
        else:
            fallback_lbl = QLabel("Map canvas preview is unavailable in headless mode.")
            fallback_lbl.setAlignment(Qt.AlignCenter)
            layout.addWidget(fallback_lbl, stretch=1)

        # Footer Info Row
        self._lbl_preview_footer = QLabel("Click any row to preview its location.")
        self._lbl_preview_footer.setWordWrap(True)
        self._lbl_preview_footer.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']}; border: none;")
        layout.addWidget(self._lbl_preview_footer)

        return panel

    def _toggle_feature_preview(self, force_visible: Optional[bool] = None) -> None:
        """Show or hide the collapsible Features Preview panel (zero rendering cost when hidden)."""
        if not is_valid_qobject(self) or not hasattr(self, "_preview_panel"):
            return
        new_vis = (not self._preview_panel.isVisible()) if force_visible is None else bool(force_visible)
        self._preview_panel.setVisible(new_vis)
        if hasattr(self, "btn_feature_preview") and is_valid_qobject(self.btn_feature_preview):
            self.btn_feature_preview.setChecked(new_vis)
        if self._preview_canvas is not None and is_valid_qobject(self._preview_canvas):
            self._preview_canvas.setRenderFlag(new_vis)
            if not new_vis and getattr(self, "_btn_preview_move_point", None) is not None and is_valid_qobject(self._btn_preview_move_point):
                if self._btn_preview_move_point.isChecked():
                    self._btn_preview_move_point.setChecked(False)
        if not new_vis:
            if hasattr(self, "_preview_timer") and self._preview_timer:
                self._preview_timer.stop()
            if hasattr(self, "_preview_hover_timer") and self._preview_hover_timer:
                self._preview_hover_timer.stop()
            if self._preview_canvas is not None and is_valid_qobject(self._preview_canvas):
                try:
                    self._preview_canvas.stopRendering()
                except Exception:
                    pass
            self._hide_preview_snap_bubble()
            self._preview_has_focused_feature = False
        if new_vis:
            self._refresh_preview_layer_combo()
            if hasattr(self, "_main_splitter"):
                total_w = max(self._main_splitter.width(), 900)
                self._main_splitter.setSizes([int(total_w * 0.65), int(total_w * 0.35)])
            if self._preview_last_target is not None:
                self._update_feature_preview(force_reset_zoom=True)
            else:
                self._load_initial_preview_canvas()

    def _import_package_style_loader(self):
        """Safely import package_style_loader module regardless of plugin package context."""
        try:
            from ...gmd_scripts import package_style_loader as psl
            return psl
        except (ImportError, ValueError):
            pass
        try:
            from gmd_scripts import package_style_loader as psl
            return psl
        except ImportError:
            pass
        try:
            import importlib.util
            plugin_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            psl_path = os.path.join(plugin_root, "gmd_scripts", "package_style_loader.py")
            if os.path.exists(psl_path):
                spec = importlib.util.spec_from_file_location("package_style_loader", psl_path)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    return mod
        except Exception:
            pass
        return None

    def _quick_auto_style_layers(self, reorder: bool = False) -> None:
        """
        1-click auto-style all loaded vector layers in the QGIS project using
        package_style_loader's role detection and official QML styles, then refresh Map View.
        """
        psl = self._import_package_style_loader()
        if psl is None:
            if hasattr(self, "lbl_footer_status") and self.lbl_footer_status:
                self.lbl_footer_status.setText("Could not load Package Style Loader module.")
            return

        proj = self.project if self.project else QgsProject.instance()
        if not proj:
            return

        applied_names: List[str] = []
        styled_layers: List[QgsMapLayer] = []
        for lyr in proj.mapLayers().values():
            if not isinstance(lyr, QgsVectorLayer) or not lyr.isValid() or not lyr.isSpatial():
                continue
            # Skip temporary validation output layers
            if getattr(lyr, "providerType", lambda: "")() == "memory" and lyr.name().startswith("mv_2027_"):
                continue
            _role, suggested_qml = psl.detect_layer_role(lyr.name())
            if suggested_qml and suggested_qml != "(None)":
                if psl.apply_qml_to_layer(lyr, suggested_qml):
                    applied_names.append(lyr.name())
                    styled_layers.append(lyr)

        # Optional layer-tree reordering (Building Points on top -> Boundaries below)
        if reorder and styled_layers:
            try:
                from qgis.core import QgsLayerTreeGroup, QgsLayerTreeLayer
                root = proj.layerTreeRoot()
                parent_groups: Dict[str, Any] = {}
                for lyr in styled_layers:
                    node = root.findLayer(lyr.id())
                    if node is not None:
                        parent = node.parent()
                        if isinstance(parent, QgsLayerTreeGroup):
                            parent_groups[parent.name() or "__root__"] = parent
                if not parent_groups:
                    parent_groups["__root__"] = root
                for grp in parent_groups.values():
                    children = []
                    for ch in grp.children():
                        if isinstance(ch, QgsLayerTreeLayer) and ch.layer() is not None:
                            l_obj = ch.layer()
                            children.append((ch, psl.get_layer_tree_priority(l_obj.name()), l_obj.name().lower()))
                    if len(children) > 1:
                        children.sort(key=lambda x: (x[1], x[2]))
                        for idx, (ch_node, _, _) in enumerate(children):
                            cloned = ch_node.clone()
                            grp.insertChildNode(idx, cloned)
                            grp.removeChildNode(ch_node)
            except Exception:
                pass

        # Refresh both Map View and main QGIS canvas
        if self._preview_canvas is not None and is_valid_qobject(self._preview_canvas):
            if reorder and self.iface and self.iface.mapCanvas():
                try:
                    self._preview_canvas.setLayers([l for l in self.iface.mapCanvas().layers() if l and l.isValid()])
                except Exception:
                    pass
            self._preview_canvas.refresh()
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

        cnt = len(applied_names)
        if cnt > 0:
            msg = f"Styled {cnt} layer(s)" + (" & reordered" if reorder else "")
        else:
            msg = "No matching layers found to auto-style."

        if hasattr(self, "_lbl_preview_footer") and is_valid_qobject(self._lbl_preview_footer):
            self._lbl_preview_footer.setText(msg)
        if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(msg)

    def _open_package_style_loader(self) -> None:
        """Launch the full Package Style Loader dialog for custom/manual QML overrides."""
        psl = self._import_package_style_loader()
        if psl is None:
            QMessageBox.warning(self, "Style Loader", "Could not load package_style_loader.py.")
            return
        try:
            self._psl_dialog = psl.show_package_style_loader_dialog(self.iface)
        except Exception as exc:
            QMessageBox.warning(self, "Style Loader", f"Failed to open Style Loader:\n{exc}")

    def _load_initial_preview_canvas(self) -> None:
        """Initialize the embedded Map View with current QGIS project layers and extent before any row is clicked."""
        if not is_valid_qobject(self) or not hasattr(self, "_preview_panel") or not self._preview_panel.isVisible():
            return
        if self._preview_canvas is None or not is_valid_qobject(self._preview_canvas):
            return

        proj = self.project if self.project else QgsProject.instance()
        live_layers: List[QgsMapLayer] = []
        init_ext: Optional[QgsRectangle] = None
        dest_crs = None

        if self.iface and self.iface.mapCanvas():
            main_c = self.iface.mapCanvas()
            live_layers = [l for l in main_c.layers() if l and l.isValid()]
            dest_crs = main_c.mapSettings().destinationCrs()
            ext_cand = main_c.extent()
            if ext_cand and not ext_cand.isEmpty():
                init_ext = QgsRectangle(ext_cand)
        else:
            root = proj.layerTreeRoot() if proj else None
            if root:
                live_layers = [l for l in root.checkedLayers() if l and l.isValid()]
            dest_crs = proj.crs() if (proj and proj.crs().isValid()) else None

        if not dest_crs or not dest_crs.isValid():
            dest_crs = QgsCoordinateReferenceSystem("EPSG:3857")

        if init_ext is None or init_ext.isEmpty():
            main_lyr = self._get_or_load_main_building_layer(silent=True) if hasattr(self, "_get_or_load_main_building_layer") else None
            if main_lyr and main_lyr.isValid() and not main_lyr.extent().isEmpty():
                init_ext = QgsRectangle(main_lyr.extent())
                if main_lyr not in live_layers:
                    live_layers = [main_lyr] + live_layers

        if not live_layers:
            return

        self._syncing_preview_extent = True
        try:
            self._preview_canvas.setDestinationCrs(dest_crs)
            self._preview_canvas.setLayers(live_layers)
            if init_ext is not None and not init_ext.isEmpty():
                self._preview_canvas.setExtent(init_ext)
            self._preview_canvas.setRenderFlag(True)
            self._preview_canvas.refresh()
        finally:
            self._syncing_preview_extent = False

    def _reset_preview_zoom(self) -> None:
        """Snap Map View back to the default ~45 m close-up around the focused point (or initial extent)."""
        if not is_valid_qobject(self):
            return
        if self._preview_last_target is not None:
            self._update_feature_preview(force_reset_zoom=True)
        else:
            self._load_initial_preview_canvas()

    def _refresh_preview_layer_combo(self) -> None:
        """Populate the Map View 'Inspect Layer' dropdown with available spatial vector layers."""
        if not hasattr(self, "_combo_preview_layer") or not is_valid_qobject(self._combo_preview_layer):
            return
        combo = self._combo_preview_layer
        prev_id = str(combo.currentData() or "")
        proj = self.project if self.project else QgsProject.instance()

        vec_layers: List[QgsVectorLayer] = []
        seen_ids = set()
        if self.iface and self.iface.mapCanvas():
            for lyr in self.iface.mapCanvas().layers():
                if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.isSpatial() and lyr.id() not in seen_ids:
                    vec_layers.append(lyr)
                    seen_ids.add(lyr.id())
        if proj:
            for lyr in proj.mapLayers().values():
                if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.isSpatial() and lyr.id() not in seen_ids:
                    vec_layers.append(lyr)
                    seen_ids.add(lyr.id())

        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem("Auto (Active / Building Points)", "")
            for lyr in vec_layers:
                combo.addItem(lyr.name(), lyr.id())
            if prev_id:
                idx = combo.findData(prev_id)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
        finally:
            combo.blockSignals(False)

    def _resolve_preview_inspect_layer(self) -> Optional[QgsVectorLayer]:
        """Return the vector layer chosen in the 'Inspect Layer' dropdown (or Auto active/main layer)."""
        proj = self.project if self.project else QgsProject.instance()
        if hasattr(self, "_combo_preview_layer") and is_valid_qobject(self._combo_preview_layer):
            chosen_id = str(self._combo_preview_layer.currentData() or "").strip()
            if chosen_id and proj:
                lyr = proj.mapLayer(chosen_id)
                if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.isSpatial():
                    return lyr
        if (
            self._preview_last_target
            and self._preview_last_target[0]
            and is_valid_qobject(self._preview_last_target[0])
            and self._preview_last_target[0].isValid()
        ):
            return self._preview_last_target[0]
        if hasattr(self, "_get_or_load_main_building_layer"):
            return self._get_or_load_main_building_layer(silent=True)
        return None

    def _schedule_feature_preview(self, source_layer: Optional[QgsVectorLayer], feat: Optional[QgsFeature]) -> None:
        """Record the selected feature and schedule a debounced preview refresh if the panel is open."""
        if not is_valid_qobject(self):
            return
        if source_layer is not None and feat is not None and feat.isValid():
            self._preview_last_target = (source_layer, QgsFeature(feat))
        if hasattr(self, "_preview_panel") and self._preview_panel.isVisible():
            if hasattr(self, "_preview_timer"):
                self._preview_timer.start()

    def _update_feature_preview(self, force_reset_zoom: bool = False) -> None:
        """Render the live QGIS project layers (including basemap/satellite) with Smart Pan & Preserve Zoom."""
        if not is_valid_qobject(self) or not hasattr(self, "_preview_panel") or not self._preview_panel.isVisible():
            return
        if self._preview_canvas is None or not is_valid_qobject(self._preview_canvas):
            return
        if not self._preview_last_target:
            return

        self._refresh_preview_layer_combo()
        source_layer, feat = self._preview_last_target
        if not source_layer or not source_layer.isValid() or not feat or not feat.isValid():
            return

        geom = feat.geometry()
        if not geom or geom.isEmpty():
            if self._preview_rb_selected:
                self._preview_rb_selected.reset(QgsWkbTypes.PointGeometry)
            if self._preview_rb_ring:
                self._preview_rb_ring.reset(QgsWkbTypes.PointGeometry)
            if self._preview_rb_nearby:
                self._preview_rb_nearby.reset(QgsWkbTypes.PointGeometry)
            self._lbl_preview_footer.setText(f"FID #{feat.id()} has no geometry to preview.")
            return

        proj = self.project if self.project else QgsProject.instance()
        # Collect live visible project layers (including satellite/basemap tiles)
        live_layers: List[QgsMapLayer] = []
        if self.iface and self.iface.mapCanvas():
            live_layers = [l for l in self.iface.mapCanvas().layers() if l and l.isValid()]
            dest_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
        else:
            root = proj.layerTreeRoot() if proj else None
            if root:
                live_layers = [l for l in root.checkedLayers() if l and l.isValid()]
            dest_crs = proj.crs() if (proj and proj.crs().isValid()) else source_layer.crs()

        if not dest_crs or not dest_crs.isValid():
            dest_crs = QgsCoordinateReferenceSystem("EPSG:3857")
        if source_layer not in live_layers:
            live_layers = [source_layer] + live_layers

        src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        g_disp = QgsGeometry(geom)
        if src_crs != dest_crs:
            try:
                xform = QgsCoordinateTransform(src_crs, dest_crs, proj.transformContext() if proj else QgsProject.instance().transformContext())
                g_disp.transform(xform)
            except Exception:
                pass

        layers_for_canvas = list(live_layers)

        # Compute nearby features within ~50m using fast spatial bounding-box filter
        nearby_count = 0
        if self._preview_rb_nearby is not None:
            self._preview_rb_nearby.reset(QgsWkbTypes.PointGeometry)
            try:
                is_src_geo = src_crs.isGeographic()
                near_buf = 0.0005 if is_src_geo else 50.0
                bb = geom.boundingBox()
                search_rect = QgsRectangle(
                    bb.xMinimum() - near_buf,
                    bb.yMinimum() - near_buf,
                    bb.xMaximum() + near_buf,
                    bb.yMaximum() + near_buf,
                )
                req = QgsFeatureRequest().setFilterRect(search_rect).setSubsetOfAttributes([])
                xform_n = (
                    QgsCoordinateTransform(src_crs, dest_crs, proj.transformContext() if proj else QgsProject.instance().transformContext())
                    if src_crs != dest_crs
                    else None
                )
                for nf in source_layer.getFeatures(req):
                    if nf.id() == feat.id():
                        continue
                    ng = nf.geometry()
                    if ng and not ng.isEmpty():
                        ng_c = QgsGeometry(ng)
                        if xform_n is not None:
                            ng_c.transform(xform_n)
                        self._preview_rb_nearby.addGeometry(ng_c, None)
                        nearby_count += 1
            except Exception:
                pass

        # Update Selected rubber bands
        if self._preview_rb_ring is not None:
            self._preview_rb_ring.reset(QgsWkbTypes.PointGeometry)
            self._preview_rb_ring.setToGeometry(g_disp, None)
        if self._preview_rb_selected is not None:
            self._preview_rb_selected.reset(QgsWkbTypes.PointGeometry)
            self._preview_rb_selected.setToGeometry(g_disp, None)

        # Configure canvas CRS, layers, and Smart Pan / Preserve Zoom extent
        self._syncing_preview_extent = True
        try:
            cur_crs = self._preview_canvas.mapSettings().destinationCrs()
            crs_changed = (not cur_crs or not cur_crs.isValid() or cur_crs != dest_crs)
            if crs_changed:
                self._preview_canvas.setDestinationCrs(dest_crs)

            cur_layer_ids = [l.id() for l in self._preview_canvas.layers() if l and l.isValid()]
            new_layer_ids = [l.id() for l in layers_for_canvas if l and l.isValid()]
            layers_changed = (cur_layer_ids != new_layer_ids)
            if layers_changed:
                self._preview_canvas.setLayers(layers_for_canvas)

            disp_bb = g_disp.boundingBox()
            pt_disp = disp_bb.center()
            current_ext = self._preview_canvas.extent()
            has_valid_ext = bool(current_ext and not current_ext.isEmpty() and current_ext.width() > 0 and current_ext.height() > 0)

            needs_refresh = crs_changed or layers_changed

            if force_reset_zoom or (not self._preview_has_focused_feature) or (not has_valid_ext):
                # First focus (or explicit Reset Zoom): zoom to default ~45m building view
                pad = 0.00045 if dest_crs.isGeographic() else 45.0
                if disp_bb.width() < pad * 2 or disp_bb.height() < pad * 2:
                    cx, cy = pt_disp.x(), pt_disp.y()
                    zoom_rect = QgsRectangle(cx - pad, cy - pad, cx + pad, cy + pad)
                else:
                    zoom_rect = disp_bb.buffered(max(disp_bb.width(), disp_bb.height()) * 0.25)
                self._preview_canvas.setExtent(zoom_rect)
                self._preview_has_focused_feature = True
                needs_refresh = True
            else:
                # Smart Pan (Preserve Zoom): only re-center if point falls outside the inner 70% box
                margin_x = current_ext.width() * 0.15
                margin_y = current_ext.height() * 0.15
                inner_rect = QgsRectangle(
                    current_ext.xMinimum() + margin_x,
                    current_ext.yMinimum() + margin_y,
                    current_ext.xMaximum() - margin_x,
                    current_ext.yMaximum() - margin_y,
                )
                if not inner_rect.contains(pt_disp):
                    self._preview_canvas.setCenter(pt_disp)
                    needs_refresh = True

            self._preview_canvas.setRenderFlag(True)
            if needs_refresh:
                self._preview_canvas.refresh()
        finally:
            self._syncing_preview_extent = False

        # Update footer coordinates & nearby count
        coord_txt = ""
        try:
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            g_wgs = QgsGeometry(geom)
            if src_crs != wgs84:
                g_wgs.transform(QgsCoordinateTransform(src_crs, wgs84, proj.transformContext() if proj else QgsProject.instance().transformContext()))
            pt_w = g_wgs.centroid().asPoint() if g_wgs.type() != QgsWkbTypes.PointGeometry else g_wgs.asPoint()
            coord_txt = f" • ({pt_w.x():.6f}, {pt_w.y():.6f})"
        except Exception:
            pass

        self._lbl_preview_footer.setText(
            f"FID #{feat.id()}{coord_txt} • {nearby_count} nearby feature(s) within 50m."
        )

    def _is_builtin_map_view_visible(self) -> bool:
        """Return True when the embedded Map View panel and its QgsMapCanvas are active and visible."""
        panel = getattr(self, "_preview_panel", None)
        canvas = getattr(self, "_preview_canvas", None)
        return bool(
            panel is not None
            and canvas is not None
            and is_valid_qobject(panel)
            and is_valid_qobject(canvas)
            and panel.isVisible()
        )

    def _on_preview_move_point_toggled(self, checked: bool) -> None:
        """Switch the built-in Map View between Move Point click tool and Pan tool."""
        canvas = getattr(self, "_preview_canvas", None)
        if canvas is None or not is_valid_qobject(canvas):
            return
        if checked:
            if self._preview_move_tool is not None:
                self._hide_preview_snap_bubble()
                canvas.setMapTool(self._preview_move_tool)
                canvas.setCursor(Qt.CrossCursor)
                if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                    self.lbl_footer_status.setText(
                        "Move Point active — Left-click to move selected point, Right-click another point to switch, Esc to exit."
                    )
        else:
            if self._preview_pan_tool is not None:
                canvas.setMapTool(self._preview_pan_tool)
            canvas.unsetCursor()
            if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                self.lbl_footer_status.setText("Move Point deactivated — returned to Pan mode.")

    def _on_preview_move_point_clicked(self, map_pt: Any, button: Any) -> None:
        """Move the currently focused feature on Left-click, or switch target on Right-click."""
        if not is_valid_qobject(self):
            return
        btn_move = getattr(self, "_btn_preview_move_point", None)
        if btn_move is None or not is_valid_qobject(btn_move) or not btn_move.isChecked():
            return
        if button == Qt.RightButton:
            self._pick_preview_feature_at(map_pt)
            return
        if button != Qt.LeftButton:
            return
        if not self._preview_last_target:
            if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                self.lbl_footer_status.setText("Select a single row in the table first, then click on the Map View.")
            return

        source_layer, feat = self._preview_last_target
        if not source_layer or not source_layer.isValid() or not feat or not feat.isValid():
            return

        canvas = getattr(self, "_preview_canvas", None)
        if canvas is None or not is_valid_qobject(canvas):
            return

        proj = self.project if self.project else QgsProject.instance()
        xform_ctx = proj.transformContext() if proj else QgsProject.instance().transformContext()
        dest_crs = canvas.mapSettings().destinationCrs()
        src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")

        # Transform clicked point to source_layer CRS (for geometry) and WGS84 (for lon/lat attributes)
        pt_layer = QgsPointXY(map_pt.x(), map_pt.y())
        if dest_crs and dest_crs.isValid() and dest_crs != src_crs:
            try:
                pt_layer = QgsCoordinateTransform(dest_crs, src_crs, xform_ctx).transform(pt_layer)
            except Exception:
                return

        pt_wgs = QgsPointXY(pt_layer.x(), pt_layer.y())
        if src_crs != wgs84:
            try:
                pt_wgs = QgsCoordinateTransform(src_crs, wgs84, xform_ctx).transform(pt_wgs)
            except Exception:
                pass

        new_lon = round(float(pt_wgs.x()), 7)
        new_lat = round(float(pt_wgs.y()), 7)
        new_lon_str = f"{new_lon:.7f}"
        new_lat_str = f"{new_lat:.7f}"
        new_geom = QgsGeometry.fromPointXY(pt_layer)

        def _set_coord_attrs(lyr: QgsVectorLayer, fid_int: int) -> None:
            flds = lyr.fields()
            for col_name, num_val, str_val in (
                ("longitude", new_lon, new_lon_str),
                ("sf_longitude", new_lon, new_lon_str),
                ("longitud", new_lon, new_lon_str),
                ("x_geometry", new_lon, new_lon_str),
                ("latitude", new_lat, new_lat_str),
                ("sf_latitude", new_lat, new_lat_str),
                ("latitud", new_lat, new_lat_str),
                ("y_geometry", new_lat, new_lat_str),
            ):
                idx = flds.lookupField(col_name)
                if idx != -1:
                    ftype = flds.at(idx).type()
                    val_to_set = num_val if ftype == QVariant.Double else str_val
                    lyr.changeAttributeValue(fid_int, idx, val_to_set)

        # Snapshot current state for instant multi-step Undo Move
        _coord_cols = (
            "longitude", "sf_longitude", "longitud", "x_geometry",
            "latitude", "sf_latitude", "latitud", "y_geometry",
        )
        cur_src_feat = source_layer.getFeature(feat.id())
        if not cur_src_feat or not cur_src_feat.isValid():
            cur_src_feat = feat
        old_src_geom = QgsGeometry(cur_src_feat.geometry()) if (cur_src_feat.geometry() and not cur_src_feat.geometry().isEmpty()) else None
        old_src_attrs: Dict[int, Any] = {}
        src_flds = source_layer.fields()
        for cname in _coord_cols:
            c_idx = src_flds.lookupField(cname)
            if c_idx != -1:
                old_src_attrs[c_idx] = cur_src_feat.attribute(c_idx)

        undo_entry: Dict[str, Any] = {
            "source_layer": source_layer,
            "fid": int(feat.id()),
            "old_geom": old_src_geom,
            "old_src_attrs": old_src_attrs,
            "err_layer": None,
            "err_fid": None,
            "old_err_geom": None,
            "old_err_attrs": {},
            "table": None,
            "row_i": -1,
            "old_cell_texts": [],
            "recenter_prev_entry": None,
            "had_recenter_entry": False,
        }

        prev_suppress = getattr(self, "_suppress_dirty_ui_refresh", False)
        self._suppress_dirty_ui_refresh = True
        try:
            # 1. Update primary source_layer (Building Points GeoJSON)
            if not source_layer.isEditable():
                source_layer.startEditing()
            source_layer.beginEditCommand("Move Point")
            try:
                source_layer.changeGeometry(feat.id(), new_geom)
                _set_coord_attrs(source_layer, feat.id())
            finally:
                source_layer.endEditCommand()

            # 2. Update active results error_layer & table row cells (or Recenter table) if available
            row_ctx = getattr(self, "_preview_last_row_ctx", None)
            if row_ctx and len(row_ctx) == 3:
                err_layer, tbl, row_i = row_ctx
                if is_valid_qobject(tbl) and 0 <= row_i < tbl.rowCount():
                    undo_entry["table"] = tbl
                    undo_entry["row_i"] = row_i
                    if err_layer and is_valid_qobject(err_layer) and err_layer.isValid():
                        chk_it = tbl.item(row_i, 0)
                        err_fid = chk_it.data(Qt.UserRole + 3) if chk_it is not None else None
                        if err_fid is not None:
                            try:
                                err_fid_int = int(err_fid)
                                cur_err_feat = err_layer.getFeature(err_fid_int)
                                if cur_err_feat and cur_err_feat.isValid():
                                    undo_entry["err_layer"] = err_layer
                                    undo_entry["err_fid"] = err_fid_int
                                    if err_layer.isSpatial() and cur_err_feat.geometry() and not cur_err_feat.geometry().isEmpty():
                                        undo_entry["old_err_geom"] = QgsGeometry(cur_err_feat.geometry())
                                    eflds = err_layer.fields()
                                    for cname in _coord_cols:
                                        e_idx = eflds.lookupField(cname)
                                        if e_idx != -1:
                                            undo_entry["old_err_attrs"][e_idx] = cur_err_feat.attribute(e_idx)
                                if not err_layer.isEditable():
                                    err_layer.startEditing()
                                err_layer.beginEditCommand("Move Point")
                                try:
                                    if err_layer.isSpatial():
                                        err_layer.changeGeometry(err_fid_int, new_geom)
                                    _set_coord_attrs(err_layer, err_fid_int)
                                finally:
                                    err_layer.endEditCommand()
                            except Exception:
                                pass

                    prev_pop = bool(tbl.property("is_populating"))
                    was_tbl_sort = tbl.isSortingEnabled() if hasattr(tbl, "isSortingEnabled") else False
                    if was_tbl_sort:
                        tbl.setSortingEnabled(False)
                    tbl.setProperty("is_populating", True)
                    try:
                        for c_idx in range(1, tbl.columnCount()):
                            h_it = tbl.horizontalHeaderItem(c_idx)
                            c_low = h_it.text().strip().lower() if h_it else ""
                            cell = tbl.item(row_i, c_idx)
                            if cell is None:
                                continue
                            if c_low in ("sf_longitude", "longitude", "longitud", "x_geometry"):
                                undo_entry["old_cell_texts"].append((c_idx, cell.text()))
                                cell.setText(new_lon_str)
                                self._style_table_cell(cell, "modified")
                            elif c_low in ("sf_latitude", "latitude", "latitud", "y_geometry"):
                                undo_entry["old_cell_texts"].append((c_idx, cell.text()))
                                cell.setText(new_lat_str)
                                self._style_table_cell(cell, "modified")

                        if tbl is getattr(self, "_recenter_table", None):
                            if not hasattr(self, "_recenter_moved_coords"):
                                self._recenter_moved_coords = {}
                            fid_k = int(feat.id())
                            if fid_k in self._recenter_moved_coords:
                                undo_entry["had_recenter_entry"] = True
                                undo_entry["recenter_prev_entry"] = self._recenter_moved_coords[fid_k]
                            u_item = tbl.item(row_i, 2)
                            u_str = u_item.text().strip() if u_item is not None else ""
                            self._recenter_moved_coords[fid_k] = (u_str, new_lon_str, new_lat_str)
                            self._mark_recenter_row_state(row_i, "Moved")
                    finally:
                        tbl.setProperty("is_populating", prev_pop)
                        if was_tbl_sort:
                            tbl.setSortingEnabled(True)
        finally:
            self._suppress_dirty_ui_refresh = prev_suppress

        if not hasattr(self, "_move_point_undo_stack"):
            self._move_point_undo_stack = []
        self._move_point_undo_stack.append(undo_entry)
        self._sync_preview_undo_btn()

        # 3. Refresh ONLY the embedded Map View (preserving current extent so view doesn't jump)
        updated_feat = source_layer.getFeature(feat.id())
        if updated_feat and updated_feat.isValid():
            self._preview_last_target = (source_layer, updated_feat)
            if self._preview_rb_selected is not None:
                self._preview_rb_selected.reset(QgsWkbTypes.PointGeometry)
                self._preview_rb_selected.addPoint(QgsPointXY(map_pt.x(), map_pt.y()))
            if self._preview_rb_ring is not None:
                self._preview_rb_ring.reset(QgsWkbTypes.PointGeometry)
                self._preview_rb_ring.addPoint(QgsPointXY(map_pt.x(), map_pt.y()))
        canvas.refresh()

        if hasattr(self, "_lbl_preview_footer") and is_valid_qobject(self._lbl_preview_footer):
            self._lbl_preview_footer.setText(
                f"FID #{feat.id()} • ({new_lon_str}, {new_lat_str}) • Moved (Ctrl+Z to undo, Ctrl+S to save)"
            )
        if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(
                f"Moved FID #{feat.id()} to ({new_lon_str}, {new_lat_str}) (Ctrl+Z to undo, Ctrl+S to save)"
            )
        self._mark_unsaved_table_edit()

    def _sync_preview_undo_btn(self) -> None:
        """Update the Map View Undo button label and enabled state."""
        btn = getattr(self, "_btn_preview_undo_move", None)
        if btn is None or not is_valid_qobject(btn):
            return
        cnt = len(getattr(self, "_move_point_undo_stack", []) or [])
        btn.setEnabled(cnt > 0)
        btn.setText(f"Undo ({cnt})" if cnt > 0 else "Undo")

    def _clear_move_point_undo_stack(self) -> None:
        """Clear the Move Point undo history (called after Save or Discard)."""
        if hasattr(self, "_move_point_undo_stack") and isinstance(self._move_point_undo_stack, list):
            self._move_point_undo_stack.clear()
        self._sync_preview_undo_btn()

    def _is_host_window_active(self) -> bool:
        """Return True if either the standalone dialog or the docked widget/QGIS main window is active."""
        if getattr(self, "_is_docked", False):
            dock = getattr(self, "_dock_widget", None)
            if dock is not None and is_valid_qobject(dock):
                if dock.isActiveWindow() or dock.isVisible():
                    return True
            return False
        return bool(self.isActiveWindow())

    def _on_shortcut_escape_move_point(self) -> None:
        """Exit Move Point mode on Esc in both Window and Dock modes."""
        btn_move = getattr(self, "_btn_preview_move_point", None)
        if btn_move is not None and is_valid_qobject(btn_move) and btn_move.isChecked():
            btn_move.setChecked(False)

    def _on_shortcut_undo_move(self) -> None:
        """Handle Ctrl+Z to undo the last point move (skipped if typing in an input widget)."""
        if not is_valid_qobject(self) or not self._is_host_window_active():
            return
        focus_w = QApplication.focusWidget()
        if isinstance(focus_w, (QLineEdit, QTextEdit)):
            return
        if getattr(self, "_move_point_undo_stack", None):
            self._on_preview_undo_move()

    def _on_preview_undo_move(self) -> None:
        """Undo the most recent Move Point action (restores geometry, lon/lat attributes, and table cells)."""
        if not is_valid_qobject(self):
            return
        stack = getattr(self, "_move_point_undo_stack", None)
        if not stack:
            self._sync_preview_undo_btn()
            return

        entry = stack.pop()
        self._sync_preview_undo_btn()

        source_layer = entry.get("source_layer")
        fid_int = entry.get("fid")
        old_geom = entry.get("old_geom")
        old_src_attrs = entry.get("old_src_attrs") or {}

        if not source_layer or not is_valid_qobject(source_layer) or not source_layer.isValid() or fid_int is None:
            return

        prev_suppress = getattr(self, "_suppress_dirty_ui_refresh", False)
        self._suppress_dirty_ui_refresh = True
        try:
            # 1. Restore primary Building Points layer geometry & lon/lat attributes
            if not source_layer.isEditable():
                source_layer.startEditing()
            source_layer.beginEditCommand("Undo Move Point")
            try:
                if old_geom is not None and not old_geom.isEmpty():
                    source_layer.changeGeometry(fid_int, old_geom)
                for c_idx, old_val in old_src_attrs.items():
                    source_layer.changeAttributeValue(fid_int, c_idx, old_val)
            finally:
                source_layer.endEditCommand()

            # 2. Restore validation error_layer if applicable
            err_layer = entry.get("err_layer")
            err_fid = entry.get("err_fid")
            old_err_geom = entry.get("old_err_geom")
            old_err_attrs = entry.get("old_err_attrs") or {}
            if err_layer and is_valid_qobject(err_layer) and err_layer.isValid() and err_fid is not None:
                try:
                    if not err_layer.isEditable():
                        err_layer.startEditing()
                    err_layer.beginEditCommand("Undo Move Point")
                    try:
                        if err_layer.isSpatial() and old_err_geom is not None and not old_err_geom.isEmpty():
                            err_layer.changeGeometry(err_fid, old_err_geom)
                        for e_idx, old_val in old_err_attrs.items():
                            err_layer.changeAttributeValue(err_fid, e_idx, old_val)
                    finally:
                        err_layer.endEditCommand()
                except Exception:
                    pass

            # 3. Restore table cells — re-locate row by FID in case table was sorted after moving
            tbl = entry.get("table")
            row_i = entry.get("row_i", -1)
            old_cell_texts = entry.get("old_cell_texts") or []
            if tbl is not None and is_valid_qobject(tbl):
                is_recenter_tbl = tbl is getattr(self, "_recenter_table", None)
                resolved_row = -1
                if 0 <= row_i < tbl.rowCount():
                    _it0 = tbl.item(row_i, 0)
                    _rfid = _it0.data(Qt.UserRole + 1) if (is_recenter_tbl and _it0) else (_it0.data(Qt.UserRole) if _it0 else None)
                    if _rfid is not None and str(_rfid).strip().lstrip("-").isdigit() and int(str(_rfid).strip()) == int(fid_int):
                        resolved_row = row_i
                if resolved_row == -1:
                    for _r in range(tbl.rowCount()):
                        _it0 = tbl.item(_r, 0)
                        if _it0 is None:
                            continue
                        _rfid = _it0.data(Qt.UserRole + 1) if is_recenter_tbl else _it0.data(Qt.UserRole)
                        if _rfid is not None and str(_rfid).strip().lstrip("-").isdigit() and int(str(_rfid).strip()) == int(fid_int):
                            resolved_row = _r
                            break
                if resolved_row != -1:
                    prev_pop = bool(tbl.property("is_populating"))
                    was_tbl_sort = tbl.isSortingEnabled() if hasattr(tbl, "isSortingEnabled") else False
                    if was_tbl_sort:
                        tbl.setSortingEnabled(False)
                    tbl.setProperty("is_populating", True)
                    try:
                        for c_idx, old_txt in old_cell_texts:
                            cell = tbl.item(resolved_row, c_idx)
                            if cell is not None:
                                cell.setText(old_txt)
                    finally:
                        tbl.setProperty("is_populating", prev_pop)
                        if was_tbl_sort:
                            tbl.setSortingEnabled(True)

                    if is_recenter_tbl and hasattr(self, "_recenter_moved_coords"):
                        if entry.get("had_recenter_entry"):
                            self._recenter_moved_coords[fid_int] = entry.get("recenter_prev_entry")
                        else:
                            self._recenter_moved_coords.pop(fid_int, None)
                            self._mark_recenter_row_state(resolved_row, "Pending")
        finally:
            self._suppress_dirty_ui_refresh = prev_suppress

        # 4. Update Map View rubber bands & refresh canvas in-place (preserves extent)
        canvas = getattr(self, "_preview_canvas", None)
        restored_feat = source_layer.getFeature(fid_int)
        if restored_feat and restored_feat.isValid():
            self._preview_last_target = (source_layer, restored_feat)
            if canvas is not None and is_valid_qobject(canvas) and old_geom is not None and not old_geom.isEmpty():
                proj = self.project if self.project else QgsProject.instance()
                tctx = proj.transformContext() if proj else QgsProject.instance().transformContext()
                dest_crs = canvas.mapSettings().destinationCrs()
                src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
                g_disp = QgsGeometry(old_geom)
                if dest_crs and dest_crs.isValid() and src_crs != dest_crs:
                    try:
                        g_disp.transform(QgsCoordinateTransform(src_crs, dest_crs, tctx))
                    except Exception:
                        pass
                pt_disp = g_disp.centroid().asPoint() if g_disp.type() != QgsWkbTypes.PointGeometry else g_disp.asPoint()
                if self._preview_rb_selected is not None and is_valid_qobject(self._preview_rb_selected):
                    self._preview_rb_selected.reset(QgsWkbTypes.PointGeometry)
                    self._preview_rb_selected.addPoint(pt_disp)
                if self._preview_rb_ring is not None and is_valid_qobject(self._preview_rb_ring):
                    self._preview_rb_ring.reset(QgsWkbTypes.PointGeometry)
                    self._preview_rb_ring.addPoint(pt_disp)
        if canvas is not None and is_valid_qobject(canvas):
            canvas.refresh()

        if hasattr(self, "_lbl_preview_footer") and is_valid_qobject(self._lbl_preview_footer):
            self._lbl_preview_footer.setText(f"Undid move for FID #{fid_int}")
        if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(f"Undid last move for FID #{fid_int}.")
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    def _zoom_main_canvas_to_feature(self, source_layer: QgsVectorLayer, feat: QgsFeature) -> None:
        """Zoom the main QGIS map canvas to the exact same ~45m buffered extent used by Map View."""
        if not self.iface or not self.iface.mapCanvas() or not feat or not feat.isValid():
            return
        geom = feat.geometry()
        if not geom or geom.isEmpty():
            return
        canvas = self.iface.mapCanvas()
        proj = self.project if self.project else QgsProject.instance()
        dest_crs = canvas.mapSettings().destinationCrs()
        if not dest_crs or not dest_crs.isValid():
            dest_crs = source_layer.crs()
        src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        g_disp = QgsGeometry(geom)
        if src_crs != dest_crs and dest_crs.isValid():
            try:
                xform = QgsCoordinateTransform(src_crs, dest_crs, proj.transformContext() if proj else QgsProject.instance().transformContext())
                g_disp.transform(xform)
            except Exception:
                pass
        disp_bb = g_disp.boundingBox()
        pad = 0.00045 if (dest_crs and dest_crs.isGeographic()) else 45.0
        if disp_bb.width() < pad * 2 or disp_bb.height() < pad * 2:
            cx, cy = disp_bb.center().x(), disp_bb.center().y()
            zoom_rect = QgsRectangle(cx - pad, cy - pad, cx + pad, cy + pad)
        else:
            zoom_rect = disp_bb.buffered(max(disp_bb.width(), disp_bb.height()) * 0.25)
        canvas.setExtent(zoom_rect)
        canvas.refresh()

    def _get_active_table_context(self) -> Tuple[Optional[QgsVectorLayer], Optional[QTableWidget], str]:
        """Return (error_layer, active_table, page_kind) for the currently visible workspace page."""
        idx = self.main_stack.currentIndex() if hasattr(self, "main_stack") else 0
        if idx == 3:
            tbl = getattr(self, "_recenter_table", None)
            return (None, tbl if is_valid_qobject(tbl) else None, "recenter")
        if idx == 2:
            tbl = getattr(self, "_deleted_table", None)
            return (None, tbl if is_valid_qobject(tbl) else None, "deleted")
        if idx == 0 and hasattr(self, "results_tab_widget"):
            cur_widget = self.results_tab_widget.currentWidget()
            if cur_widget is not None:
                active_page = cur_widget
                stacked = cur_widget.findChild(QStackedWidget, "stackedCategoryTables")
                if stacked is not None and stacked.currentWidget() is not None:
                    active_page = stacked.currentWidget()
                val_id = active_page.property("val_id") or cur_widget.property("val_id")
                tbl = active_page.findChild(QTableWidget)
                err_layer = None
                if val_id and hasattr(self, "_result_layers") and isinstance(self._result_layers, dict):
                    info = self._result_layers.get(val_id)
                    if isinstance(info, dict):
                        err_layer = info.get("layer")
                return (err_layer, tbl if is_valid_qobject(tbl) else None, "results")
        return (None, None, "")

    def _pick_preview_feature_at(self, map_pt: Any) -> bool:
        """
        Instantly pick the nearest Building Point within 14 px of *map_pt* on the Map View:
        - Updates highlight rubber bands in-place (zero canvas redraw / zero zoom jump).
        - Selects and scrolls to the matching row in the active table (Results / Deleted / Recenter).
        Returns True if a point was found and selected.
        """
        if not is_valid_qobject(self) or map_pt is None:
            return False
        canvas = getattr(self, "_preview_canvas", None)
        if canvas is None or not is_valid_qobject(canvas):
            return False

        source_layer = (
            self._get_or_load_main_building_layer(silent=True)
            if hasattr(self, "_get_or_load_main_building_layer")
            else None
        )
        if not source_layer or not is_valid_qobject(source_layer) or not source_layer.isValid() or not source_layer.isSpatial():
            if (
                self._preview_last_target
                and self._preview_last_target[0]
                and is_valid_qobject(self._preview_last_target[0])
                and self._preview_last_target[0].isValid()
            ):
                source_layer = self._preview_last_target[0]
            else:
                return False

        proj = self.project if self.project else QgsProject.instance()
        tctx = proj.transformContext() if proj else QgsProject.instance().transformContext()
        dest_crs = canvas.mapSettings().destinationCrs()
        src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        tol_dest = max(canvas.mapUnitsPerPixel() * 14.0, 1e-9)

        rect_dest = QgsRectangle(
            map_pt.x() - tol_dest,
            map_pt.y() - tol_dest,
            map_pt.x() + tol_dest,
            map_pt.y() + tol_dest,
        )
        search_rect = rect_dest
        xform_to_dest = None
        if dest_crs and dest_crs.isValid() and src_crs != dest_crs:
            try:
                xform_to_src = QgsCoordinateTransform(dest_crs, src_crs, tctx)
                search_rect = xform_to_src.transformBoundingBox(rect_dest)
                xform_to_dest = QgsCoordinateTransform(src_crs, dest_crs, tctx)
            except Exception:
                return False

        best_feat = None
        best_pt_dest = None
        best_dist_sq = tol_dest * tol_dest
        try:
            req = QgsFeatureRequest().setFilterRect(search_rect)
            for cand in source_layer.getFeatures(req):
                cg = cand.geometry()
                if not cg or cg.isEmpty():
                    continue
                cg_dest = QgsGeometry(cg)
                if xform_to_dest is not None:
                    cg_dest.transform(xform_to_dest)
                cpt = cg_dest.centroid().asPoint() if cg_dest.type() != QgsWkbTypes.PointGeometry else cg_dest.asPoint()
                d_sq = (cpt.x() - map_pt.x()) ** 2 + (cpt.y() - map_pt.y()) ** 2
                if d_sq <= best_dist_sq:
                    best_dist_sq = d_sq
                    best_feat = QgsFeature(cand)
                    best_pt_dest = cpt
        except Exception:
            return False

        if best_feat is None or best_pt_dest is None:
            return False

        fid_int = int(best_feat.id())
        uuid_str = ""
        try:
            f_map = {f.name().lower(): f.name() for f in source_layer.fields()}
            for key in ("map_uuid", "sf_map_uuid", "uuid"):
                if key in f_map:
                    v = best_feat[f_map[key]]
                    if v is not None and v != NULL and str(v).strip():
                        uuid_str = str(v).strip()
                        break
        except Exception:
            pass

        # 1. Update Map View target & rubber bands in-place (instant, no canvas re-render)
        self._preview_last_target = (source_layer, best_feat)
        self._preview_has_focused_feature = True
        if self._preview_rb_selected is not None and is_valid_qobject(self._preview_rb_selected):
            self._preview_rb_selected.reset(QgsWkbTypes.PointGeometry)
            self._preview_rb_selected.addPoint(best_pt_dest)
        if self._preview_rb_ring is not None and is_valid_qobject(self._preview_rb_ring):
            self._preview_rb_ring.reset(QgsWkbTypes.PointGeometry)
            self._preview_rb_ring.addPoint(best_pt_dest)

        # 2. Match & select the corresponding row in the active table (fast in-memory scan)
        err_layer, active_table, page_kind = self._get_active_table_context()
        matched_row = -1
        if active_table is not None and is_valid_qobject(active_table):
            for r in range(active_table.rowCount()):
                item0 = active_table.item(r, 0)
                if item0 is None:
                    continue
                if page_kind == "recenter":
                    r_fid = item0.data(Qt.UserRole + 1)
                    if r_fid is not None:
                        try:
                            if int(r_fid) == fid_int:
                                matched_row = r
                                break
                        except (ValueError, TypeError):
                            pass
                    if uuid_str:
                        u_it = active_table.item(r, 2)
                        if u_it is not None and u_it.text().strip() == uuid_str:
                            matched_row = r
                            break
                else:
                    r_fid = item0.data(Qt.UserRole)
                    if r_fid is not None:
                        try:
                            if int(r_fid) == fid_int:
                                matched_row = r
                                break
                        except (ValueError, TypeError):
                            pass
                    if uuid_str:
                        r_uuid = item0.data(Qt.UserRole + 1)
                        if r_uuid is not None and str(r_uuid).strip() == uuid_str:
                            matched_row = r
                            break

            if matched_row != -1:
                if active_table.isRowHidden(matched_row):
                    active_table.setRowHidden(matched_row, False)
                prev_block = active_table.blockSignals(True)
                try:
                    active_table.selectRow(matched_row)
                    it_scroll = active_table.item(matched_row, 0)
                    if it_scroll is not None:
                        active_table.scrollToItem(it_scroll, QAbstractItemView.EnsureVisible)
                finally:
                    active_table.blockSignals(prev_block)
                self._preview_last_row_ctx = (err_layer, active_table, matched_row)
                if page_kind == "recenter":
                    self._recenter_current_fid = fid_int
            else:
                self._preview_last_row_ctx = None
        else:
            self._preview_last_row_ctx = None

        # 3. Update status labels
        in_list_note = (
            f"row #{matched_row + 1} selected"
            if matched_row != -1
            else "not in current list"
        )
        btn_move = getattr(self, "_btn_preview_move_point", None)
        move_active = bool(btn_move is not None and is_valid_qobject(btn_move) and btn_move.isChecked())
        hint = "Left-click to move, Right-click another point to switch" if move_active else "Press Ctrl+M or click Move Point to relocate"
        if hasattr(self, "_lbl_preview_footer") and is_valid_qobject(self._lbl_preview_footer):
            self._lbl_preview_footer.setText(f"Selected FID #{fid_int} ({in_list_note})")
        if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(f"Selected FID #{fid_int} ({in_list_note}) — {hint}")
        return True

    def _hide_preview_snap_bubble(self) -> None:
        """Clear the 12px snap ring and hide the floating point attribute bubble."""
        self._preview_last_snap_key = None
        try:
            if hasattr(self, "_preview_rb_snap") and self._preview_rb_snap is not None and is_valid_qobject(self._preview_rb_snap):
                self._preview_rb_snap.reset(QgsWkbTypes.PointGeometry)
            if hasattr(self, "_preview_bubble") and self._preview_bubble is not None and is_valid_qobject(self._preview_bubble):
                self._preview_bubble.hide()
        except Exception:
            pass

    def _process_preview_hover_snap(self) -> None:
        """Snap to the nearest Building Point within 12 px of the cursor and display the floating attribute bubble."""
        if not is_valid_qobject(self) or not hasattr(self, "_preview_panel") or not self._preview_panel.isVisible():
            self._hide_preview_snap_bubble()
            return
        canvas = getattr(self, "_preview_canvas", None)
        map_pt = getattr(self, "_preview_hover_pt", None)
        if canvas is None or not is_valid_qobject(canvas) or map_pt is None:
            self._hide_preview_snap_bubble()
            return

        source_layer = self._resolve_preview_inspect_layer()
        if not source_layer or not source_layer.isValid() or not source_layer.isSpatial():
            self._hide_preview_snap_bubble()
            return

        proj = self.project if self.project else QgsProject.instance()
        dest_crs = canvas.mapSettings().destinationCrs()
        src_crs = source_layer.crs() if source_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        tol_dest = max(canvas.mapUnitsPerPixel() * 12.0, 1e-9)
        is_poly_layer = source_layer.geometryType() == QgsWkbTypes.PolygonGeometry

        # Build 12 px search rectangle in source_layer CRS
        rect_dest = QgsRectangle(
            map_pt.x() - tol_dest,
            map_pt.y() - tol_dest,
            map_pt.x() + tol_dest,
            map_pt.y() + tol_dest,
        )
        search_rect = rect_dest
        xform_to_dest = None
        if dest_crs and dest_crs.isValid() and src_crs != dest_crs:
            try:
                tctx = proj.transformContext() if proj else QgsProject.instance().transformContext()
                xform_to_src = QgsCoordinateTransform(dest_crs, src_crs, tctx)
                search_rect = xform_to_src.transformBoundingBox(rect_dest)
                xform_to_dest = QgsCoordinateTransform(src_crs, dest_crs, tctx)
            except Exception:
                self._hide_preview_snap_bubble()
                return

        # Find nearest point within 12 px (geometry-only scan — zero attribute deserialization!)
        best_fid = None
        best_geom_dest = None
        best_dist_sq = tol_dest * tol_dest
        cursor_geom_dest = QgsGeometry.fromPointXY(map_pt)
        try:
            req = QgsFeatureRequest().setFilterRect(search_rect).setSubsetOfAttributes([])
            for cand in source_layer.getFeatures(req):
                cg = cand.geometry()
                if not cg or cg.isEmpty():
                    continue
                cg_dest = QgsGeometry(cg)
                if xform_to_dest is not None:
                    cg_dest.transform(xform_to_dest)
                if is_poly_layer:
                    if cg_dest.contains(cursor_geom_dest) or cg_dest.intersects(cursor_geom_dest):
                        best_fid = cand.id()
                        best_geom_dest = cursor_geom_dest
                        break
                else:
                    cpt = cg_dest.centroid().asPoint() if cg_dest.type() != QgsWkbTypes.PointGeometry else cg_dest.asPoint()
                    d_sq = (cpt.x() - map_pt.x()) ** 2 + (cpt.y() - map_pt.y()) ** 2
                    if d_sq <= best_dist_sq:
                        best_dist_sq = d_sq
                        best_fid = cand.id()
                        best_geom_dest = cg_dest
        except Exception:
            self._hide_preview_snap_bubble()
            return

        if best_fid is None or best_geom_dest is None:
            self._hide_preview_snap_bubble()
            return

        # Only update snap ring & fetch attributes when snapped feature actually changes (zero lag!)
        snap_key = (source_layer.id(), best_fid)
        if snap_key != self._preview_last_snap_key:
            if self._preview_rb_snap is not None and is_valid_qobject(self._preview_rb_snap):
                self._preview_rb_snap.reset(QgsWkbTypes.PointGeometry)
                if not is_poly_layer:
                    self._preview_rb_snap.setToGeometry(best_geom_dest, None)

        if snap_key != self._preview_last_snap_key and self._preview_bubble_lbl is not None:
            best_feat = source_layer.getFeature(best_fid)
            if not best_feat or not best_feat.isValid():
                self._hide_preview_snap_bubble()
                return
            self._preview_last_snap_key = snap_key
            colors = self._get_theme_colors()
            f_map = {f.name().lower(): f.name() for f in source_layer.fields()}
            common_cols = [
                ("map_uuid", ("map_uuid", "sf_map_uuid", "ref_map_uuid", "mapid", "uuid")),
                ("en_code", ("en_code", "sf_en_code")),
                ("bsn_geoid", ("bsn_geoid", "sf_bsn_geoid", "ref_bsn_geoid")),
                ("ea_geocode", ("ea_geocode", "sf_ea_geocode", "ref_ea_geocode", "geocode")),
                ("region_code", ("region_code", "sf_region_code", "reg_code")),
                ("province_code", ("province_code", "sf_province_code", "prov_code")),
                ("city_mun_code", ("city_mun_code", "sf_city_mun_code", "mun_code")),
                ("barangay_code", ("barangay_code", "sf_barangay_code", "barangay__code", "bgy_code")),
                ("ean", ("ean", "sf_ean", "ea_code")),
                ("bsn", ("bsn", "sf_bsn", "bsn_code")),
                ("longitude", ("longitude", "sf_longitude", "ref_longitude")),
                ("latitude", ("latitude", "sf_latitude", "ref_latitude")),
                ("pos_longit", ("pos_longit", "sf_pos_longit")),
                ("pos_latitu", ("pos_latitu", "sf_pos_latitu")),
                ("remarks", ("remarks", "sf_remarks")),
                ("is_deleted", ("is_deleted", "sf_is_deleted")),
            ]

            def _esc(s: str) -> str:
                return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

            rows_html = [
                f"<tr><td style='color:{colors['text_secondary']}; padding:1px 8px 1px 0;'><b>FID</b></td>"
                f"<td style='color:{colors['title']}; font-weight:bold;'>#{best_feat.id()}</td></tr>"
            ]
            shown_real_cols = set()
            for label_key, aliases in common_cols:
                real_col = next((f_map[a] for a in aliases if a in f_map), None)
                if not real_col:
                    continue
                shown_real_cols.add(real_col)
                raw_v = best_feat[real_col]
                if raw_v is None or raw_v == NULL or str(raw_v).strip() == "":
                    val_html = f"<span style='color:{colors['text_muted']};'>NULL</span>"
                else:
                    val_s = str(raw_v).strip()
                    if label_key == "is_deleted" and val_s.lower() in ("true", "1", "t", "yes", "deleted"):
                        val_html = f"<span style='color:{colors['danger_text']}; font-weight:bold;'>true</span>"
                    else:
                        val_html = _esc(val_s)
                rows_html.append(
                    f"<tr><td style='color:{colors['text_secondary']}; padding:1px 8px 1px 0;'>{label_key}</td>"
                    f"<td style='color:{colors['text_primary']};'>{val_html}</td></tr>"
                )

            # If inspecting a custom/reference layer with few common columns, include up to 8 extra non-empty fields
            if len(shown_real_cols) < 3:
                extra_added = 0
                for fld in source_layer.fields():
                    fn = fld.name()
                    if fn in shown_real_cols or fn.lower() == "fid":
                        continue
                    raw_v = best_feat[fn]
                    if raw_v is None or raw_v == NULL or str(raw_v).strip() == "":
                        continue
                    rows_html.append(
                        f"<tr><td style='color:{colors['text_secondary']}; padding:1px 8px 1px 0;'>{_esc(fn)}</td>"
                        f"<td style='color:{colors['text_primary']};'>{_esc(str(raw_v).strip())}</td></tr>"
                    )
                    extra_added += 1
                    if extra_added >= 8:
                        break

            html = (
                f"<div style='font-weight:bold; color:{colors['title']}; margin-bottom:4px; "
                f"border-bottom:1px solid {colors['border']}; padding-bottom:3px;'>"
                f"{_esc(source_layer.name())}</div>"
                f"<table cellspacing='0' cellpadding='0'>{''.join(rows_html)}</table>"
            )
            self._preview_bubble_lbl.setText(html)
            self._preview_bubble.adjustSize()

        # Position floating bubble cleanly beside the snapped point on screen
        if self._preview_bubble is not None and is_valid_qobject(self._preview_bubble):
            try:
                spt = best_geom_dest.centroid().asPoint() if best_geom_dest.type() != QgsWkbTypes.PointGeometry else best_geom_dest.asPoint()
                pix = canvas.getCoordinateTransform().transform(spt)
                global_pt = canvas.mapToGlobal(QPoint(int(pix.x()), int(pix.y())))
                bx = global_pt.x() + 16
                by = global_pt.y() - self._preview_bubble.height() - 12
                screen = QApplication.screenAt(global_pt) or QApplication.primaryScreen()
                if screen:
                    sg = screen.availableGeometry()
                    if bx + self._preview_bubble.width() > sg.right():
                        bx = global_pt.x() - self._preview_bubble.width() - 16
                    if by < sg.top():
                        by = global_pt.y() + 18
                self._preview_bubble.move(bx, by)
                if not self._preview_bubble.isVisible():
                    self._preview_bubble.show()
            except Exception:
                pass

    def _cleanup_feature_preview(self) -> None:
        """Safely stop preview rendering and release rubber bands/tools before dialog destruction."""
        try:
            if hasattr(self, "_preview_timer") and self._preview_timer:
                self._preview_timer.stop()
            if hasattr(self, "_preview_hover_timer") and self._preview_hover_timer:
                self._preview_hover_timer.stop()
            self._hide_preview_snap_bubble()
            canvas = getattr(self, "_preview_canvas", None)
            scene = canvas.scene() if (canvas is not None and is_valid_qobject(canvas) and hasattr(canvas, "scene")) else None
            for rb_name in ("_preview_rb_selected", "_preview_rb_ring", "_preview_rb_nearby", "_preview_rb_snap"):
                rb = getattr(self, rb_name, None)
                if rb is not None and is_valid_qobject(rb):
                    rb.reset(QgsWkbTypes.PointGeometry)
                    if scene is not None:
                        try:
                            scene.removeItem(rb)
                        except Exception:
                            pass
                setattr(self, rb_name, None)
            if canvas is not None and is_valid_qobject(canvas):
                for tool_name in ("_preview_move_tool", "_preview_pan_tool"):
                    tool = getattr(self, tool_name, None)
                    if tool is not None:
                        try:
                            canvas.unsetMapTool(tool)
                        except Exception:
                            pass
                canvas.stopRendering()
                canvas.setRenderFlag(False)
                canvas.setLayers([])
            self._preview_last_target = None
        except Exception:
            pass

