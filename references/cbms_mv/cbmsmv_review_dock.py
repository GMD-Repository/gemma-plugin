# -*- coding: utf-8 -*-
"""
2027 CBMS Form 2 Map Validation (CBMS MV) - Review & Fix Navigation Dock
-------------------------------------------------------------------------
Compact, dockable review panel providing the Check & Update Navigation Pattern.
Allows stepping through flagged validation errors directly on the QGIS canvas,
synchronizing with the main Geotagged Building Points layer via map_uuid,
and launching QGIS's native Edit Feature Form for direct attribute editing.
"""

import os
from typing import Optional, List, Dict, Any

from qgis.core import (
    NULL,
    QgsProject,
    QgsVectorLayer,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsApplication,
    QgsField,
)
from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal, QVariant
from qgis.PyQt.QtGui import QFont, QColor, QIcon
from qgis.PyQt.QtWidgets import (
    QDockWidget,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QComboBox,
    QFrame,
    QMessageBox,
    QApplication,
    QSizePolicy,
    QTableWidget,
)

try:
    from qgis.PyQt import sip
except ImportError:
    try:
        import sip
    except ImportError:
        sip = None

try:
    from references.cbms_mv.cbms_mv_targets import resolve_target_columns
except ImportError:
    try:
        from cbms_mv_targets import resolve_target_columns
    except ImportError:
        resolve_target_columns = lambda v, f, c=None: []


def is_valid_qobject(obj) -> bool:
    """Safely check whether a Qt C++ wrapper object is still alive and not deleted."""
    if obj is None:
        return False
    if sip is not None:
        try:
            return not sip.isdeleted(obj)
        except (RuntimeError, TypeError, AttributeError):
            return False
    try:
        obj.objectName()
        return True
    except (RuntimeError, AttributeError):
        return False


class CbmsMvReviewDock(QDockWidget):
    """
    QGIS Dockable Review Panel for inspecting and fixing CBMS Map Validation errors.
    Provides a compact, clutter-free navigation controller that zooms/flashes features
    on the QGIS map canvas and opens the native QGIS Feature Form for editing.
    """

    dock_closed = pyqtSignal()

    def __init__(
        self,
        parent_dialog,
        val_id: str,
        check_name: str,
        error_layer: QgsVectorLayer,
        main_layer: Optional[QgsVectorLayer] = None,
        start_index: int = 0,
        target_fields: Optional[List[str]] = None,
    ):
        super().__init__(
            f"CBMS Review: {val_id}",
            parent_dialog.iface.mainWindow() if parent_dialog and parent_dialog.iface else None,
        )
        self.setObjectName(f"CbmsMvReviewDock_{val_id}")
        self.parent_dialog = parent_dialog
        self.iface = parent_dialog.iface if parent_dialog else None
        self.val_id = val_id
        self.check_name = check_name
        self.error_layer = error_layer
        self.main_layer = main_layer
        self.target_fields = target_fields
        self.current_index = 0
        self.error_features: List[Dict[str, Any]] = []

        # Theme detection: detect from parent_dialog or application palette
        if parent_dialog and hasattr(parent_dialog, "current_theme"):
            self.current_theme = parent_dialog.current_theme
        else:
            palette = self.palette()
            bg_color = palette.color(palette.Window)
            self.current_theme = "dark" if bg_color.lightness() < 128 else "light"

        self.setAllowedAreas(
            Qt.LeftDockWidgetArea
            | Qt.RightDockWidgetArea
            | Qt.BottomDockWidgetArea
            | Qt.TopDockWidgetArea
        )
        self.setFeatures(
            QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable
        )
        self.topLevelChanged.connect(self._on_top_level_changed)

        self._extract_error_features()
        self._init_ui()
        self._apply_styling()

        if self.error_features:
            self.jump_to_index(min(start_index, len(self.error_features) - 1))

    # -----------------------------------------------------------------------
    # Data Preparation
    # -----------------------------------------------------------------------
    def _extract_error_features(self):
        """Extract all features from the error layer into a navigable list."""
        self.error_features.clear()
        if not self.error_layer or not self.error_layer.isValid():
            return

        field_names_lower = {f.name().lower(): f.name() for f in self.error_layer.fields()}
        sf_fid_col = field_names_lower.get("sf_fid") or field_names_lower.get("fid")
        fid_col = sf_fid_col or field_names_lower.get("df_fid")
        uuid_col = (
            field_names_lower.get("sf_map_uuid")
            or field_names_lower.get("map_uuid")
            or field_names_lower.get("mapid")
            or field_names_lower.get("df_map_uuid")
            or field_names_lower.get("df_mapid")
            or field_names_lower.get("uuid")
        )

        def _is_empty(v):
            if v is None or v == NULL:
                return True
            s = str(v).strip()
            return not s or s.lower() in ("null", "none")

        for feat in self.error_layer.getFeatures():
            raw_sf_fid = feat[sf_fid_col] if sf_fid_col else None
            sf_fid_val = raw_sf_fid if (sf_fid_col and not _is_empty(raw_sf_fid)) else None
            raw_fid = feat[fid_col] if fid_col else None
            source_fid = raw_fid if (fid_col and not _is_empty(raw_fid)) else feat.id()
            uuid_val = feat[uuid_col] if uuid_col else None
            uuid_str = str(uuid_val).strip() if uuid_val is not None else ""
            self.error_features.append({
                "fid": source_fid,
                "sf_fid": sf_fid_val,
                "error_fid": feat.id(),
                "map_uuid": uuid_str,
                "feature": feat,
            })

    @property
    def is_dark(self) -> bool:
        """Return True if running in dark mode/theme."""
        return getattr(self, "current_theme", "light") == "dark"

    def _get_theme_colors(self) -> Dict[str, str]:
        """Return semantic color palette adapted for light or dark mode."""
        if self.is_dark:
            return {
                "dock_bg": "#202124",
                "card_bg": "#292A2D",
                "surface_elevated": "#35363A",
                "surface_hover": "#3C4043",
                "border": "#484F58",
                "border_focus": "#58A6FF",
                "text_primary": "#E8EAED",
                "text_secondary": "#9AA0A6",
                "title": "#8AB4F8",
                "accent": "#1A73E8",
                "accent_hover": "#1765CC",
                "accent_pressed": "#1557B0",
                "accent_light": "#1C355E",
                "accent_light_text": "#8AB4F8",
                "danger_bg": "#3D1F1F",
                "danger_text": "#FC8181",
                "danger_border": "#6E2B2B",
                "danger_hover": "#502828",
                "danger_active_bg": "#4E2323",
                "danger_active_text": "#FEB2B2",
                "success_bg": "#133A1E",
                "success_text": "#3FB950",
                "success_border": "#236E35",
                "success_hover": "#1B4D28",
                "disabled_bg": "#2D3139",
                "disabled_text": "#5F6368",
                "disabled_border": "#3C4043",
                "btn_return_bg": "#4A5568",
                "btn_return_hover": "#2D3748",
                "target_badge_bg": "#1A365D",
                "target_badge_text": "#90CDF4",
                "target_badge_border": "#2B6CB0",
            }
        else:
            return {
                "dock_bg": "#F8F9FA",
                "card_bg": "#FFFFFF",
                "surface_elevated": "#EDF2F7",
                "surface_hover": "#E2E8F0",
                "border": "#E2E8F0",
                "border_focus": "#3182CE",
                "text_primary": "#2D3748",
                "text_secondary": "#718096",
                "title": "#1A365D",
                "accent": "#2B6CB0",
                "accent_hover": "#2C5282",
                "accent_pressed": "#1A365D",
                "accent_light": "#EBF8FF",
                "accent_light_text": "#2B6CB0",
                "danger_bg": "#FFF5F5",
                "danger_text": "#C53030",
                "danger_border": "#FEB2B2",
                "danger_hover": "#FED7D7",
                "danger_active_bg": "#FED7D7",
                "danger_active_text": "#9B2C2C",
                "success_bg": "#27AE60",
                "success_text": "#FFFFFF",
                "success_border": "#27AE60",
                "success_hover": "#219653",
                "disabled_bg": "#F7FAFC",
                "disabled_text": "#A0AEC0",
                "disabled_border": "#E2E8F0",
                "btn_return_bg": "#718096",
                "btn_return_hover": "#4A5568",
                "target_badge_bg": "#EBF8FF",
                "target_badge_text": "#2B6CB0",
                "target_badge_border": "#BEE3F8",
            }

    # -----------------------------------------------------------------------
    # UI Layout Construction
    # -----------------------------------------------------------------------
    def _init_ui(self):
        """Assemble the compact navigation panel with native QGIS Feature Form launcher."""
        colors = self._get_theme_colors()

        main_widget = QWidget(self)
        layout = QVBoxLayout(main_widget)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # 1. Header Card: Rule Title & Check Information
        header_frame = QFrame()
        header_frame.setObjectName("dockHeaderFrame")
        header_layout = QVBoxLayout(header_frame)
        header_layout.setContentsMargins(8, 6, 8, 6)
        header_layout.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)

        crit_icon = QgsApplication.getThemeIcon("mIconCritical.svg")
        if not crit_icon.isNull():
            lbl_icon = QLabel()
            lbl_icon.setPixmap(crit_icon.pixmap(14, 14))
            title_row.addWidget(lbl_icon)

        lbl_rule_id = QLabel(self.val_id)
        lbl_rule_id.setStyleSheet(f"font-size: 11.5px; font-weight: bold; color: {colors['danger_text']};")
        lbl_rule_id.setFont(QFont("Consolas", 9, QFont.Bold))
        title_row.addWidget(lbl_rule_id)
        title_row.addStretch(1)
        header_layout.addLayout(title_row)

        lbl_check_name = QLabel(self.check_name)
        lbl_check_name.setWordWrap(True)
        lbl_check_name.setStyleSheet(f"font-size: 10.5px; color: {colors['text_secondary']};")

        header_layout.addWidget(lbl_check_name)
        layout.addWidget(header_frame)

        # 2. Navigation Bar: [ Prev ]  ( 3 of 12 )  [ Next ]
        nav_frame = QFrame()
        nav_frame.setObjectName("dockNavFrame")
        nav_layout = QVBoxLayout(nav_frame)
        nav_layout.setContentsMargins(8, 8, 8, 8)
        nav_layout.setSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.btn_prev = QPushButton("Previous")
        prev_ic = QgsApplication.getThemeIcon("mActionPrevious.svg")
        if not prev_ic.isNull():
            self.btn_prev.setIcon(prev_ic)
        self.btn_prev.setObjectName("btnNavPrev")
        self.btn_prev.setToolTip("Navigate to previous error feature")
        self.btn_prev.clicked.connect(self._on_prev)

        self.lbl_counter = QLabel("0 of 0")
        self.lbl_counter.setAlignment(Qt.AlignCenter)
        self.lbl_counter.setStyleSheet(f"font-weight: bold; font-size: 11.5px; color: {colors['title']};")

        self.btn_next = QPushButton("Next")
        next_ic = QgsApplication.getThemeIcon("mActionNext.svg")
        if not next_ic.isNull():
            self.btn_next.setIcon(next_ic)
        self.btn_next.setObjectName("btnNavNext")
        self.btn_next.setToolTip("Navigate to next error feature")
        self.btn_next.clicked.connect(self._on_next)

        btn_row.addWidget(self.btn_prev)
        btn_row.addWidget(self.lbl_counter, stretch=1)
        btn_row.addWidget(self.btn_next)
        nav_layout.addLayout(btn_row)

        # Feature Dropdown Quick Jump
        combo_row = QHBoxLayout()
        combo_row.setSpacing(6)
        lbl_jump = QLabel("Jump:")
        lbl_jump.setStyleSheet(f"font-size: 10.5px; color: {colors['text_secondary']};")
        self.feature_combo = QComboBox()
        self.feature_combo.setObjectName("featureCombo")

        self.feature_combo.blockSignals(True)
        for idx, item in enumerate(self.error_features):
            uuid_or_fid = item["map_uuid"] if item["map_uuid"] else f"FID #{item['fid']}"
            display = f"#{idx+1}: {uuid_or_fid}"
            self.feature_combo.addItem(display, idx)
        self.feature_combo.blockSignals(False)

        combo_row.addWidget(lbl_jump)
        combo_row.addWidget(self.feature_combo, stretch=1)
        nav_layout.addLayout(combo_row)

        # Active Feature Info
        self.lbl_feat_info = QLabel("Target: —")
        self.lbl_feat_info.setStyleSheet(
            f"font-size: 10px; color: {colors['text_primary']}; padding: 3px 6px; background-color: {colors['surface_elevated']}; border-radius: 3px;"
        )
        self.lbl_feat_info.setFont(QFont("Consolas", 9))
        self.lbl_feat_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        nav_layout.addWidget(self.lbl_feat_info)

        # Target Columns Guidance Card
        self.lbl_target_hints = QLabel("")
        self.lbl_target_hints.setWordWrap(True)
        self.lbl_target_hints.setStyleSheet(
            f"font-size: 10px; color: {colors['target_badge_text']}; "
            f"padding: 4px 6px; background-color: {colors['target_badge_bg']}; "
            f"border: 1px solid {colors['target_badge_border']}; border-radius: 4px;"
        )
        self.lbl_target_hints.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_target_hints.setVisible(False)
        nav_layout.addWidget(self.lbl_target_hints)

        layout.addWidget(nav_frame)

        # 3. Actions Frame: [ Edit ] [ Save ] [ Return ]
        action_frame = QFrame()
        action_frame.setObjectName("dockActionFrame")
        action_layout = QHBoxLayout(action_frame)
        action_layout.setContentsMargins(6, 6, 6, 6)
        action_layout.setSpacing(6)

        # Edit Feature Form Button
        self.btn_edit_form = QPushButton("Edit")
        edit_ic = QgsApplication.getThemeIcon("mActionToggleEditing.svg")
        if not edit_ic.isNull():
            self.btn_edit_form.setIcon(edit_ic)
        self.btn_edit_form.setObjectName("btnEditForm")
        self.btn_edit_form.setToolTip("Open QGIS native Edit Feature Form for this building point")
        self.btn_edit_form.clicked.connect(self._on_open_feature_form)

        # Delete Feature Button (sets status to 'deleted')
        self.btn_delete_feat = QPushButton("Delete")
        del_ic = QgsApplication.getThemeIcon("mActionDeleteSelected.svg")
        if not del_ic.isNull():
            self.btn_delete_feat.setIcon(del_ic)
        self.btn_delete_feat.setObjectName("btnDeleteFeat")
        self.btn_delete_feat.setToolTip("Mark this building point as 'deleted' in status column")
        self.btn_delete_feat.clicked.connect(self._on_delete_feature)

        # Contextual Discard Layer Changes Button (hidden when clean, shown beside Save when dirty)
        self.btn_discard_layer = QPushButton("Discard")
        disc_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not disc_ic.isNull():
            self.btn_discard_layer.setIcon(disc_ic)
        self.btn_discard_layer.setObjectName("btnDiscardLayer")
        self.btn_discard_layer.setToolTip("Discard all unsaved edits and restore records to their last saved state")
        self.btn_discard_layer.setVisible(False)
        self.btn_discard_layer.setEnabled(False)
        self.btn_discard_layer.clicked.connect(self._on_discard_layer_changes)

        # Save Layer Changes Button
        self.btn_save_layer = QPushButton("Save")
        save_ic = QgsApplication.getThemeIcon("mActionSaveEdits.svg")
        if not save_ic.isNull():
            self.btn_save_layer.setIcon(save_ic)
        self.btn_save_layer.setObjectName("btnSaveLayer")
        self.btn_save_layer.setToolTip("No unsaved changes to save")
        self.btn_save_layer.setEnabled(False)
        self.btn_save_layer.clicked.connect(self._on_save_layer_changes)

        # Return Button
        self.btn_return = QPushButton("Return")
        ret_ic = QgsApplication.getThemeIcon("mActionCancel.svg")
        if not ret_ic.isNull():
            self.btn_return.setIcon(ret_ic)
        self.btn_return.setObjectName("btnReturn")
        self.btn_return.setToolTip("Close review dock and return to validation results")
        self.btn_return.clicked.connect(self.close)

        action_layout.addWidget(self.btn_edit_form)
        action_layout.addWidget(self.btn_delete_feat)
        action_layout.addWidget(self.btn_discard_layer)
        action_layout.addWidget(self.btn_save_layer)
        action_layout.addWidget(self.btn_return)
        layout.addWidget(action_frame)

        layout.addStretch()

        self.setWidget(main_widget)

        # Connect combo signal and layer dirty signals after full UI layout is constructed
        self.feature_combo.currentIndexChanged.connect(self._on_combo_selected)
        self._connect_layer_signals()
        self._update_save_discard_ui_state()

    # -----------------------------------------------------------------------
    # Navigation & Canvas Sync
    # -----------------------------------------------------------------------
    def jump_to_index(self, index: int):
        """Jump to the error feature at the specified index, synchronizing QGIS canvas."""
        if not self.error_features or index < 0 or index >= len(self.error_features):
            return

        self.current_index = index
        total = len(self.error_features)
        self.lbl_counter.setText(f"Feature {index + 1} of {total}")

        self.btn_prev.setEnabled(index > 0)
        self.btn_next.setEnabled(index < total - 1)

        self.feature_combo.blockSignals(True)
        self.feature_combo.setCurrentIndex(index)
        self.feature_combo.blockSignals(False)

        current_item = self.error_features[index]
        current_fid = current_item["fid"]
        current_sf_fid = current_item.get("sf_fid")
        current_uuid = current_item["map_uuid"]

        # Locate feature on main layer (using sf_fid when available, else strictly map_uuid) and error layer
        main_feat = self._find_main_feature(fid=current_sf_fid, map_uuid=current_uuid)
        err_feat = current_item["feature"]

        # Check if feature is marked deleted
        target_feat = main_feat if main_feat else err_feat
        is_del = False
        if target_feat:
            for fn in [f.name() for f in target_feat.fields()]:
                if fn.lower() in ("status", "sf_status", "is_deleted", "sf_is_deleted"):
                    v = target_feat[fn]
                    if v is True or (v is not None and str(v).strip().lower() in ("deleted", "true", "1")):
                        is_del = True
                        break

        # Update display banner prioritizing fid
        info_parts = [f"FID #{current_fid}"]
        if current_uuid:
            info_parts.append(f"UUID: {current_uuid}")
        if self.main_layer and self.main_layer.isValid() and main_feat is None:
            info_parts.append("[NOT FOUND IN GEOJSON]")
        if is_del:
            info_parts.append("[DELETED]")
        self._style_delete_button(is_deleted=is_del)
        self.lbl_feat_info.setText(" | ".join(info_parts))

        # Target column inspection and hint display
        f_fields = err_feat.fields() if (err_feat and hasattr(err_feat, "fields")) else (target_feat.fields() if (target_feat and hasattr(target_feat, "fields")) else None)
        f_names = [f.name() for f in f_fields] if f_fields else []
        target_cols = resolve_target_columns(self.val_id, f_names, custom_target_fields=self.target_fields)
        if target_cols:
            col_lines = []
            for tc in target_cols:
                val = None
                if err_feat and tc in [f.name() for f in err_feat.fields()]:
                    val = err_feat[tc]
                elif target_feat and tc in [f.name() for f in target_feat.fields()]:
                    val = target_feat[tc]
                val_s = "<i>NULL</i>" if (val is None or val == NULL) else str(val).strip()
                col_lines.append(f"• <b>{tc}:</b> {val_s}")
            self.lbl_target_hints.setText(
                f"<b>Target Column(s) to Check / Edit:</b><br/>" + "<br/>".join(col_lines)
            )
            self.lbl_target_hints.setVisible(True)
        else:
            self.lbl_target_hints.setVisible(False)

        # Synchronize QGIS map canvas
        self._sync_map_canvas(main_feat, err_feat)

    def jump_to_fid(self, fid: Any, target_uuid: Optional[str] = None):
        """Find feature in error_features by fid and jump to it, with fallback to map_uuid."""
        fid_str = str(fid).strip()
        for idx, item in enumerate(self.error_features):
            if str(item["fid"]).strip() == fid_str or str(item.get("error_fid", "")).strip() == fid_str:
                self.jump_to_index(idx)
                return
        if target_uuid:
            clean = str(target_uuid).strip().lower()
            for idx, item in enumerate(self.error_features):
                if item["map_uuid"].lower() == clean:
                    self.jump_to_index(idx)
                    return
        if self.error_features:
            self.jump_to_index(0)

    def jump_to_uuid(self, map_uuid: str):
        """Find feature in error_features by map_uuid and jump to it."""
        clean = str(map_uuid).strip().lower()
        for idx, item in enumerate(self.error_features):
            if item["map_uuid"].lower() == clean:
                self.jump_to_index(idx)
                return

    def _on_prev(self):
        """Navigate to the previous error feature."""
        if self.current_index > 0:
            self.jump_to_index(self.current_index - 1)

    def _on_next(self):
        """Navigate to the next error feature."""
        if self.current_index < len(self.error_features) - 1:
            self.jump_to_index(self.current_index + 1)

    def _on_combo_selected(self, index: int):
        """Handle dropdown selection jump."""
        if index >= 0:
            self.jump_to_index(index)

    # -----------------------------------------------------------------------
    # Feature Resolution & Map Synchronization
    # -----------------------------------------------------------------------
    def _find_main_feature(self, fid: Any = None, map_uuid: Optional[str] = None) -> Optional[QgsFeature]:
        """
        Query the main building points layer for the feature prioritizing fid, then map_uuid.
        Guarantees correct target resolution even with duplicate map_uuids.
        """
        if not self.main_layer or not self.main_layer.isValid():
            return None

        # Clean fid to avoid checking string 'NULL' or None
        clean_fid = None
        if fid is not None and fid != NULL:
            s = str(fid).strip()
            if s and s.lower() not in ("null", "none"):
                clean_fid = int(s) if s.isdigit() else fid

        m_flds = {f.name().lower(): f.name() for f in self.main_layer.fields()}
        u_col = m_flds.get("map_uuid") or m_flds.get("sf_map_uuid") or m_flds.get("mapid") or m_flds.get("uuid")

        # 1. Primary: Locate by native QGIS internal feature ID ($id)
        if clean_fid is not None:
            try:
                feat = self.main_layer.getFeature(int(clean_fid))
                if feat.isValid():
                    # If map_uuid is also provided, confirm it matches as a safety check
                    if not map_uuid:
                        return feat
                    clean_u = str(map_uuid).strip()
                    if not u_col:
                        return feat
                    feat_u = str(feat[u_col] or "").strip()
                    if feat_u == clean_u or not clean_u:
                        return feat
            except Exception:
                pass

        # 2. Fallback: by map_uuid (if internal feature ID shifted)
        if map_uuid:
            clean_uuid = str(map_uuid).strip().replace("'", "''")
            if clean_uuid and clean_uuid.lower() not in ("null", "none"):
                filter_col = u_col if u_col else "map_uuid"
                req = QgsFeatureRequest().setFilterExpression(f'"{filter_col}" = \'{clean_uuid}\'')
                for feat in self.main_layer.getFeatures(req):
                    return feat

        # 3. Fallback: Locate by fid attribute if 'fid' field exists in main_layer
        #    (only when no map_uuid was provided, or when the candidate's map_uuid matches)
        if clean_fid is not None and "fid" in [f.name().lower() for f in self.main_layer.fields()]:
            try:
                if isinstance(clean_fid, int):
                    expr = f'"fid" = {clean_fid}'
                else:
                    expr = f'"fid" = \'{str(clean_fid).replace(chr(39), chr(39)+chr(39))}\''
                clean_u = str(map_uuid).strip() if map_uuid else ""
                if clean_u.lower() in ("null", "none"):
                    clean_u = ""
                req = QgsFeatureRequest().setFilterExpression(expr)
                for feat in self.main_layer.getFeatures(req):
                    if clean_u and u_col:
                        feat_u = str(feat[u_col] or "").strip()
                        if feat_u != clean_u:
                            continue
                    return feat
            except Exception:
                pass

        return None

    def _sync_map_canvas(self, main_feat: Optional[QgsFeature], err_feat: QgsFeature):
        """Zoom to feature, flash it on the canvas, set main layer active, and enable editing."""
        if not self.iface:
            return

        canvas = self.iface.mapCanvas()

        # Target layer for zoom and editing: never use err_feat's ID against main_layer
        if main_feat is not None and self.main_layer and self.main_layer.isValid():
            target_layer = self.main_layer
            target_feat = main_feat
        elif self.main_layer and self.main_layer.isValid():
            # Clear stale selection so user isn't misled by a previously highlighted point
            try:
                self.main_layer.removeSelection()
                canvas.refresh()
            except Exception:
                pass
            if self.error_layer and self.error_layer.isValid() and self.error_layer.isSpatial() and err_feat:
                target_layer = self.error_layer
                target_feat = err_feat
            else:
                current_item = (
                    self.error_features[self.current_index]
                    if (self.error_features and 0 <= self.current_index < len(self.error_features))
                    else None
                )
                uuid_str = current_item.get("map_uuid", "") if current_item else ""
                uuid_info = f" (UUID: {uuid_str})" if uuid_str else ""
                QMessageBox.information(
                    self,
                    "Point Not Found",
                    f"No matching geotagged point found in '{self.main_layer.name()}'{uuid_info}.\n\nCannot zoom to its location.",
                )
                return
        else:
            target_layer = self.error_layer
            target_feat = err_feat

        if not target_layer or not target_layer.isValid() or not target_feat:
            QMessageBox.information(
                self,
                "Point Not Found",
                "No matching geotagged point found to zoom to.",
            )
            return

        fid = target_feat.id()

        try:
            # Select target layer and feature
            self.iface.setActiveLayer(target_layer)
            target_layer.selectByIds([fid])

            # Ensure layer is editable for quick fixes
            if not target_layer.isEditable():
                target_layer.startEditing()

            # Zoom and flash on canvas
            if target_layer.isSpatial() and target_feat.hasGeometry() and not target_feat.geometry().isEmpty():
                canvas.zoomToFeatureIds(target_layer, [fid])
                canvas.refresh()

                def _do_flash(c=canvas, lyr=target_layer, f_id=fid):
                    try:
                        if c and lyr and lyr.isValid():
                            c.flashFeatureIds(
                                lyr,
                                [f_id],
                                QColor(255, 0, 0, 220),
                                QColor(255, 255, 0, 0),
                                5,
                                350,
                            )
                    except Exception:
                        pass

                QTimer.singleShot(150, _do_flash)
            else:
                QMessageBox.information(
                    self,
                    "Cannot Zoom to Point",
                    f"Record FID #{fid} has no valid point geometry to zoom to.",
                )
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Native QGIS Feature Form Launch & Disk Persistence
    # -----------------------------------------------------------------------
    def _on_open_feature_form(self):
        """Open QGIS native Edit Feature Form dialog for the active main feature."""
        if not self.error_features or self.current_index >= len(self.error_features):
            return

        current_item = self.error_features[self.current_index]
        current_fid = current_item["fid"]
        current_sf_fid = current_item.get("sf_fid")
        current_uuid = current_item["map_uuid"]

        # Target layer and matching feature (never pass an error_layer feature to main_layer)
        if self.main_layer and self.main_layer.isValid():
            target_layer = self.main_layer
            target_feat = self._find_main_feature(fid=current_sf_fid, map_uuid=current_uuid)
            if not target_feat or not target_feat.isValid():
                uuid_msg = f" (UUID: {current_uuid})" if current_uuid else ""
                QMessageBox.warning(
                    self,
                    "Record Not Found",
                    f"No matching feature found in '{target_layer.name()}' for record #{current_fid}{uuid_msg}.",
                )
                return
        else:
            target_layer = self.error_layer
            if not target_layer or not target_layer.isValid():
                QMessageBox.warning(self, "Cannot Edit", "The map layer could not be opened for editing.")
                return
            target_feat = current_item["feature"]
            if not target_feat or not target_feat.isValid():
                QMessageBox.warning(
                    self,
                    "Record Not Found",
                    f"Could not find record #{current_fid} in '{target_layer.name()}'.",
                )
                return

        if self.iface:
            # Set target layer as active in QGIS
            self.iface.setActiveLayer(target_layer)

            # Ensure layer is editable
            if not target_layer.isEditable():
                target_layer.startEditing()

            # Select and center
            target_layer.selectByIds([target_feat.id()])

            # Open native QGIS Feature Form dialog (modal=True waits for user input)
            accepted = self.iface.openFeatureForm(target_layer, target_feat, False, True)

            # Refresh canvas, feature data, and button states if edits were accepted
            if accepted:
                try:
                    f_refreshed = target_layer.getFeature(target_feat.id())
                    if f_refreshed.isValid():
                        m_flds = {f.name().lower(): f.name() for f in target_layer.fields()}
                        u_col = m_flds.get("map_uuid") or m_flds.get("sf_map_uuid") or m_flds.get("uuid")
                        if u_col and current_item:
                            current_item["uuid"] = str(f_refreshed[u_col] or "").strip()
                except Exception:
                    pass
                self.jump_to_index(self.current_index)
                if self.iface.mapCanvas():
                    self.iface.mapCanvas().refresh()
            self._update_save_discard_ui_state()
            if is_valid_qobject(self.parent_dialog) and hasattr(self.parent_dialog, "_update_save_discard_ui_state"):
                self.parent_dialog._update_save_discard_ui_state()

    def _connect_layer_signals(self):
        """Connect layer edit buffer signals to keep Save and Discard buttons synchronized."""
        for lyr in (self.main_layer, self.error_layer):
            if lyr and hasattr(lyr, "isValid") and lyr.isValid():
                for sig_name in ("layerModified", "editingStarted", "editingStopped", "attributeValueChanged", "geometryChanged"):
                    sig = getattr(lyr, sig_name, None)
                    if sig is not None and hasattr(sig, "connect"):
                        try:
                            sig.connect(self._on_layer_dirty_changed)
                        except Exception:
                            pass

    def _on_layer_dirty_changed(self, *args, **kwargs):
        """Slot called when watched layer buffer changes."""
        if is_valid_qobject(self):
            self._update_save_discard_ui_state()

    def _has_unsaved_changes(self) -> bool:
        """Return True if main_layer, error_layer, or parent_dialog has unsaved changes."""
        if self.main_layer and self.main_layer.isValid() and self.main_layer.isEditable() and self.main_layer.isModified():
            return True
        if self.error_layer and self.error_layer.isValid() and self.error_layer.isEditable() and self.error_layer.isModified():
            return True
        if is_valid_qobject(self.parent_dialog):
            if getattr(self.parent_dialog, "_pending_json_edits", None) or getattr(self.parent_dialog, "_has_unsaved_table_edits", False):
                return True
        return False

    def _update_save_discard_ui_state(self):
        """Update visibility of Discard and enabled state of Save based on unsaved edits."""
        if not is_valid_qobject(self):
            return
        dirty = self._has_unsaved_changes()
        if hasattr(self, "btn_discard_layer") and is_valid_qobject(self.btn_discard_layer):
            self.btn_discard_layer.setVisible(dirty)
            self.btn_discard_layer.setEnabled(dirty)
        if hasattr(self, "btn_save_layer") and is_valid_qobject(self.btn_save_layer):
            self.btn_save_layer.setEnabled(dirty)
            self.btn_save_layer.setToolTip(
                "Save layer edits permanently to disk"
                if dirty
                else "No unsaved changes to save"
            )

    def _on_save_layer_changes(self):
        """Commit layer editing changes to the physical GeoJSON file on disk."""
        if not self.main_layer or not self.main_layer.isValid():
            return

        if not self._has_unsaved_changes():
            self._update_save_discard_ui_state()
            return

        reply = QMessageBox.question(
            self,
            "Save Changes",
            f"Do you want to save all changes to '{self.main_layer.name()}'?",
            QMessageBox.Save | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if reply == QMessageBox.Save:
            if self.main_layer.isEditable() and self.main_layer.isModified():
                success = self.main_layer.commitChanges()
                if not success:
                    commit_errors = self.main_layer.commitErrors()
                    QMessageBox.critical(
                        self,
                        "Save Failed",
                        f"Your changes could not be saved:\n{commit_errors}",
                    )
                    return
                self.main_layer.startEditing()
            if self.error_layer and self.error_layer.isValid() and self.error_layer.isEditable() and self.error_layer.isModified():
                try:
                    self.error_layer.commitChanges()
                    self.error_layer.startEditing()
                except Exception:
                    pass
            if is_valid_qobject(self.parent_dialog):
                if not getattr(self.parent_dialog, "_pending_json_edits", None):
                    self.parent_dialog._has_unsaved_table_edits = False
                if hasattr(self.parent_dialog, "_update_save_discard_ui_state"):
                    self.parent_dialog._update_save_discard_ui_state()
            self._update_save_discard_ui_state()
            QMessageBox.information(self, "Saved", "Your changes have been saved.")

    def _on_discard_layer_changes(self):
        """Discard unsaved layer edits and restore records to their last saved state."""
        if not self._has_unsaved_changes():
            self._update_save_discard_ui_state()
            return

        reply = QMessageBox.question(
            self,
            "Discard Changes",
            "Do you want to discard all unsaved changes?\n\n"
            "All unsaved edits will be undone and restored to the last saved state.",
            QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if reply != QMessageBox.Discard:
            return

        if self.main_layer and self.main_layer.isValid() and self.main_layer.isEditable():
            try:
                self.main_layer.rollBack()
                self.main_layer.startEditing()
            except Exception:
                pass
        if self.error_layer and self.error_layer.isValid() and self.error_layer.isEditable():
            try:
                self.error_layer.rollBack()
                self.error_layer.startEditing()
            except Exception:
                pass

        if is_valid_qobject(self.parent_dialog):
            try:
                if hasattr(self.parent_dialog, "_pending_json_edits"):
                    self.parent_dialog._pending_json_edits.clear()
                self.parent_dialog._has_unsaved_table_edits = False
                if hasattr(self.parent_dialog, "results_tab_widget") and hasattr(self.parent_dialog, "_revert_table_cells_to_original"):
                    cur_w = self.parent_dialog.results_tab_widget.currentWidget()
                    if cur_w:
                        tbl = cur_w.findChild(QTableWidget)
                        if tbl:
                            self.parent_dialog._revert_table_cells_to_original(tbl, self.val_id)
                if hasattr(self.parent_dialog, "_update_save_discard_ui_state"):
                    self.parent_dialog._update_save_discard_ui_state()
            except Exception:
                pass

        self._update_save_discard_ui_state()
        self.jump_to_index(self.current_index)
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

    def _on_delete_feature(self):
        """Mark the active building point as 'deleted' in its status column."""
        if not self.error_features or self.current_index >= len(self.error_features):
            return

        current_item = self.error_features[self.current_index]
        current_fid = current_item["fid"]
        current_sf_fid = current_item.get("sf_fid")
        current_uuid = current_item["map_uuid"]
        err_feat = current_item["feature"]
        main_feat = self._find_main_feature(fid=current_sf_fid, map_uuid=current_uuid) if self.main_layer else None

        target_feat = main_feat if main_feat else err_feat
        is_already_deleted = False
        if target_feat:
            for fn in [f.name() for f in target_feat.fields()]:
                if fn.lower() in ("status", "sf_status", "is_deleted", "sf_is_deleted"):
                    v = target_feat[fn]
                    if v is True or (v is not None and str(v).strip().lower() in ("deleted", "true", "1")):
                        is_already_deleted = True
                        break

        if is_already_deleted:
            reply = QMessageBox.question(
                self,
                "Restore Record?",
                f"Record #{current_fid} is currently marked as deleted.\n\nDo you want to restore it?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return
            new_status = ""
        else:
            new_status = "deleted"

        to_del_bool = (new_status == "deleted")

        # Update main_layer
        if self.main_layer and self.main_layer.isValid() and main_feat:
            if not self.main_layer.isEditable():
                self.main_layer.startEditing()

            del_idx = -1
            for f in self.main_layer.fields():
                if f.name().lower() in ("is_deleted", "sf_is_deleted"):
                    del_idx = self.main_layer.fields().indexOf(f.name())
                    break
            if del_idx == -1:
                try:
                    self.main_layer.dataProvider().addAttributes([QgsField("is_deleted", QVariant.Bool)])
                    self.main_layer.updateFields()
                    del_idx = self.main_layer.fields().indexOf("is_deleted")
                except Exception:
                    pass
            if del_idx != -1:
                f_type = self.main_layer.fields().at(del_idx).type()
                val_to_set = to_del_bool if f_type == QVariant.Bool else ("true" if to_del_bool else "false")
                self.main_layer.changeAttributeValue(main_feat.id(), del_idx, val_to_set)

        # Update error_layer
        if self.error_layer and self.error_layer.isValid() and err_feat:
            if not self.error_layer.isEditable():
                self.error_layer.startEditing()

            e_del_idx = -1
            for f in self.error_layer.fields():
                if f.name().lower() in ("is_deleted", "sf_is_deleted"):
                    e_del_idx = self.error_layer.fields().indexOf(f.name())
                    break
            if e_del_idx != -1:
                f_type = self.error_layer.fields().at(e_del_idx).type()
                val_to_set = to_del_bool if f_type == QVariant.Bool else ("true" if to_del_bool else "false")
                self.error_layer.changeAttributeValue(err_feat.id(), e_del_idx, val_to_set)

        # Sync back to parent dialog table if open
        if self.parent_dialog and hasattr(self.parent_dialog, "_sync_feature_status"):
            self.parent_dialog._sync_feature_status(self.val_id, current_fid, current_uuid, new_status)

        # Refresh UI
        self._update_save_discard_ui_state()
        if is_valid_qobject(self.parent_dialog) and hasattr(self.parent_dialog, "_update_save_discard_ui_state"):
            self.parent_dialog._update_save_discard_ui_state()
        self.jump_to_index(self.current_index)
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

    # -----------------------------------------------------------------------
    # Dock Lifecycle & Close Event
    # -----------------------------------------------------------------------
    def closeEvent(self, event):
        """Handle dock widget closure: restore parent dialog and remove dock from QGIS."""
        if is_valid_qobject(self.parent_dialog):
            try:
                self.parent_dialog.show()
                self.parent_dialog.showNormal()
                self.parent_dialog.raise_()
                self.parent_dialog.activateWindow()
            except (RuntimeError, Exception):
                self.parent_dialog = None

        if self.iface and hasattr(self.iface, "removeDockWidget"):
            try:
                self.iface.removeDockWidget(self)
            except Exception:
                pass

        try:
            self.dock_closed.emit()
        except Exception:
            pass

        event.accept()

    def _on_top_level_changed(self, floating: bool):
        """Handle review dock undocking (floating) or re-docking."""
        w = self.widget()
        if w and is_valid_qobject(w):
            w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding if floating else QSizePolicy.Preferred)
            if w.layout():
                w.layout().activate()
                w.layout().update()

    def resizeEvent(self, event):
        """Ensure review dock and its internal frames dynamically recalibrate layout on window resize."""
        super().resizeEvent(event)
        w = self.widget()
        if w and is_valid_qobject(w):
            if w.layout():
                w.layout().activate()
                w.layout().update()

    # ---------------------------------------------------------    # -----------------------------------------------------------------------
    # Styling
    # -----------------------------------------------------------------------
    def _style_delete_button(self, is_deleted: bool = False):
        """Apply theme-aware styling to the Delete button based on deleted state."""
        if not hasattr(self, "btn_delete_feat"):
            return
        colors = self._get_theme_colors()
        if is_deleted:
            self.btn_delete_feat.setText("Deleted")
            del_ic = QgsApplication.getThemeIcon("mActionUndo.svg")
            if not del_ic.isNull():
                self.btn_delete_feat.setIcon(del_ic)
            self.btn_delete_feat.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['danger_active_bg']};
                    color: {colors['danger_active_text']};
                    font-weight: 600;
                    padding: 6px 10px;
                    border-radius: 4px;
                    border: 1px solid {colors['danger_border']};
                    font-size: 11px;
                }}
            """)
        else:
            self.btn_delete_feat.setText("Delete")
            del_ic = QgsApplication.getThemeIcon("mActionDeleteSelected.svg")
            if not del_ic.isNull():
                self.btn_delete_feat.setIcon(del_ic)
            self.btn_delete_feat.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['danger_bg']};
                    color: {colors['danger_text']};
                    font-weight: 600;
                    padding: 6px 10px;
                    border-radius: 4px;
                    border: 1px solid {colors['danger_border']};
                    font-size: 11px;
                }}
                QPushButton:hover {{
                    background-color: {colors['danger_hover']};
                    color: {colors['danger_active_text']};
                }}
            """)

    def _apply_styling(self):
        """Apply modern, compact styling conforming to GEMMA plugin standards."""
        colors = self._get_theme_colors()
        self.setStyleSheet(f"""
            QDockWidget {{
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", sans-serif;
                font-size: 11px;
                color: {colors['text_primary']};
            }}
            #dockHeaderFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-left: 4px solid {colors['danger_text']};
                border-radius: 5px;
            }}
            #dockNavFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
            }}
            #dockActionFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
            }}
            #btnNavPrev, #btnNavNext {{
                background-color: {colors['surface_elevated']};
                color: {colors['accent_light_text']};
                font-weight: 600;
                padding: 5px 10px;
                border-radius: 4px;
                border: 1px solid {colors['border']};
                font-size: 11px;
            }}
            #btnNavPrev:hover, #btnNavNext:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            #btnNavPrev:disabled, #btnNavNext:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
            #btnEditForm {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 4px;
                border: none;
                font-size: 11px;
            }}
            #btnEditForm:hover {{
                background-color: {colors['accent_hover']};
            }}
            #btnDeleteFeat {{
                background-color: {colors['danger_bg']};
                color: {colors['danger_text']};
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 4px;
                border: 1px solid {colors['danger_border']};
                font-size: 11px;
            }}
            #btnDeleteFeat:hover {{
                background-color: {colors['danger_hover']};
                color: {colors['danger_active_text']};
            }}
            #btnDiscardLayer {{
                background-color: {colors['danger_bg']};
                color: {colors['danger_text']};
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 4px;
                border: 1px solid {colors['danger_border']};
                font-size: 11px;
            }}
            #btnDiscardLayer:hover {{
                background-color: {colors['danger_hover']};
                color: {colors['danger_active_text']};
            }}
            #btnDiscardLayer:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border: 1px solid {colors['disabled_border']};
            }}
            #btnSaveLayer {{
                background-color: {colors['success_bg'] if self.is_dark else '#27AE60'};
                color: {colors['success_text'] if self.is_dark else '#FFFFFF'};
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 4px;
                border: {'1px solid ' + colors['success_border'] if self.is_dark else 'none'};
                font-size: 11px;
            }}
            #btnSaveLayer:hover {{
                background-color: {colors['success_hover'] if self.is_dark else '#219653'};
            }}
            #btnSaveLayer:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border: 1px solid {colors['disabled_border']};
            }}
            #btnReturn {{
                background-color: {colors['btn_return_bg']};
                color: #FFFFFF;
                font-weight: 600;
                padding: 6px 10px;
                border-radius: 4px;
                border: none;
                font-size: 11px;
            }}
            #btnReturn:hover {{
                background-color: {colors['btn_return_hover']};
            }}
            QComboBox {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 3px 6px;
                color: {colors['text_primary']};
                font-size: 11px;
            }}
            QComboBox:focus {{
                border: 1.5px solid {colors['border_focus']};
            }}
            QComboBox QAbstractItemView {{
                background-color: {colors['card_bg']};
                color: {colors['text_primary']};
                selection-background-color: {colors['accent_light']};
                selection-color: {colors['accent_light_text']};
            }}
            QMessageBox {{
                background-color: {colors['card_bg']};
            }}
            QMessageBox QLabel {{
                color: {colors['text_primary']};
                font-size: 11.5px;
            }}
            QMessageBox QPushButton, QDialogButtonBox QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 5px 18px;
                min-width: 70px;
                min-height: 22px;
                font-size: 11px;
                font-weight: 600;
                outline: none;
            }}
            QMessageBox QPushButton:hover, QDialogButtonBox QPushButton:hover {{
                background-color: {colors['surface_hover']};
                border-color: {colors['border_focus']};
                color: {colors['title']};
            }}
            QMessageBox QPushButton:pressed, QDialogButtonBox QPushButton:pressed {{
                background-color: {colors['border']};
            }}
            QMessageBox QPushButton:focus, QDialogButtonBox QPushButton:focus {{
                border-color: {colors['border_focus']};
            }}
            QMessageBox QPushButton:default, QDialogButtonBox QPushButton:default {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                border: 1px solid {colors['accent_hover']};
                font-weight: bold;
            }}
            QMessageBox QPushButton:default:hover, QDialogButtonBox QPushButton:default:hover {{
                background-color: {colors['accent_hover']};
                color: #FFFFFF;
            }}
            QMessageBox QPushButton:default:pressed, QDialogButtonBox QPushButton:default:pressed {{
                background-color: {colors['accent_pressed']};
                color: #FFFFFF;
            }}
        """)
        self._style_delete_button(is_deleted=False)
