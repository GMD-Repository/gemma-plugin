# -*- coding: utf-8 -*-
"""
2027 CBMS Form 2 Map Validation (CBMS MV) - Dialog UI
------------------------------------------------------
Custom GUI dialog for validating CBMS Form 2 household data,
geotagged building points, and reference base layers against
established PSA validation rules and spatial constraints.

All components, configurations, and reference implementations for
this tool are self-contained within references/cbms_mv.
Algorithms are dynamically discovered from gmd_scripts/cbms_mv.
"""

import os
import re
import sys
import ast
import json
import csv
import time
import getpass
import platform
import traceback
import datetime
import tempfile
from typing import Optional, List, Dict, Any, Tuple, Callable

from qgis.core import (
    Qgis,
    NULL,
    QgsProject,
    QgsVectorLayer,
    QgsRasterLayer,
    QgsMapLayer,
    QgsApplication,
    QgsMessageLog,
    QgsSettings,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingUtils,
    QgsProviderRegistry,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsRectangle,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPalLayerSettings,
    QgsVectorLayerSimpleLabeling,
    QgsTextFormat,
    QgsTextBufferSettings,
    QgsWkbTypes,
)
from qgis.gui import QgsFileWidget
try:
    from qgis.gui import QgsMapCanvas, QgsRubberBand, QgsMapToolPan, QgsMapToolEmitPoint
except ImportError:
    QgsMapCanvas = None
    QgsRubberBand = None
    QgsMapToolPan = None
    QgsMapToolEmitPoint = None
from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal, QSize, QEvent, QObject, QVariant, QPoint
from qgis.PyQt.QtGui import QIcon, QColor, QBrush, QFont, QTextCursor, QKeySequence, QPalette, QCursor
from qgis.PyQt.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QPushButton,
    QGroupBox,
    QCheckBox,
    QRadioButton,
    QButtonGroup,
    QTabWidget,
    QStackedWidget,
    QSplitter,
    QWidget,
    QFrame,
    QMessageBox,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QLineEdit,
    QTextEdit,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QFileDialog,
    QApplication,
    QShortcut,
    QDockWidget,
    QComboBox,
    QMenu,
    QListWidget,
    QListWidgetItem,
)
try:
    from qgis.PyQt.QtWidgets import QAction, QActionGroup
except ImportError:
    try:
        from qgis.PyQt.QtGui import QAction, QActionGroup
    except ImportError:
        from PyQt5.QtWidgets import QAction, QActionGroup

try:
    import processing
except ImportError:
    processing = None

SETTINGS_KEY_FORM2 = "gemma/cbmsmv/form2_csv_path"
SETTINGS_KEY_FORM2_LEGACY = "gemma/cbmsmv/form2_json_path"
SETTINGS_KEY_POINTS = "gemma/cbmsmv/points_geojson_path"
SETTINGS_KEY_BASE = "gemma/cbmsmv/base_gpkg_path"
SETTINGS_KEY_SATELLITE = "gemma/cbmsmv/satellite_gpkg_path"
SETTINGS_KEY_USE_GOOGLE_SAT = "gemma/cbmsmv/use_google_satellite"
SETTINGS_KEY_LOAD_INPUTS = "gemma/cbmsmv/load_inputs_in_layers"
SETTINGS_KEY_SELECTED_RULES = "gemma/cbmsmv/selected_rules"
GOOGLE_SATELLITE_XYZ_URI = "type=xyz&url=https://mt1.google.com/vt/lyrs%3Ds%26x%3D{x}%26y%3D{y}%26z%3D{z}&zmax=20&zmin=0"

try:
    from ...gmd_scripts.gmdhelpers import load_cbms_json_to_layer, load_cbms_csv_to_layer
except (ImportError, ValueError):
    try:
        from gmd_scripts.gmdhelpers import load_cbms_json_to_layer, load_cbms_csv_to_layer
    except (ImportError, ValueError):
        _plugin_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        if _plugin_root not in sys.path:
            sys.path.insert(0, _plugin_root)
        from gmd_scripts.gmdhelpers import load_cbms_json_to_layer, load_cbms_csv_to_layer

try:
    from qgis.PyQt import sip
except ImportError:
    try:
        import sip
    except ImportError:
        sip = None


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


def ensure_processing_initialized():
    """Ensure QGIS core Processing providers (including 'native') are registered and available."""
    try:
        from qgis.core import QgsApplication
        reg = QgsApplication.processingRegistry()
        if reg and (not reg.providerById("native") or not reg.algorithmById("native:refactorfields")):
            from processing.core.Processing import Processing
            Processing.initialize()
    except Exception:
        pass


def _is_empty_val(v) -> bool:
    """Check if an attribute value is empty, None, or NULL."""
    if v is None or v == NULL:
        return True
    s = str(v).strip()
    return not s or s.lower() in ("null", "none")


try:
    from .cbmsmv_review_dock import CbmsMvReviewDock
except (ImportError, ValueError):
    try:
        from cbmsmv_review_dock import CbmsMvReviewDock
    except (ImportError, ValueError):
        _ref_dir = os.path.dirname(__file__)
        if _ref_dir not in sys.path:
            sys.path.insert(0, _ref_dir)
        from cbmsmv_review_dock import CbmsMvReviewDock

try:
    from .cbms_mv_fix import get_fix_handler, has_fix, make_unique_feature_key
except (ImportError, ValueError):
    try:
        from cbms_mv_fix import get_fix_handler, has_fix, make_unique_feature_key
    except (ImportError, ValueError):
        _fix_dir = os.path.join(os.path.dirname(__file__), "cbms_mv_fix")
        if _fix_dir not in sys.path:
            sys.path.insert(0, _fix_dir)
        try:
            from cbms_mv_fix import get_fix_handler, has_fix, make_unique_feature_key
        except Exception:
            get_fix_handler = lambda v: None
            has_fix = lambda v: False
            make_unique_feature_key = lambda f, u: f"{f}_{u}" if (f and u) else (f"{f}_" if f else (f"_{u}" if u else ""))

try:
    from .cbms_mv_targets import (
        resolve_target_columns,
        CBMS_MV_RULE_TARGET_FIELDS,
        CBMS_MV_FIX_ACTIONS,
        normalize_fix_action_id,
        resolve_suggested_fixes,
        CBMS_MV_CATEGORIES,
        get_rule_category,
        get_category_info,
        get_rule_workflow_info,
    )
except (ImportError, ValueError):
    try:
        from cbms_mv_targets import (
            resolve_target_columns,
            CBMS_MV_RULE_TARGET_FIELDS,
            CBMS_MV_FIX_ACTIONS,
            normalize_fix_action_id,
            resolve_suggested_fixes,
            CBMS_MV_CATEGORIES,
            get_rule_category,
            get_category_info,
            get_rule_workflow_info,
        )
    except Exception:
        resolve_target_columns = lambda v, f, c=None: []
        CBMS_MV_RULE_TARGET_FIELDS = {}
        CBMS_MV_FIX_ACTIONS = {}
        normalize_fix_action_id = lambda v: None
        resolve_suggested_fixes = lambda c=None: []
        CBMS_MV_CATEGORIES = {}
        get_rule_category = lambda v: "other"
        get_category_info = lambda k: {"label": k.title(), "desc": "", "icon": "mActionOptions.svg"}
        get_rule_workflow_info = lambda v, f=0, status="", custom_order=None: (5000000, "Phase 5: Other Checks")


# ---------------------------------------------------------------------------
# Dynamic Rule Discovery from gmd_scripts/cbms_mv
# ---------------------------------------------------------------------------
HIDDEN_VALIDATION_RULES = {
    "mv_2027_hp_4a_pos_longit__invalid",
}


def discover_cbms_mv_rules(cbms_mv_dir: str) -> List[Dict[str, Any]]:
    """
    Dynamically scan the gmd_scripts/cbms_mv directory and extract:
      - Validation ID: the python file name without .py
      - Validation Check Name: the first line of shortHelpString()
      - Description: the full help string
      - has_base: whether the algorithm accepts BASE_LAYER (.gpkg)

    When a developer adds a new script to gmd_scripts/cbms_mv,
    it automatically appears in the dialog without modifying code.
    """
    rules: List[Dict[str, Any]] = []

    if not os.path.isdir(cbms_mv_dir):
        return rules

    for filename in sorted(os.listdir(cbms_mv_dir)):
        if not filename.endswith(".py") or filename.startswith(("_", ".")):
            continue

        val_id = filename[:-3]
        if val_id in HIDDEN_VALIDATION_RULES:
            continue
        file_path = os.path.join(cbms_mv_dir, filename)

        help_str = ""
        has_base_layer = False
        target_fields = None
        suggested_fixes = None

        try:
            with open(file_path, "r", encoding="utf-8") as fh:
                content = fh.read()

            tree = ast.parse(content)
            for node in ast.walk(tree):
                # Extract shortHelpString return value
                if isinstance(node, ast.FunctionDef) and node.name == "shortHelpString":
                    for stmt in node.body:
                        if isinstance(stmt, ast.Return):
                            if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                                help_str = stmt.value.value
                            elif hasattr(ast, "Str") and isinstance(stmt.value, ast.Str):
                                help_str = stmt.value.s

                # Check if BASE_LAYER parameter is assigned/used or TARGET_FIELDS / SUGGESTED_FIX declared
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            if target.id == "BASE_LAYER":
                                has_base_layer = True
                            elif target.id in ("TARGET_FIELDS", "TARGET_COLUMNS"):
                                if isinstance(node.value, (ast.List, ast.Tuple)):
                                    extracted = []
                                    for elt in node.value.elts:
                                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                            extracted.append(elt.value)
                                        elif hasattr(ast, "Str") and isinstance(elt, ast.Str):
                                            extracted.append(elt.s)
                                    if extracted:
                                        target_fields = extracted
                            elif target.id in ("SUGGESTED_FIX", "SUGGESTED_FIXES", "SUGGESTED_ACTIONS"):
                                if isinstance(node.value, (ast.List, ast.Tuple)):
                                    extracted_fixes = []
                                    for elt in node.value.elts:
                                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                            extracted_fixes.append(elt.value)
                                        elif hasattr(ast, "Str") and isinstance(elt, ast.Str):
                                            extracted_fixes.append(elt.s)
                                    if extracted_fixes:
                                        suggested_fixes = extracted_fixes

        except Exception as exc:
            help_str = f"Error reading algorithm help: {exc}"

        # First line of shortHelpString is the Validation Check Name
        lines = [line.strip() for line in help_str.strip().split("\n") if line.strip()]
        first_line = lines[0] if lines else val_id.replace("_", " ").title()
        desc = " ".join(lines[1:]) if len(lines) > 1 else help_str.strip()

        rules.append({
            "id": val_id,
            "name": first_line,
            "desc": desc,
            "category": get_rule_category(val_id),
            "has_base": has_base_layer,
            "target_fields": target_fields or CBMS_MV_RULE_TARGET_FIELDS.get(val_id, []),
            "suggested_fixes": resolve_suggested_fixes(suggested_fixes),
            "file_path": file_path,
            "default": True,
        })

    return rules


class ProcessingFeedbackBridge(QgsProcessingFeedback):
    """Bridges QGIS Processing feedback messages to the dialog log console."""

    def __init__(self, log_info_fn, log_warn_fn, log_err_fn):
        super().__init__()
        self.log_info_fn = log_info_fn
        self.log_warn_fn = log_warn_fn
        self.log_err_fn = log_err_fn

    def pushInfo(self, info: str):
        if info and self.log_info_fn:
            self.log_info_fn(info)

    def reportError(self, error: str, fatalError: bool = False):
        if error:
            if fatalError and self.log_err_fn:
                self.log_err_fn(error)
            elif self.log_warn_fn:
                self.log_warn_fn(error)


# ---------------------------------------------------------------------------
# Horizontal Mouse Wheel Filter (Shift + Mouse Scroll Support on Windows)
# ---------------------------------------------------------------------------
class HorizontalScrollWheelFilter(QObject):
    """
    Event filter enabling Shift + Mouse Wheel horizontal scrolling
    for QAbstractItemView tables on Windows / Qt.
    """
    def __init__(self, parent_view: QAbstractItemView):
        super().__init__(parent_view)
        self.view = parent_view

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            if event.modifiers() & Qt.ShiftModifier:
                delta_y = event.angleDelta().y()
                delta_x = event.angleDelta().x()
                # On Windows, physical mouse scroll with Shift delivers vertical delta (delta_y != 0, delta_x == 0).
                # Redirect this to the horizontal scrollbar.
                if delta_y != 0 and delta_x == 0:
                    h_bar = self.view.horizontalScrollBar()
                    if h_bar and (h_bar.isVisible() or h_bar.maximum() > 0):
                        step = h_bar.singleStep() or 20
                        num_steps = int(delta_y / 120)
                        if num_steps == 0:
                            num_steps = 1 if delta_y > 0 else -1
                        # Wheel up (delta_y > 0) -> scroll left (decrease value)
                        # Wheel down (delta_y < 0) -> scroll right (increase value)
                        h_bar.setValue(h_bar.value() - num_steps * max(step * 3, 30))
                        event.accept()
                        return True
        return super().eventFilter(obj, event)


def enable_shift_scroll(table: QAbstractItemView):
    """Attach HorizontalScrollWheelFilter to table, viewport, and header."""
    if not table:
        return
    flt = HorizontalScrollWheelFilter(table)
    table.installEventFilter(flt)
    if table.viewport():
        table.viewport().installEventFilter(flt)
    if hasattr(table, "horizontalHeader") and table.horizontalHeader():
        table.horizontalHeader().installEventFilter(flt)
    table._shift_scroll_filter = flt


# ---------------------------------------------------------------------------
# Custom Sortable Table Widget Item (Numeric & Priority Ranking)
# ---------------------------------------------------------------------------
class SortableTableWidgetItem(QTableWidgetItem):
    """
    QTableWidgetItem supporting numeric and custom rank comparisons via Qt.UserRole
    before falling back to standard string comparison.
    """
    def __lt__(self, other):
        if isinstance(other, QTableWidgetItem):
            my_val = self.data(Qt.UserRole)
            other_val = other.data(Qt.UserRole)
            if my_val is not None and other_val is not None:
                try:
                    return my_val < other_val
                except TypeError:
                    pass
        return super().__lt__(other)


class FeatureTableWidgetItem(QTableWidgetItem):
    """
    QTableWidgetItem for validation feature tables across all category tabs.
    Performs numeric comparison when both cell strings represent numbers (e.g., df_fid,
    sf_fid, coordinates, distances, counts), keeps NULL/empty values grouped consistently,
    and falls back to case-insensitive text comparison.
    """
    _EMPTY_TOKENS = {"", "null", "none", "nan"}

    def __lt__(self, other):
        if not isinstance(other, QTableWidgetItem):
            return super().__lt__(other)
        s_a = self.text().strip()
        s_b = other.text().strip()
        empty_a = s_a.lower() in self._EMPTY_TOKENS
        empty_b = s_b.lower() in self._EMPTY_TOKENS
        if empty_a and empty_b:
            return False
        if empty_a:
            return False
        if empty_b:
            return True
        try:
            return int(s_a) < int(s_b)
        except (ValueError, TypeError):
            try:
                return float(s_a) < float(s_b)
            except (ValueError, TypeError):
                return s_a.lower() < s_b.lower()

class CbmsmvDockWidget(QDockWidget):
    """
    Dedicated QDockWidget wrapper for docking the CBMS MV tool into QGIS.
    Tracks user closure explicitly via closeEvent to prevent spurious closes
    during drag-and-drop undocking or floating.
    """
    closed = pyqtSignal()

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        if parent is not None and not isinstance(parent, QWidget):
            parent = None
        super().__init__(title, parent)

    def resizeEvent(self, event):
        """Ensure contained widget recalibrates dynamic frame dimensions when dock/floating window is resized."""
        super().resizeEvent(event)
        try:
            w = self.widget()
            if w and is_valid_qobject(w):
                w.setGeometry(self.rect())
                if w.layout():
                    w.layout().activate()
                w.updateGeometry()
                w.update()
        except Exception:
            pass

    def closeEvent(self, event):
        """Emit closed signal when user clicks the [X] button on the dock widget."""
        try:
            self.closed.emit()
        except Exception:
            pass
        super().closeEvent(event)


class CbmsmvDialog(QDialog):
    """
    2027 CBMS Form 2 Map Validation (CBMS MV) Dialog UI.
    Provides three core tabs:
      1. Data Config     : File-based Primary Input Data Sources & Output destination.
      2. Validation Rules: Dynamic, filterable registry of cbms_mv algorithms.
      3. Execution Logs  : Live metrics, progress, and execution console.
    """

    def __init__(
        self,
        iface,
        project: Optional[QgsProject] = None,
        offline_editing=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent or (iface.mainWindow() if iface else None))
        self.iface = iface
        self.project = project or QgsProject.instance()
        self.offline_editing = offline_editing
        self.settings = QgsSettings()
        self.chk_load_canvas = None
        self.chk_group_layers = None

        # Theme detection: check application / widget palette brightness
        palette = self.palette()
        bg_color = palette.color(palette.Window)
        self.current_theme = "dark" if bg_color.lightness() < 128 else "light"

        # Resolve path to gmd_scripts/cbms_mv
        self.cbms_mv_dir = os.path.normpath(
            os.path.join(os.path.dirname(__file__), "..", "..", "gmd_scripts", "cbms_mv")
        )

        self.setWindowTitle("2027 CBMS Form 2 Map Validation")
        self.setMinimumSize(840, 680)
        self.resize(900, 720)

        # Standard desktop window controls: Minimize, Maximize, Close
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )

        self._rules: List[Dict[str, Any]] = []
        self._rule_checkboxes: Dict[str, QTableWidgetItem] = {}
        self._result_layers: Dict[str, Dict[str, Any]] = {}
        self._execution_summary: List[Dict[str, Any]] = []
        self._is_validating = False
        self._active_review_dock = None
        self._pending_json_edits: Dict[str, Dict[str, Any]] = {}
        self._has_unsaved_table_edits = False
        self._dirty_watched_layer_ids = set()
        self._is_docked = False
        self._is_switching_dock = False
        self._user_toggled_load_inputs = False
        self._dock_widget: Optional[QDockWidget] = None
        ensure_processing_initialized()
        self.context = QgsProcessingContext()
        self.context.setProject(self.project)

        # Scoped Ctrl+S shortcut for saving changes without conflicting with QGIS global shortcuts
        self._save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        self._save_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._save_shortcut.activated.connect(self._on_shortcut_save)

        # Scoped Recenter Points & Map View shortcuts
        self._recenter_next_shortcut = QShortcut(QKeySequence("Ctrl+Space"), self)
        self._recenter_next_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._recenter_next_shortcut.activated.connect(lambda: self._recenter_step_row(1))

        self._recenter_prev_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Space"), self)
        self._recenter_prev_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._recenter_prev_shortcut.activated.connect(lambda: self._recenter_step_row(-1))

        self._move_point_shortcut = QShortcut(QKeySequence("Ctrl+M"), self)
        self._move_point_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._move_point_shortcut.activated.connect(self._on_shortcut_toggle_move_point)

        self._map_view_shortcut = QShortcut(QKeySequence("Ctrl+Shift+M"), self)
        self._map_view_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._map_view_shortcut.activated.connect(lambda: self._toggle_feature_preview())

        # Scoped Keyboard Shortcuts Cheat-Sheet triggers (F1 and Ctrl+/)
        self._shortcuts_f1 = QShortcut(QKeySequence("F1"), self)
        self._shortcuts_f1.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcuts_f1.activated.connect(self._show_shortcuts_dialog)

        self._shortcuts_slash = QShortcut(QKeySequence("Ctrl+/"), self)
        self._shortcuts_slash.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcuts_slash.activated.connect(self._show_shortcuts_dialog)

        # Scoped 1-click Auto-Style Layers shortcut (Package Style Loader)
        self._auto_style_shortcut = QShortcut(QKeySequence("Ctrl+Shift+L"), self)
        self._auto_style_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._auto_style_shortcut.activated.connect(lambda: self._quick_auto_style_layers(reorder=False))

        self._setup_dialog_icon()
        self._init_ui()
        self._apply_styling()
        self._load_saved_settings()
        self.refresh_rules()

        # Connect to project signals to keep load inputs default synchronized with layers panel
        if self.project:
            try:
                self.project.projectRead.connect(self._on_project_changed)
                self.project.cleared.connect(self._on_project_changed)
            except Exception:
                pass

        # Restore docked mode if user previously had it docked
        was_docked = self.settings.value("cbms_mv/is_docked", False, type=bool)
        if was_docked and self.iface and hasattr(self.iface, "addDockWidget"):
            QTimer.singleShot(50, lambda: self.dock_window() if is_valid_qobject(self) else None)

    def _count_layer_flagged_features(self, val_id: str, layer: Optional[QgsVectorLayer]) -> int:
        """
        Count distinct flagged issues for a validation rule's output layer.
        For mv_2027_hp_4b_1101_longitude__duplicate, counts unique Building Point features (by sf_fid or map_uuid)
        because joinbynearest emits multiple duplicate rows per nearby neighbor.
        """
        if not layer or not layer.isValid():
            return 0

        raw_count = layer.featureCount()
        if raw_count <= 0:
            return 0

        if str(val_id).strip().lower() in ("mv_2027_hp_4b_1101_longitude__duplicate", "mv_2027_hp_4a_longitude__duplicate"):
            field_map = {f.name().lower(): f.name() for f in layer.fields()}
            fid_col = field_map.get("sf_fid") or field_map.get("fid")
            uuid_col = field_map.get("sf_map_uuid") or field_map.get("map_uuid")
            if fid_col:
                seen_keys = set()
                unique_count = 0
                for f in layer.getFeatures():
                    fv = f[fid_col]
                    if fv is None or fv == NULL or str(fv).strip().lower() in ("", "null", "none"):
                        uv = f[uuid_col] if uuid_col else None
                        if uv is None or uv == NULL or str(uv).strip().lower() in ("", "null", "none"):
                            unique_count += 1
                            continue
                        key = f"uuid_{str(uv).strip().lower()}"
                    else:
                        key = f"fid_{str(fv).strip()}"
                    if key not in seen_keys:
                        seen_keys.add(key)
                        unique_count += 1
                return unique_count

        return raw_count

    @property
    def should_load_canvas(self) -> bool:
        """Safely determine if validation result layers should be added to QGIS canvas."""
        chk = getattr(self, "chk_load_canvas", None)
        return bool(chk and hasattr(chk, "isChecked") and chk.isChecked())

    @property
    def should_group_layers(self) -> bool:
        """Safely determine if validation result layers should be grouped under '2027 CBMS MV Results'."""
        chk = getattr(self, "chk_group_layers", None)
        return bool(chk and hasattr(chk, "isChecked") and chk.isChecked())

    @property
    def is_dark(self) -> bool:
        """Return True if running in dark mode/theme."""
        return getattr(self, "current_theme", "light") == "dark"

    def _get_theme_colors(self) -> Dict[str, str]:
        """Return semantic color palette adapted for light or dark mode."""
        if self.is_dark:
            return {
                "dialog_bg": "#202124",
                "surface_bg": "#292A2D",
                "surface_elevated": "#35363A",
                "surface_hover": "#3C4043",
                "border": "#484F58",
                "border_subtle": "#3C4043",
                "border_focus": "#58A6FF",
                "text_primary": "#E8EAED",
                "text_secondary": "#9AA0A6",
                "text_muted": "#80868B",
                "title": "#8AB4F8",
                "accent": "#1A73E8",
                "accent_hover": "#1765CC",
                "accent_pressed": "#1557B0",
                "accent_light": "#1C355E",
                "accent_light_text": "#8AB4F8",
                "accent_light_border": "#284E88",
                "success_bg": "#133A1E",
                "success_text": "#3FB950",
                "success_border": "#236E35",
                "success_hover": "#1B4D28",
                "danger_bg": "#3D1F1F",
                "danger_text": "#FF6B6B",
                "danger_border": "#6E2B2B",
                "danger_hover": "#502828",
                "danger_active_bg": "#4E2323",
                "danger_active_text": "#FEB2B2",
                "warning_bg": "#3D3300",
                "warning_text": "#FAF089",
                "warning_border": "#665400",
                "table_grid": "#3C4043",
                "table_header_bg": "#303134",
                "card_bg": "#292A2D",
                "card_hover_bg": "#303134",
                "console_bg": "#1A202C",
                "console_border": "#2D3748",
                "console_text": "#E2E8F0",
                "disabled_bg": "#2D3139",
                "disabled_text": "#5F6368",
                "disabled_border": "#3C4043",
                "selected_item_bg": "#17385E",
                "selected_item_text": "#8AB4F8",
                "target_col_bg": "#192738",
                "target_col_header_bg": "#1E334D",
                "target_col_border": "#58A6FF",
                "target_badge_bg": "#1C355E",
                "target_badge_text": "#8AB4F8",
                "target_badge_border": "#284E88",
            }
        else:
            return {
                "dialog_bg": "#F8F9FA",
                "surface_bg": "#FFFFFF",
                "surface_elevated": "#EDF2F7",
                "surface_hover": "#E2E8F0",
                "border": "#CBD5E0",
                "border_subtle": "#E2E8F0",
                "border_focus": "#3182CE",
                "text_primary": "#2D3748",
                "text_secondary": "#718096",
                "text_muted": "#A0AEC0",
                "title": "#1A365D",
                "accent": "#2B6CB0",
                "accent_hover": "#2C5282",
                "accent_pressed": "#1A365D",
                "accent_light": "#EBF8FF",
                "accent_light_text": "#2B6CB0",
                "accent_light_border": "#BEE3F8",
                "success_bg": "#F0FFF4",
                "success_text": "#22543D",
                "success_border": "#C6F6D5",
                "success_hover": "#C6F6D5",
                "danger_bg": "#FFF5F5",
                "danger_text": "#C53030",
                "danger_border": "#FEB2B2",
                "danger_hover": "#FED7D7",
                "danger_active_bg": "#FED7D7",
                "danger_active_text": "#9B2C2C",
                "warning_bg": "#FEFCBF",
                "warning_text": "#2D3748",
                "warning_border": "#F6E05E",
                "table_grid": "#EDF2F7",
                "table_header_bg": "#EDF2F7",
                "card_bg": "#FFFFFF",
                "card_hover_bg": "#F7FAFC",
                "console_bg": "#1A202C",
                "console_border": "#2D3748",
                "console_text": "#E2E8F0",
                "disabled_bg": "#F7FAFC",
                "disabled_text": "#A0AEC0",
                "disabled_border": "#E2E8F0",
                "selected_item_bg": "#EBF8FF",
                "selected_item_text": "#2B6CB0",
                "target_col_bg": "#F0F7FF",
                "target_col_header_bg": "#E1EFFF",
                "target_col_border": "#3182CE",
                "target_badge_bg": "#EBF8FF",
                "target_badge_text": "#2B6CB0",
                "target_badge_border": "#BEE3F8",
            }

    def _style_row_edit_button(self, btn: QPushButton):
        """Apply theme-aware styling to an Edit button in the feature table."""
        colors = self._get_theme_colors()
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                font-weight: 600;
                padding: 2px 7px;
                border-radius: 3px;
                border: 1px solid {colors['accent_light_border']};
                font-size: 10.5px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)

    def _style_row_fix_button(self, btn: QPushButton, enabled: bool = True, fixed: bool = False):
        """Apply theme-aware styling to a Fix button in the feature table."""
        colors = self._get_theme_colors()
        if fixed:
            succ_ic = QgsApplication.getThemeIcon("mIconSuccess.svg")
            if not succ_ic.isNull():
                btn.setIcon(succ_ic)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['success_bg']};
                    color: {colors['success_text']};
                    font-weight: bold;
                    padding: 2px 7px;
                    border-radius: 3px;
                    border: 1px solid {colors['success_border']};
                    font-size: 10.5px;
                }}
            """)
        elif enabled:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['success_bg']};
                    color: {colors['success_text']};
                    font-weight: 600;
                    padding: 2px 7px;
                    border-radius: 3px;
                    border: 1px solid {colors['success_border']};
                    font-size: 10.5px;
                }}
                QPushButton:hover {{
                    background-color: {colors['success_hover']};
                    color: {colors['success_text']};
                }}
            """)
        else:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['disabled_bg']};
                    color: {colors['disabled_text']};
                    padding: 2px 7px;
                    border-radius: 3px;
                    border: 1px solid {colors['disabled_border']};
                    font-size: 10.5px;
                }}
            """)

    def _style_row_delete_button(self, btn: QPushButton, is_deleted: bool = False):
        """Apply theme-aware styling to a Delete button in the feature table."""
        colors = self._get_theme_colors()
        if is_deleted:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['danger_active_bg']};
                    color: {colors['danger_active_text']};
                    font-weight: 600;
                    padding: 2px 7px;
                    border-radius: 3px;
                    border: 1px solid {colors['danger_border']};
                    font-size: 10.5px;
                }}
            """)
        else:
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {colors['danger_bg']};
                    color: {colors['danger_text']};
                    font-weight: 600;
                    padding: 2px 7px;
                    border-radius: 3px;
                    border: 1px solid {colors['danger_border']};
                    font-size: 10.5px;
                }}
                QPushButton:hover {{
                    background-color: {colors['danger_hover']};
                    color: {colors['danger_active_text']};
                }}
            """)

    def _style_table_cell(self, item: QTableWidgetItem, state: str = "normal"):
        """Apply theme-aware background and foreground colors to a table cell."""
        colors = self._get_theme_colors()
        if state == "deleted":
            item.setBackground(QColor(colors["danger_active_bg"]))
            item.setForeground(QColor(colors["danger_active_text"]))
        elif state == "modified":
            item.setBackground(QColor(colors["warning_bg"]))
            item.setForeground(QColor(colors["warning_text"]))
        elif state == "fixed":
            item.setBackground(QColor(colors["success_bg"]))
            item.setForeground(QColor(colors["success_text"]))
        elif state == "target":
            item.setBackground(QColor(colors["target_col_bg"]))
            item.setForeground(QColor(colors["text_primary"]))
        else:
            item.setBackground(QColor(colors["surface_bg"]))
            item.setForeground(QColor(colors["text_primary"]))

    def _scroll_to_column(self, table: QTableWidget, col_name: str, field_names: List[str]):
        """Scroll the table horizontally to bring the target column into center view."""
        if not is_valid_qobject(self) or not is_valid_qobject(table):
            return
        if not table or not field_names or col_name not in field_names:
            return
        try:
            col_idx = field_names.index(col_name) + 1  # Account for column 0 (checkbox)
            if table.rowCount() > 0:
                item = table.item(0, col_idx)
                if item:
                    table.scrollToItem(item, QAbstractItemView.EnsureVisible)
            elif hasattr(table, "horizontalScrollBar"):
                h_bar = table.horizontalScrollBar()
                if h_bar:
                    col_x = table.columnViewportPosition(col_idx)
                    h_bar.setValue(max(0, col_x - 100))
        except (RuntimeError, Exception):
            pass

    # -----------------------------------------------------------------------
    # Setup & Icons
    # -----------------------------------------------------------------------
    def _setup_dialog_icon(self):
        """Set the window icon using available SVG assets."""
        icon_dir = os.path.normpath(
            os.path.join(os.path.dirname(__file__), "..", "..", "icons")
        )
        for icon_name in ("cbms_mv.svg", "mbi_validator.svg", "scan_errors.svg", "others.svg"):
            icon_path = os.path.join(icon_dir, icon_name)
            if os.path.exists(icon_path):
                self.setWindowIcon(QIcon(icon_path))
                break

    # -----------------------------------------------------------------------
    # UI Layout Construction
    # -----------------------------------------------------------------------
    def _init_ui(self):
        """Initialize and assemble the main layout, view stack, and persistent action bar."""
        # Root layout of the QDialog
        self._dialog_layout = QVBoxLayout(self)
        self._dialog_layout.setContentsMargins(0, 0, 0, 0)
        self._dialog_layout.setSpacing(0)

        # Central container holding the entire UI (can be reparented between dialog and dock widget)
        self._central_container = QWidget()
        self._central_container.setObjectName("cbmsmvCentralContainer")
        self._central_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        container_layout = QVBoxLayout(self._central_container)
        container_layout.setContentsMargins(12, 10, 12, 10)
        container_layout.setSpacing(8)

        # 1. Top Navigation Bar (compact)
        nav_bar = self._create_top_bar()
        container_layout.addWidget(nav_bar)

        # 2. Main View Stack: Page 0 = Results, Page 1 = Config, Page 2 = Restore Deleted, Page 3 = Recenter Points
        self.main_stack = QStackedWidget()
        self.main_stack.setObjectName("mainStack")

        self.page_results = self._create_page_results()
        self.page_config = self._create_page_config()
        self.page_deleted = self._create_page_deleted()
        self.page_recenter = self._create_page_recenter()

        self.main_stack.addWidget(self.page_results)   # index 0: Results
        self.main_stack.addWidget(self.page_config)    # index 1: Configuration
        self.main_stack.addWidget(self.page_deleted)   # index 2: Restore Deleted
        self.main_stack.addWidget(self.page_recenter)  # index 3: Recenter Points

        # Backward compatibility alias
        self.tab_widget = self.config_tab_widget

        # Horizontal splitter: Left = Main Stack (Results / Config / Deleted), Right = Collapsible Features Preview
        self._main_splitter = QSplitter(Qt.Horizontal)
        self._main_splitter.setChildrenCollapsible(False)
        self._main_splitter.addWidget(self.main_stack)

        self._preview_panel = self._create_feature_preview_panel()
        self._preview_panel.setVisible(False)
        self._main_splitter.addWidget(self._preview_panel)
        self._main_splitter.setStretchFactor(0, 3)
        self._main_splitter.setStretchFactor(1, 2)

        container_layout.addWidget(self._main_splitter, stretch=1)

        # 3. Bottom Action Bar
        bottom_bar = self._create_bottom_action_bar()
        container_layout.addWidget(bottom_bar)

        self._dialog_layout.addWidget(self._central_container, 1)

    # -----------------------------------------------------------------------
    # Top Navigation Bar
    # -----------------------------------------------------------------------
    def _create_top_bar(self) -> QWidget:
        """Create a compact top navigation bar with dock toggle and view switch buttons."""
        bar = QFrame()
        bar.setObjectName("topNavBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(4, 2, 4, 4)
        bar_layout.setSpacing(8)

        # Title badge
        lbl_title = QLabel("CBMS Form 2 Map Validation")
        lbl_title.setObjectName("lblDialogTitle")
        lbl_title.setStyleSheet(f"font-size: 12px; font-weight: bold; color: {self._get_theme_colors()['title']};")
        bar_layout.addWidget(lbl_title)

        bar_layout.addStretch()

        # Dock Toggle Button (Attribute Table style with native QGIS mDockify icon)
        self.btn_dock = QToolButton()
        self.btn_dock.setText("Switch to Dock Mode")
        self.btn_dock.setObjectName("btnDock")
        self.btn_dock.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_dock.setCursor(Qt.PointingHandCursor)
        dock_icon = QgsApplication.getThemeIcon("mDockify.svg")
        if not dock_icon.isNull():
            self.btn_dock.setIcon(dock_icon)
            self.btn_dock.setIconSize(QSize(16, 16))
        self.btn_dock.setToolTip("Dock this window at the bottom of the QGIS interface (like Attribute Table) (Ctrl+D)")
        self.btn_dock.setShortcut(QKeySequence("Ctrl+D"))
        self.btn_dock.clicked.connect(self.toggle_dock)
        bar_layout.addWidget(self.btn_dock)

        # Recenter Points Button (in-window Page 3 toggle — placed between Dock Mode and Deleted Features)
        self.btn_recenter_points = QToolButton()
        self.btn_recenter_points.setText("Recenter Points")
        self.btn_recenter_points.setObjectName("btnRecenterPoints")
        self.btn_recenter_points.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_recenter_points.setCursor(Qt.PointingHandCursor)
        recenter_hdr_icon = QgsApplication.getThemeIcon("mActionMoveVertex.svg")
        if recenter_hdr_icon.isNull():
            recenter_hdr_icon = QgsApplication.getThemeIcon("mActionCapturePoint.svg")
        if not recenter_hdr_icon.isNull():
            self.btn_recenter_points.setIcon(recenter_hdr_icon)
            self.btn_recenter_points.setIconSize(QSize(16, 16))
        self.btn_recenter_points.setToolTip("Recenter Points — Review and recenter active Building Points on Map View")
        self.btn_recenter_points.clicked.connect(self._toggle_recenter_view)
        bar_layout.addWidget(self.btn_recenter_points)

        # Restore Deleted Building Points Button (in-window Page 2 toggle — no popup window)
        self.btn_restore_deleted = QToolButton()
        self.btn_restore_deleted.setText("Deleted Features")
        self.btn_restore_deleted.setObjectName("btnRestoreDeleted")
        self.btn_restore_deleted.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_restore_deleted.setCursor(Qt.PointingHandCursor)
        restore_hdr_icon = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not restore_hdr_icon.isNull():
            self.btn_restore_deleted.setIcon(restore_hdr_icon)
            self.btn_restore_deleted.setIconSize(QSize(16, 16))
        self.btn_restore_deleted.setToolTip("Deleted Features — Inspect and restore soft-deleted Building Points (is_deleted = true)")
        self.btn_restore_deleted.clicked.connect(self._toggle_deleted_view)
        bar_layout.addWidget(self.btn_restore_deleted)

        # Map View Toggle Button (Live mini-map side panel across all tabs & Restore Deleted)
        self.btn_feature_preview = QToolButton()
        self.btn_feature_preview.setText("Map View")
        self.btn_feature_preview.setObjectName("btnFeaturePreview")
        self.btn_feature_preview.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_feature_preview.setCursor(Qt.PointingHandCursor)
        self.btn_feature_preview.setCheckable(True)
        self.btn_feature_preview.setChecked(False)
        preview_hdr_icon = QgsApplication.getThemeIcon("mActionZoomToSelected.svg")
        if not preview_hdr_icon.isNull():
            self.btn_feature_preview.setIcon(preview_hdr_icon)
            self.btn_feature_preview.setIconSize(QSize(16, 16))
        self.btn_feature_preview.setToolTip("Map View (Ctrl+Shift+M) — Show or hide the live Map View side panel")
        self.btn_feature_preview.clicked.connect(self._toggle_feature_preview)
        bar_layout.addWidget(self.btn_feature_preview)

        # View Switch Button
        self.btn_header_config = QToolButton()
        self.btn_header_config.setText("Configuration")
        self.btn_header_config.setObjectName("btnHeaderConfig")
        self.btn_header_config.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_header_config.setCursor(Qt.PointingHandCursor)
        cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
        if not cfg_icon.isNull():
            self.btn_header_config.setIcon(cfg_icon)
            self.btn_header_config.setIconSize(QSize(16, 16))
        self.btn_header_config.setToolTip("Configuration — Configure input files, validation rules, and inspect logs")
        self.btn_header_config.clicked.connect(self._toggle_view)
        bar_layout.addWidget(self.btn_header_config)

        self._top_bar_buttons = [
            self.btn_dock,
            self.btn_recenter_points,
            self.btn_restore_deleted,
            self.btn_feature_preview,
            self.btn_header_config,
        ]
        self._top_bar_compact_mode: Optional[bool] = None
        QTimer.singleShot(0, self._update_top_bar_responsive_mode)

        return bar

    def _update_top_bar_responsive_mode(self) -> None:
        """
        Switch top-bar buttons between icon-only (compact) and icon+text (expanded)
        based on dialog/dock width and maximized/fullscreen state.
        """
        if not is_valid_qobject(self) or not hasattr(self, "_top_bar_buttons"):
            return
        try:
            if getattr(self, "_is_docked", False) and getattr(self, "_dock_widget", None) and is_valid_qobject(self._dock_widget):
                eff_width = self._dock_widget.width()
                is_max = False
            else:
                eff_width = self.width()
                is_max = bool(self.isMaximized() or self.isFullScreen())

            compact = (not is_max) and (eff_width < 980)
            if compact == getattr(self, "_top_bar_compact_mode", None):
                return

            self._top_bar_compact_mode = compact
            style_mode = Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextBesideIcon
            for btn in self._top_bar_buttons:
                if not is_valid_qobject(btn):
                    continue
                btn.setToolButtonStyle(style_mode)
                btn.setProperty("compact", compact)
                st = btn.style()
                if st:
                    st.unpolish(btn)
                    st.polish(btn)
        except Exception:
            pass

    # Single Source of Truth for all keyboard shortcuts shown in the cheat sheet
    SHORTCUTS_REGISTRY: List[Tuple[str, List[Tuple[str, str, str]]]] = [
        (
            "General",
            [
                ("Ctrl+Enter", "Run Map Validation", "Global"),
                ("Ctrl+S", "Save changes to disk", "Global"),
                ("Ctrl+D", "Toggle Dock / Window mode", "Global"),
                ("F1 / Ctrl+/", "Open Keyboard Shortcuts cheat sheet", "Global"),
            ],
        ),
        (
            "Recenter Points",
            [
                ("Ctrl+Space", "Next visible point (marks Pending as Reviewed)", "Recenter Points"),
                ("Ctrl+Shift+Space", "Previous visible point", "Recenter Points"),
            ],
        ),
        (
            "Map View",
            [
                ("Ctrl+Shift+M", "Show or hide the Map View side panel", "Global"),
                ("Ctrl+M", "Toggle Move Point ON / OFF", "Map View / Recenter"),
                ("Ctrl+Shift+L", "Auto-Style all loaded layers (QML)", "Map View"),
            ],
        ),
        (
            "Results & Tables",
            [
                ("Shift+Scroll", "Horizontal table scroll", "Tables"),
            ],
        ),
    ]

    def _show_shortcuts_dialog(self) -> None:
        """Open a lightweight, theme-aware Keyboard Shortcuts cheat-sheet dialog."""
        colors = self._get_theme_colors()
        dlg = QDialog(self)
        dlg.setWindowTitle("Keyboard Shortcuts")
        dlg.setMinimumWidth(520)
        dlg.setStyleSheet(f"""
            QDialog {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
            }}
            QLabel {{
                color: {colors['text_primary']};
                border: none;
                background: transparent;
            }}
        """)

        main_l = QVBoxLayout(dlg)
        main_l.setContentsMargins(16, 14, 16, 14)
        main_l.setSpacing(10)

        lbl_hdr = QLabel("Keyboard Shortcuts")
        lbl_hdr.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {colors['title']};")
        main_l.addWidget(lbl_hdr)

        lbl_sub = QLabel("Press Esc to close • Press F1 or Ctrl+/ anytime to open this list.")
        lbl_sub.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']};")
        main_l.addWidget(lbl_sub)

        kbd_bg = "#2D3748" if self.is_dark else "#F1F5F9"
        kbd_border = "#4A5568" if self.is_dark else "#CBD5E1"
        kbd_fg = "#F8FAFC" if self.is_dark else "#0F172A"
        scope_bg = "#1E293B" if self.is_dark else "#E2E8F0"
        scope_fg = "#94A3B8" if self.is_dark else "#475569"

        def _format_keycaps(keys_str: str) -> str:
            parts = [p.strip() for p in keys_str.split(" / ")]
            formatted_groups = []
            for grp in parts:
                tokens = grp.split("+")
                # Handle trailing '+' edge cases if any
                pills = [
                    f"<span style='background-color:{kbd_bg}; color:{kbd_fg}; "
                    f"border:1px solid {kbd_border}; border-radius:4px; "
                    f"padding:2px 6px; font-family:Consolas, monospace; "
                    f"font-size:11px; font-weight:bold;'>{tok}</span>"
                    for tok in tokens if tok
                ]
                formatted_groups.append(" <span style='color:#64748B;'>+</span> ".join(pills))
            return " <span style='color:#64748B;'>or</span> ".join(formatted_groups)

        for section_title, items in self.SHORTCUTS_REGISTRY:
            card = QFrame(dlg)
            card.setStyleSheet(f"""
                QFrame {{
                    background-color: {colors['surface_elevated']};
                    border: 1px solid {colors['border']};
                    border-radius: 6px;
                }}
            """)
            card_l = QVBoxLayout(card)
            card_l.setContentsMargins(12, 8, 12, 10)
            card_l.setSpacing(6)

            lbl_sec = QLabel(section_title)
            lbl_sec.setStyleSheet(
                f"font-size: 11px; font-weight: bold; color: {colors['accent_light_text']}; "
                "text-transform: uppercase; letter-spacing: 0.5px;"
            )
            card_l.addWidget(lbl_sec)

            for keys_str, desc_str, scope_str in items:
                row_l = QHBoxLayout()
                row_l.setSpacing(10)

                lbl_keys = QLabel(_format_keycaps(keys_str))
                lbl_keys.setTextFormat(Qt.RichText)
                lbl_keys.setMinimumWidth(165)
                row_l.addWidget(lbl_keys)

                lbl_desc = QLabel(desc_str)
                lbl_desc.setWordWrap(True)
                lbl_desc.setStyleSheet(f"font-size: 11px; color: {colors['text_primary']};")
                row_l.addWidget(lbl_desc, stretch=1)

                lbl_scope = QLabel(scope_str)
                lbl_scope.setAlignment(Qt.AlignCenter)
                lbl_scope.setStyleSheet(
                    f"font-size: 10px; color: {scope_fg}; background-color: {scope_bg}; "
                    f"border-radius: 4px; padding: 2px 6px;"
                )
                row_l.addWidget(lbl_scope)

                card_l.addLayout(row_l)

            main_l.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_close = QPushButton("Close", dlg)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setDefault(True)
        btn_close.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_close)
        main_l.addLayout(btn_row)

        dlg.exec_()

    # -----------------------------------------------------------------------
    # View Switching & Navigation
    # -----------------------------------------------------------------------
    def _toggle_view(self):
        """Toggle between Results Workspace and Configuration View."""
        if self.main_stack.currentIndex() == 1:
            self._switch_to_results()
        else:
            self._switch_to_config()

    def _toggle_deleted_view(self):
        """Toggle between Results Workspace (Page 0) and Restore Deleted View (Page 2)."""
        if self.main_stack.currentIndex() == 2:
            self._switch_to_results()
        else:
            self._switch_to_deleted()

    def _toggle_recenter_view(self):
        """Toggle between Results Workspace (Page 0) and Recenter Points View (Page 3)."""
        if self.main_stack.currentIndex() == 3:
            self._switch_to_results()
        else:
            self._switch_to_recenter()

    def _reset_recenter_header_button(self):
        """Restore the Recenter Points top-bar button label and icon."""
        if hasattr(self, "btn_recenter_points") and is_valid_qobject(self.btn_recenter_points):
            self.btn_recenter_points.setText("Recenter Points")
            rc_ic = QgsApplication.getThemeIcon("mActionMoveVertex.svg")
            if rc_ic.isNull():
                rc_ic = QgsApplication.getThemeIcon("mActionCapturePoint.svg")
            if not rc_ic.isNull():
                self.btn_recenter_points.setIcon(rc_ic)
            self.btn_recenter_points.setToolTip("Review and recenter active Building Points on Map View")

    def _switch_to_results(self):
        """Switch to Results Workspace (Page 0)."""
        self.main_stack.setCurrentIndex(0)
        if hasattr(self, "btn_header_config"):
            self.btn_header_config.setText("Configuration")
            cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
            if not cfg_icon.isNull():
                self.btn_header_config.setIcon(cfg_icon)
            self.btn_header_config.setToolTip("Configure input files, validation rules, and inspect logs")
        self._reset_recenter_header_button()
        self._refresh_deleted_records_button()

    def _switch_to_config(self, tab_index: Optional[int] = None):
        """Switch to Configuration View (Page 1), optionally selecting a tab."""
        self.main_stack.setCurrentIndex(1)
        if tab_index is not None and hasattr(self, "config_tab_widget"):
            self.config_tab_widget.setCurrentIndex(tab_index)
        if hasattr(self, "btn_header_config"):
            self.btn_header_config.setText("Validation Results")
            res_icon = QgsApplication.getThemeIcon("mActionShowTable.svg")
            if not res_icon.isNull():
                self.btn_header_config.setIcon(res_icon)
            self.btn_header_config.setToolTip("Return to Results Workspace")
        self._reset_recenter_header_button()
        self._refresh_deleted_records_button()

    def _switch_to_deleted(self):
        """Switch to in-window Restore Deleted View (Page 2) and lazily load deleted features."""
        self._populate_deleted_page()
        self.main_stack.setCurrentIndex(2)
        if hasattr(self, "btn_restore_deleted"):
            self.btn_restore_deleted.setText("Back to Results")
            res_icon = QgsApplication.getThemeIcon("mActionShowTable.svg")
            if not res_icon.isNull():
                self.btn_restore_deleted.setIcon(res_icon)
            self.btn_restore_deleted.setToolTip("Return to Validation Results")
        if hasattr(self, "btn_header_config"):
            self.btn_header_config.setText("Configuration")
            cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
            if not cfg_icon.isNull():
                self.btn_header_config.setIcon(cfg_icon)
        self._reset_recenter_header_button()

    def _switch_to_recenter(self):
        """Switch to in-window Recenter Points View (Page 3), load active GeoJSON points, and open Map View."""
        self._populate_recenter_page()
        self.main_stack.setCurrentIndex(3)
        if hasattr(self, "btn_recenter_points") and is_valid_qobject(self.btn_recenter_points):
            self.btn_recenter_points.setText("Back to Results")
            res_icon = QgsApplication.getThemeIcon("mActionShowTable.svg")
            if not res_icon.isNull():
                self.btn_recenter_points.setIcon(res_icon)
            self.btn_recenter_points.setToolTip("Return to Validation Results")
        if hasattr(self, "btn_header_config"):
            self.btn_header_config.setText("Configuration")
            cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
            if not cfg_icon.isNull():
                self.btn_header_config.setIcon(cfg_icon)
        self._refresh_deleted_records_button()
        if hasattr(self, "_preview_panel") and not self._preview_panel.isVisible():
            self._toggle_feature_preview(force_visible=True)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    # -----------------------------------------------------------------------
    # Page 1: Configuration View
    # -----------------------------------------------------------------------
    def _create_page_config(self) -> QWidget:
        """
        Create the Configuration View page housing the 3 original tabs:
          1. Data Config
          2. Validation Rules
          3. Execution Logs
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(4, 2, 4, 4)

        lbl_title = QLabel("Configuration & Validation Rules")
        lbl_title.setObjectName("lblConfigTitle")
        lbl_title.setStyleSheet(f"font-size: 13px; font-weight: bold; color: {self._get_theme_colors()['title']};")
        top_bar.addWidget(lbl_title)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        self.config_tab_widget = QTabWidget()
        self.config_tab_widget.setObjectName("configTabWidget")
        self.config_tab_widget.setUsesScrollButtons(True)
        tb_config = self.config_tab_widget.tabBar()
        if tb_config is not None:
            tb_config.setElideMode(Qt.ElideNone)
            tb_config.setExpanding(False)
            tb_config.setUsesScrollButtons(True)

        self.tab_data_config = self._create_tab_data_config()
        self.tab_validation_rules = self._create_tab_validation_rules()
        self.tab_execution_logs = self._create_tab_execution_logs()

        data_icon = QgsApplication.getThemeIcon("mActionAddOgrLayer.svg")
        rules_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
        logs_icon = QgsApplication.getThemeIcon("mMessageLog.svg")

        self.config_tab_widget.addTab(self.tab_data_config, data_icon if not data_icon.isNull() else QIcon(), "Data Config")
        self.config_tab_widget.addTab(self.tab_validation_rules, rules_icon if not rules_icon.isNull() else QIcon(), "Validation Rules")
        self.config_tab_widget.addTab(self.tab_execution_logs, logs_icon if not logs_icon.isNull() else QIcon(), "Execution Logs")

        layout.addWidget(self.config_tab_widget, stretch=1)
        return page

    # -----------------------------------------------------------------------
    # Page 0: Main Screen Results Workspace
    # -----------------------------------------------------------------------
    def _create_page_results(self) -> QWidget:
        """Create the Results Workspace with empty state and dynamic result tabs."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.results_stack = QStackedWidget()
        self.results_stack.setObjectName("resultsStack")

        # Subpage 0: Empty state
        self.empty_state_widget = self._create_empty_state_widget()
        self.results_stack.addWidget(self.empty_state_widget)

        # Subpage 1: Results tabs
        self.results_tab_widget = QTabWidget()
        self.results_tab_widget.setObjectName("resultsTabWidget")
        self.results_tab_widget.setUsesScrollButtons(True)
        tb_results = self.results_tab_widget.tabBar()
        if tb_results is not None:
            tb_results.setElideMode(Qt.ElideNone)
            tb_results.setExpanding(False)
            tb_results.setUsesScrollButtons(True)
        self.results_tab_widget.currentChanged.connect(self._on_results_tab_changed)
        self.results_stack.addWidget(self.results_tab_widget)

        layout.addWidget(self.results_stack, stretch=1)
        return page

    def _on_results_tab_changed(self, index: int):
        """When switching to a category tab, auto-scroll the active check's table to the first target column."""
        if index <= 0:
            return
        cat_widget = self.results_tab_widget.widget(index)
        if not cat_widget:
            return
        stacked = cat_widget.findChild(QStackedWidget, "stackedCategoryTables")
        target_tab = stacked.currentWidget() if stacked else cat_widget
        if target_tab:
            table = target_tab.findChild(QTableWidget)
            if table and hasattr(table, "horizontalScrollBar") and table.horizontalScrollBar():
                QTimer.singleShot(50, lambda: table.horizontalScrollBar().setValue(0) if is_valid_qobject(self) and is_valid_qobject(table) else None)

    def _create_empty_state_widget(self) -> QWidget:
        """Create a clean empty state card shown before any validation has been executed."""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setAlignment(Qt.AlignCenter)
        layout.setContentsMargins(30, 40, 30, 40)

        colors = self._get_theme_colors()

        card = QFrame()
        card.setObjectName("emptyStateCard")
        card.setMaximumWidth(620)
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(14)
        card_layout.setAlignment(Qt.AlignCenter)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignCenter)
        tbl_icon = QgsApplication.getThemeIcon("mActionShowTable.svg")
        if not tbl_icon.isNull():
            icon_lbl.setPixmap(tbl_icon.pixmap(48, 48))
        card_layout.addWidget(icon_lbl)

        title_lbl = QLabel("No Validation Results Yet")
        title_lbl.setObjectName("lblEmptyStateTitle")
        title_lbl.setAlignment(Qt.AlignCenter)
        title_lbl.setStyleSheet(f"font-size: 16px; font-weight: 600; color: {colors['title']};")
        card_layout.addWidget(title_lbl)

        desc_lbl = QLabel(
            "Configure your primary input files (Form 2 JSON, Geotagged Building Points GeoJSON, and Base GPKG) "
            "and select validation rules in Configuration, then click Run Validation.\n\n"
            "Flagged issues will be displayed here in separate tabs with full attribute inspection and QGIS canvas zoom."
        )
        desc_lbl.setObjectName("lblEmptyStateDesc")
        desc_lbl.setAlignment(Qt.AlignCenter)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(f"font-size: 11.5px; color: {colors['text_secondary']}; line-height: 1.5;")
        card_layout.addWidget(desc_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        btn_row.setAlignment(Qt.AlignCenter)

        btn_cfg = QPushButton("Open Configuration")
        btn_cfg.setObjectName("btnEmptyStateConfig")
        cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
        if not cfg_icon.isNull():
            btn_cfg.setIcon(cfg_icon)
        btn_cfg.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                font-weight: 600;
                padding: 8px 16px;
                border-radius: 6px;
                border: 1px solid {colors['border']};
                font-size: 11.5px;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)
        btn_cfg.clicked.connect(lambda: self._switch_to_config(0))

        btn_quick_run = QPushButton("Run Validation")
        btn_quick_run.setObjectName("btnEmptyStateRun")
        run_icon = QgsApplication.getThemeIcon("mActionStart.svg")
        if not run_icon.isNull():
            btn_quick_run.setIcon(run_icon)
        btn_quick_run.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                font-weight: 600;
                padding: 8px 20px;
                border-radius: 6px;
                border: none;
                font-size: 11.5px;
            }}
            QPushButton:hover {{
                background-color: {colors['accent_hover']};
            }}
        """)
        btn_quick_run.clicked.connect(self.run_validation)

        btn_row.addWidget(btn_cfg)
        btn_row.addWidget(btn_quick_run)
        card_layout.addLayout(btn_row)

        layout.addWidget(card)
        return container

    def _create_category_tab(
        self,
        cat_key: str,
        cat_items: List[Tuple[str, Dict[str, Any]]],
    ) -> QWidget:
        """
        Create a Category Tab containing a top check-selector toolbar
        and a QStackedWidget switching between the check result tables.
        """
        colors = self._get_theme_colors()
        cat_info = get_category_info(cat_key)

        tab = QWidget()
        tab.setProperty("category_key", cat_key)
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # 1. Top Sub-Navigation Toolbar
        nav_frame = QFrame()
        nav_frame.setObjectName("categoryNavFrame")
        nav_frame.setStyleSheet(f"""
            #categoryNavFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
            }}
        """)
        nav_layout = QHBoxLayout(nav_frame)
        nav_layout.setContentsMargins(8, 6, 8, 6)
        nav_layout.setSpacing(8)

        # Category Icon & Label
        cat_ic = QgsApplication.getThemeIcon(cat_info["icon"])
        if not cat_ic.isNull():
            lbl_cat_icon = QLabel()
            lbl_cat_icon.setPixmap(cat_ic.pixmap(16, 16))
            nav_layout.addWidget(lbl_cat_icon)

        lbl_cat_title = QLabel(f"<b>{cat_info['label']}</b>")
        lbl_cat_title.setStyleSheet(f"font-size: 11.5px; color: {colors['title']};")
        lbl_cat_title.setToolTip(cat_info["desc"])
        nav_layout.addWidget(lbl_cat_title)

        nav_layout.addSpacing(6)

        lbl_select = QLabel("Validation Check:")
        lbl_select.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']};")
        nav_layout.addWidget(lbl_select)

        combo_checks = QComboBox()
        combo_checks.setObjectName("comboCategoryChecks")
        combo_checks.setStyleSheet(f"""
            QComboBox {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 3px 8px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
                min-width: 260px;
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

        btn_prev_check = QToolButton()
        prev_ic = QgsApplication.getThemeIcon("mActionPrevious.svg")
        if not prev_ic.isNull():
            btn_prev_check.setIcon(prev_ic)
        else:
            btn_prev_check.setText("◀")
        btn_prev_check.setToolTip("Previous validation check in this category")

        btn_next_check = QToolButton()
        next_ic = QgsApplication.getThemeIcon("mActionNext.svg")
        if not next_ic.isNull():
            btn_next_check.setIcon(next_ic)
        else:
            btn_next_check.setText("▶")
        btn_next_check.setToolTip("Next validation check in this category")

        lbl_check_counter = QLabel(f"1 of {len(cat_items)} checks")
        lbl_check_counter.setStyleSheet(f"font-size: 10.5px; color: {colors['text_secondary']}; font-weight: 500;")

        nav_layout.addWidget(combo_checks, stretch=1)
        nav_layout.addWidget(btn_prev_check)
        nav_layout.addWidget(btn_next_check)
        nav_layout.addWidget(lbl_check_counter)

        layout.addWidget(nav_frame)

        # 2. QStackedWidget containing each check's table
        stacked_tables = QStackedWidget()
        stacked_tables.setObjectName("stackedCategoryTables")

        for idx, (val_id, item) in enumerate(cat_items):
            layer = item["layer"]
            rule = item["rule"]
            count = item["count"]
            check_name = rule["name"]

            err_table_tab = self._create_result_layer_tab(val_id, check_name, layer, count, rule=rule)
            stacked_tables.addWidget(err_table_tab)

            check_ic = QgsApplication.getThemeIcon("mIconCritical.svg" if count > 0 else "mIconSuccess.svg")
            combo_checks.addItem(
                check_ic if not check_ic.isNull() else QIcon(),
                f"{val_id} — {check_name} ({count:,})",
                val_id,
            )

        def _on_check_changed(idx: int):
            if idx < 0 or idx >= stacked_tables.count():
                return
            stacked_tables.setCurrentIndex(idx)
            lbl_check_counter.setText(f"{idx + 1} of {stacked_tables.count()} checks")
            btn_prev_check.setEnabled(idx > 0)
            btn_next_check.setEnabled(idx < stacked_tables.count() - 1)
            active_tab = stacked_tables.currentWidget()
            if active_tab:
                tbl = active_tab.findChild(QTableWidget)
                if tbl and hasattr(tbl, "horizontalScrollBar") and tbl.horizontalScrollBar():
                    QTimer.singleShot(50, lambda: tbl.horizontalScrollBar().setValue(0) if is_valid_qobject(self) and is_valid_qobject(tbl) else None)

        combo_checks.currentIndexChanged.connect(_on_check_changed)
        btn_prev_check.clicked.connect(lambda: combo_checks.setCurrentIndex(max(0, combo_checks.currentIndex() - 1)))
        btn_next_check.clicked.connect(lambda: combo_checks.setCurrentIndex(min(combo_checks.count() - 1, combo_checks.currentIndex() + 1)))

        _on_check_changed(0)
        layout.addWidget(stacked_tables, stretch=1)
        return tab

    def _populate_results_workspace(
        self,
        execution_summary: List[Dict[str, Any]],
        result_layers: Dict[str, Dict[str, Any]],
    ):
        """
        Populate the Results Workspace with:
          1. Tab 0: Summary Overview (Scorecard table of all executed rules)
          2. Category Tabs (Two-Tier layout): Grouped by error category with check-selection dropdown
        """
        self.results_tab_widget.clear()

        # Tab 0: Summary Overview
        summary_tab = self._create_summary_tab(execution_summary, result_layers)
        sum_icon = QgsApplication.getThemeIcon("mActionShowTable.svg")
        self.results_tab_widget.addTab(summary_tab, sum_icon if not sum_icon.isNull() else QIcon(), "Summary Overview")

        # Group result layers by category
        cat_groups: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
        for val_id, item in result_layers.items():
            cat = item["rule"].get("category") or get_rule_category(val_id)
            cat_groups.setdefault(cat, []).append((val_id, item))

        # Order categories logically according to CBMS_MV_CATEGORIES order
        ordered_cat_keys = [k for k in CBMS_MV_CATEGORIES.keys() if k in cat_groups]
        for k in cat_groups.keys():
            if k not in ordered_cat_keys:
                ordered_cat_keys.append(k)

        # Create Category Tabs
        for cat_key in ordered_cat_keys:
            cat_items = cat_groups[cat_key]
            cat_info = get_category_info(cat_key)
            cat_flag_count = sum(item["count"] for _, item in cat_items)

            cat_tab = self._create_category_tab(cat_key, cat_items)
            tab_title = f"{cat_info['label']} ({cat_flag_count:,})"
            tab_icon = QgsApplication.getThemeIcon(cat_info["icon"] if cat_flag_count > 0 else "mIconSuccess.svg")
            tab_index = self.results_tab_widget.addTab(cat_tab, tab_icon if not tab_icon.isNull() else QIcon(), tab_title)
            self.results_tab_widget.setTabToolTip(
                tab_index,
                f"{cat_info['label']} — {cat_flag_count:,} flagged feature(s) across {len(cat_items)} check(s)",
            )

        # Update top-bar Restore Deleted (N) button count (keep deleted items out of validation tabs)
        self._refresh_deleted_records_button()

        # Ensure tabs do not elide, do not compress, and show scroll buttons when needed
        tb = self.results_tab_widget.tabBar()
        if tb is not None:
            tb.setElideMode(Qt.ElideNone)
            tb.setExpanding(False)
            tb.setUsesScrollButtons(True)

        # Switch subpage of results_stack to show the tab widget
        self.results_stack.setCurrentIndex(1)
        self.results_tab_widget.setCurrentIndex(0)

    def _get_deleted_building_features(
        self, count_only: bool = False
    ) -> Tuple[Optional[QgsVectorLayer], List[QgsFeature]]:
        """
        Fast, NoGeometry query returning (main_layer, list of soft-deleted features where is_deleted is True).
        Uses native QgsFeatureRequest expression filtering + NoGeometry + attribute subset to avoid lag.
        """
        main_layer = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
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
            f'"{del_col}" IS TRUE OR lower(to_string("{del_col}")) IN (\'true\', \'1\', \'t\', \'yes\', \'deleted\')'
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

    def _refresh_deleted_records_button(self) -> int:
        """Update the top-bar 'Restore Deleted (N)' button count using a fast NoGeometry query."""
        if not is_valid_qobject(self) or not hasattr(self, "btn_restore_deleted"):
            return 0
        _, deleted_feats = self._get_deleted_building_features(count_only=True)
        del_count = len(deleted_feats)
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
        self._btn_deleted_discard.clicked.connect(
            lambda: (self._prompt_discard_confirmation(), self._populate_deleted_page())
            if hasattr(self, "_prompt_discard_confirmation")
            else None
        )
        toolbar.addWidget(self._btn_deleted_discard)

        self._btn_deleted_save = QPushButton("Save Changes", page)
        self._btn_deleted_save.setObjectName("btnSaveChanges")
        save_ic = QgsApplication.getThemeIcon("mActionFileSave.svg")
        if not save_ic.isNull():
            self._btn_deleted_save.setIcon(save_ic)
        self._btn_deleted_save.setCursor(Qt.PointingHandCursor)
        self._btn_deleted_save.setEnabled(False)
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
            self._start_process_progress("Restoring selected deleted features...", maximum=100, initial=25)
            try:
                from .cbms_mv_fix.delete_selected_features_fix import restore_selected_features
                restore_selected_features(
                    self, self._deleted_main_layer, self._deleted_table, btn_restore_selected=self._btn_deleted_restore
                )
                _sync_restore_btn()
                getattr(self, "_update_save_discard_ui_state", lambda: None)()
            finally:
                self._finish_process_progress()

        def _on_save_clicked():
            if self._save_changes(skip_rerun=True):
                self._populate_deleted_page()
                rem = self._deleted_table.rowCount()
                QMessageBox.information(
                    self,
                    "Restored & Saved",
                    "Restored feature(s) have been saved to Building Points (.geojson).\n"
                    f"Remaining soft-deleted feature(s): {rem:,}.\n\n"
                    "Re-run validation to include the restored feature(s) in the latest checks.",
                )

        self._deleted_table.itemChanged.connect(_on_del_item_changed)
        self._deleted_table.itemClicked.connect(_on_del_row_clicked)
        self._deleted_table.verticalHeader().sectionClicked.connect(lambda row: _sync_del_row_checkbox(row, from_header=True))
        self._deleted_table.horizontalHeader().sectionClicked.connect(lambda col: _on_del_select_all() if col == 0 else None)
        self._btn_deleted_select_all.clicked.connect(_on_del_select_all)
        self._btn_deleted_restore.clicked.connect(_on_restore_clicked)
        self._btn_deleted_save.clicked.connect(_on_save_clicked)
        self._edit_deleted_filter.textChanged.connect(_on_del_filter)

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
            self._edit_deleted_filter.clear()
        finally:
            t.setSortingEnabled(True)
            t.setProperty("is_populating", False)
            t.blockSignals(False)
            t.setUpdatesEnabled(True)

        self._sync_deleted_restore_btn()
        getattr(self, "_update_save_discard_ui_state", lambda: None)()

    # -----------------------------------------------------------------------
    # Page 3: Recenter Building Points View (Active GeoJSON Features)
    # -----------------------------------------------------------------------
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
        self._edit_recenter_filter.textChanged.connect(self._apply_recenter_filter)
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
        """Discard unsaved GeoJSON edits from Recenter Points and refresh table coordinates."""
        if self._prompt_discard_confirmation(None):
            if hasattr(self, "_recenter_moved_coords"):
                self._recenter_moved_coords.clear()
            self._populate_recenter_page()

    def _sync_recentered_coords_to_form2(
        self,
        moved_coords: Dict[int, Tuple[str, str, str]],
    ) -> Tuple[bool, int, int, str]:
        """
        Sync recentered GeoJSON coordinates (longitude, latitude) into all matching
        map_uuid rows of the Form 2 CSV/JSON datafile on disk.
        Returns (success, matched_rows_updated, unmatched_points_count, message).
        """
        form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
        if not form2_path or not os.path.exists(form2_path):
            return False, 0, 0, "Form 2 Data File is not configured or does not exist on disk."

        # Build uuid_lower -> (lon_str, lat_str)
        uuid_to_coords: Dict[str, Tuple[str, str]] = {}
        blank_uuid_pts = 0
        for _fid, (u_raw, lon_s, lat_s) in (moved_coords or {}).items():
            u_clean = str(u_raw or "").strip().lower()
            if not u_clean:
                blank_uuid_pts += 1
                continue
            uuid_to_coords[u_clean] = (str(lon_s), str(lat_s))

        if not uuid_to_coords:
            return True, 0, blank_uuid_pts, "No moved points with a valid map_uuid to sync."

        matched_uuids = set()
        updated_rows = 0

        if form2_path.lower().endswith(".csv"):
            try:
                with open(form2_path, "r", encoding="utf-8-sig", newline="") as f:
                    reader = csv.reader(f)
                    try:
                        header = next(reader)
                    except StopIteration:
                        return False, 0, len(uuid_to_coords), "Form 2 CSV file is empty."
                    rows = list(reader)
            except Exception as e:
                return False, 0, len(uuid_to_coords), f"Failed to read Form 2 CSV file:\n{e}"

            header_lower = [h.strip().lower() for h in header]
            uuid_idx = None
            for cand in ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid", "df_uuid"):
                if cand in header_lower:
                    uuid_idx = header_lower.index(cand)
                    break
            if uuid_idx is None:
                return False, 0, len(uuid_to_coords), "Form 2 CSV has no map_uuid/mapid column."

            x_indices = [
                i for i, h in enumerate(header_lower)
                if h in ("x_current", "df_x_current", "longitude", "df_longitude")
            ]
            y_indices = [
                i for i, h in enumerate(header_lower)
                if h in ("y_current", "df_y_current", "latitude", "df_latitude")
            ]
            if not x_indices and not y_indices:
                return False, 0, len(uuid_to_coords), "Form 2 CSV has no coordinate columns (x_current/y_current)."

            updated_var_idx = header_lower.index("updated_columns") if "updated_columns" in header_lower else None
            if updated_var_idx is None:
                header.append("updated_columns")
                header_lower.append("updated_columns")
                updated_var_idx = len(header) - 1
                for r in rows:
                    r.append("")

            for row in rows:
                if uuid_idx >= len(row):
                    continue
                row_uuid = str(row[uuid_idx]).strip().lower()
                if row_uuid not in uuid_to_coords:
                    continue
                lon_s, lat_s = uuid_to_coords[row_uuid]
                while len(row) < len(header):
                    row.append("")
                changed_cols: List[str] = []
                for xi in x_indices:
                    row[xi] = lon_s
                    col_n = header[xi]
                    changed_cols.append(col_n[3:] if col_n.lower().startswith("df_") else col_n)
                for yi in y_indices:
                    row[yi] = lat_s
                    col_n = header[yi]
                    changed_cols.append(col_n[3:] if col_n.lower().startswith("df_") else col_n)
                if changed_cols and updated_var_idx is not None:
                    existing_val = str(row[updated_var_idx]).strip()
                    existing_tokens = [t.strip() for t in existing_val.split("|") if t.strip()]
                    row[updated_var_idx] = "|".join(list(dict.fromkeys(existing_tokens + changed_cols)))
                matched_uuids.add(row_uuid)
                updated_rows += 1

            if updated_rows > 0:
                tmp_file = form2_path + ".tmp"
                try:
                    with open(tmp_file, "w", encoding="utf-8", newline="") as f:
                        writer = csv.writer(f)
                        writer.writerow(header)
                        writer.writerows(rows)
                    try:
                        os.replace(tmp_file, form2_path)
                    except PermissionError:
                        with open(form2_path, "w", encoding="utf-8", newline="") as f:
                            writer = csv.writer(f)
                            writer.writerow(header)
                            writer.writerows(rows)
                except PermissionError as e:
                    return False, 0, len(uuid_to_coords), (
                        f"Permission denied while writing Form 2 CSV:\n{e}\n\n"
                        "Please close Microsoft Excel (or any app viewing this CSV) and try again."
                    )
                except Exception as e:
                    return False, 0, len(uuid_to_coords), f"Error writing Form 2 CSV:\n{e}"
                finally:
                    if os.path.exists(tmp_file):
                        try:
                            os.remove(tmp_file)
                        except Exception:
                            pass
        elif form2_path.lower().endswith(".json"):
            try:
                with open(form2_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                return False, 0, len(uuid_to_coords), f"Failed to read Form 2 JSON file:\n{e}"

            records = []
            if isinstance(data, list):
                records = data
            elif isinstance(data, dict):
                for key in ("records", "features", "data", "cover_page"):
                    if key in data and isinstance(data[key], list):
                        records = data[key]
                        break
                if not records:
                    records = [data]

            for rec in records:
                if not isinstance(rec, dict):
                    continue
                props = rec.get("properties", rec) if isinstance(rec.get("properties"), dict) else rec
                if not isinstance(props, dict):
                    continue
                rec_uuid = ""
                for k, v in props.items():
                    if str(k).strip().lower() in ("map_uuid", "df_map_uuid", "mapid", "df_mapid", "uuid"):
                        rec_uuid = str(v or "").strip().lower()
                        break
                if rec_uuid not in uuid_to_coords:
                    continue
                lon_s, lat_s = uuid_to_coords[rec_uuid]
                for k in list(props.keys()):
                    kl = str(k).strip().lower()
                    if kl in ("x_current", "df_x_current", "longitude", "df_longitude"):
                        props[k] = lon_s
                    elif kl in ("y_current", "df_y_current", "latitude", "df_latitude"):
                        props[k] = lat_s
                matched_uuids.add(rec_uuid)
                updated_rows += 1

            if updated_rows > 0:
                try:
                    with open(form2_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                except Exception as e:
                    return False, 0, len(uuid_to_coords), f"Error writing Form 2 JSON:\n{e}"
        else:
            return False, 0, len(uuid_to_coords), "Unsupported Form 2 file format (expected .csv or .json)."

        # Reload any loaded Form 2 layer in QGIS project
        if updated_rows > 0 and self.project:
            for lyr in self.project.mapLayers().values():
                if lyr.name().startswith("Form 2 (") or (hasattr(lyr, "source") and lyr.source() == form2_path):
                    try:
                        lyr.dataProvider().forceReload()
                        lyr.updateFields()
                        lyr.triggerRepaint()
                    except Exception:
                        pass
            self._cached_f2_index = None

        unmatched_pts = (len(uuid_to_coords) - len(matched_uuids)) + blank_uuid_pts
        return True, updated_rows, unmatched_pts, (
            f"Synced {updated_rows:,} matching Form 2 row(s)"
            + (f" ({unmatched_pts:,} moved point(s) had no CSV match)" if unmatched_pts > 0 else "")
            + "."
        )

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
                if dv is True or (dv is not None and dv != NULL and str(dv).strip().lower() in ("true", "1", "t", "yes", "deleted")):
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
                self._apply_recenter_state_style(st_item, state)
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
            table.sortItems(1, Qt.AscendingOrder)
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

    def _apply_recenter_state_style(self, item: QTableWidgetItem, state: str) -> None:
        """Apply subtle status color to the Recenter table State cell."""
        s = str(state or "Pending").strip().lower()
        if s == "moved":
            item.setForeground(QColor("#4ADE80" if self.is_dark else "#15803D"))
            item.setFont(QFont("Segoe UI", 9, QFont.Bold))
        elif s == "reviewed":
            item.setForeground(QColor("#60A5FA" if self.is_dark else "#1D4ED8"))
            item.setFont(QFont("Segoe UI", 9))
        else:
            item.setForeground(QColor(self._get_theme_colors()["text_secondary"]))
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
        table.setProperty("is_populating", True)
        try:
            st_item.setText(new_state)
            st_item.setData(Qt.UserRole, new_state.lower())
            self._apply_recenter_state_style(st_item, new_state)
        finally:
            table.setProperty("is_populating", prev_pop)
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
        """Filter Recenter Points rows by text query and session state."""
        table = getattr(self, "_recenter_table", None)
        if table is None or not is_valid_qobject(table):
            return
        search_txt = self._edit_recenter_filter.text().strip().lower() if hasattr(self, "_edit_recenter_filter") else ""
        state_mode = self._combo_recenter_state.currentData() if hasattr(self, "_combo_recenter_state") else "all"
        for r in range(table.rowCount()):
            st_item = table.item(r, 0)
            st_val = st_item.text().strip().lower() if st_item else "pending"
            match_state = (state_mode == "all") or (st_val == state_mode)
            match_text = True
            if search_txt:
                match_text = False
                for c in range(1, table.columnCount()):
                    it = table.item(r, c)
                    if it and search_txt in it.text().lower():
                        match_text = True
                        break
            table.setRowHidden(r, not (match_state and match_text))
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
            if delta > 0:
                self._mark_recenter_row_state(cur_row, "Reviewed")
            pos = visible_rows.index(cur_row)
            next_pos = max(0, min(len(visible_rows) - 1, pos + delta))
            target_row = visible_rows[next_pos]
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

    # -----------------------------------------------------------------------
    # Collapsible Live Features Preview Side Panel (All Tabs + Restore Deleted)
    # -----------------------------------------------------------------------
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

        # Header Row: Title + Move Point toggle + Close button
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(6)
        lbl_hdr = QLabel("Map View")
        lbl_hdr.setStyleSheet(f"font-weight: bold; font-size: 12px; color: {colors['title']}; border: none;")
        hdr_row.addWidget(lbl_hdr)
        hdr_row.addStretch(1)

        self._btn_preview_move_point = QPushButton("Move Point")
        self._btn_preview_move_point.setCheckable(True)
        self._btn_preview_move_point.setCursor(Qt.PointingHandCursor)
        self._btn_preview_move_point.setFixedHeight(24)
        move_ic = QgsApplication.getThemeIcon("mActionMoveVertex.svg")
        if move_ic.isNull():
            move_ic = QgsApplication.getThemeIcon("mActionCapturePoint.svg")
        if not move_ic.isNull():
            self._btn_preview_move_point.setIcon(move_ic)
            self._btn_preview_move_point.setIconSize(QSize(14, 14))
        self._btn_preview_move_point.setToolTip(
            "Toggle Move Point mode: click anywhere on the Map View to move the currently selected point "
            "and automatically update its longitude and latitude columns."
        )
        self._btn_preview_move_point.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            QPushButton:checked {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                border-color: {colors['accent']};
            }}
        """)
        self._btn_preview_move_point.toggled.connect(self._on_preview_move_point_toggled)
        hdr_row.addWidget(self._btn_preview_move_point)

        self._btn_preview_reset_zoom = QPushButton("Reset Zoom")
        self._btn_preview_reset_zoom.setCursor(Qt.PointingHandCursor)
        self._btn_preview_reset_zoom.setFixedHeight(24)
        rz_ic = QgsApplication.getThemeIcon("mActionZoomToSelected.svg")
        if rz_ic.isNull():
            rz_ic = QgsApplication.getThemeIcon("mActionZoomIn.svg")
        if not rz_ic.isNull():
            self._btn_preview_reset_zoom.setIcon(rz_ic)
            self._btn_preview_reset_zoom.setIconSize(QSize(13, 13))
        self._btn_preview_reset_zoom.setToolTip(
            "Reset Map View zoom back to the default ~45 m close-up around the selected point"
        )
        self._btn_preview_reset_zoom.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)
        self._btn_preview_reset_zoom.clicked.connect(self._reset_preview_zoom)
        hdr_row.addWidget(self._btn_preview_reset_zoom)

        # Compact Split Button for 1-click Auto-Style & Full Package Style Loader
        self._btn_preview_styles = QToolButton()
        self._btn_preview_styles.setText("Styles")
        self._btn_preview_styles.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._btn_preview_styles.setPopupMode(QToolButton.MenuButtonPopup)
        self._btn_preview_styles.setCursor(Qt.PointingHandCursor)
        self._btn_preview_styles.setFixedHeight(24)
        st_ic = QgsApplication.getThemeIcon("symbology.svg")
        if st_ic.isNull():
            st_ic = QgsApplication.getThemeIcon("mActionStyleManager.svg")
        if not st_ic.isNull():
            self._btn_preview_styles.setIcon(st_ic)
            self._btn_preview_styles.setIconSize(QSize(13, 13))
        self._btn_preview_styles.setToolTip(
            "Click to auto-style all loaded layers with official QML styles (Ctrl+Shift+L).\n"
            "Click the arrow to open the Full Style Loader."
        )
        self._btn_preview_styles.setStyleSheet(f"""
            QToolButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 2px 18px 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QToolButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
            QToolButton::menu-button {{
                border-left: 1px solid {colors['border']};
                width: 15px;
                border-top-right-radius: 4px;
                border-bottom-right-radius: 4px;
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

        btn_close = QPushButton("Close")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setFixedHeight(24)
        btn_close.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)
        btn_close.clicked.connect(lambda: self._toggle_feature_preview(force_visible=False))
        hdr_row.addWidget(btn_close)
        layout.addLayout(hdr_row)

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

        # Compact single-row Inspect Layer + Move Point Snapping controls
        controls_row = QHBoxLayout()
        controls_row.setSpacing(6)
        controls_row.setContentsMargins(0, 0, 0, 0)

        compact_combo_style = f"""
            QComboBox {{
                font-size: 10px;
                padding: 1px 6px;
                min-height: 20px;
                max-height: 22px;
                border: 1px solid {colors['border']};
                border-radius: 3px;
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
            }}
            QComboBox:focus {{
                border-color: {colors['border_focus']};
            }}
        """

        self._chk_preview_inspect = QCheckBox("Inspect:")
        self._chk_preview_inspect.setCursor(Qt.PointingHandCursor)
        self._chk_preview_inspect.setStyleSheet(f"font-size: 10px; color: {colors['text_secondary']}; border: none;")
        saved_inspect_on = self.settings.value("cbms_mv/preview_inspect_enabled", True, type=bool)
        self._chk_preview_inspect.setChecked(bool(saved_inspect_on))
        self._chk_preview_inspect.setToolTip("Show or hide the hover attribute tooltip bubble in Map View")
        controls_row.addWidget(self._chk_preview_inspect)

        self._combo_preview_layer = QComboBox()
        self._combo_preview_layer.setFixedHeight(22)
        self._combo_preview_layer.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._combo_preview_layer.setStyleSheet(compact_combo_style)
        self._combo_preview_layer.setToolTip("Choose which vector layer to inspect in the hover bubble")
        self._combo_preview_layer.addItem("Auto (Active / Building Points)", "")
        self._combo_preview_layer.setEnabled(self._chk_preview_inspect.isChecked())
        self._combo_preview_layer.currentIndexChanged.connect(lambda _: self._hide_preview_snap_bubble())
        controls_row.addWidget(self._combo_preview_layer, stretch=1)

        def _on_preview_inspect_toggled(checked: bool) -> None:
            self._combo_preview_layer.setEnabled(bool(checked))
            try:
                self.settings.setValue("cbms_mv/preview_inspect_enabled", bool(checked))
            except Exception:
                pass
            if not checked:
                self._hide_preview_snap_bubble()

        self._chk_preview_inspect.toggled.connect(_on_preview_inspect_toggled)

        self._chk_preview_snap = QCheckBox("Snap:")
        self._chk_preview_snap.setCursor(Qt.PointingHandCursor)
        self._chk_preview_snap.setStyleSheet(f"font-size: 10px; color: {colors['text_secondary']}; border: none;")
        saved_snap_on = self.settings.value("cbms_mv/preview_snap_enabled", True, type=bool)
        self._chk_preview_snap.setChecked(bool(saved_snap_on))
        self._chk_preview_snap.setToolTip(
            "Snap moved points to the nearest point in the selected snap layer (within 15 px)"
        )
        controls_row.addWidget(self._chk_preview_snap)

        self._combo_preview_snap_layer = QComboBox()
        self._combo_preview_snap_layer.setFixedHeight(22)
        self._combo_preview_snap_layer.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._combo_preview_snap_layer.setStyleSheet(compact_combo_style)
        self._combo_preview_snap_layer.setToolTip(
            "Choose which point layer Move Point snaps to (defaults to *_bldg_point)"
        )
        self._combo_preview_snap_layer.addItem("Auto (*_bldg_point)", "__auto_bldg_point__")
        self._combo_preview_snap_layer.setEnabled(self._chk_preview_snap.isChecked())
        controls_row.addWidget(self._combo_preview_snap_layer, stretch=1)

        def _on_preview_snap_toggled(checked: bool) -> None:
            self._combo_preview_snap_layer.setEnabled(bool(checked))
            try:
                self.settings.setValue("cbms_mv/preview_snap_enabled", bool(checked))
            except Exception:
                pass
            if not checked:
                self._hide_preview_snap_bubble()

        self._chk_preview_snap.toggled.connect(_on_preview_snap_toggled)
        self._combo_preview_snap_layer.currentIndexChanged.connect(lambda _: self._hide_preview_snap_bubble())
        layout.addLayout(controls_row)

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
            canvas.installEventFilter(self)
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

        self._refresh_preview_layer_combo()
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
            main_lyr = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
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

        self._refresh_preview_snap_layer_combo(vec_layers)

    def _refresh_preview_snap_layer_combo(self, vec_layers: Optional[List[QgsVectorLayer]] = None) -> None:
        """Populate the Map View 'Snap Move' dropdown with available Point vector layers (defaulting to *_bldg_point)."""
        if not hasattr(self, "_combo_preview_snap_layer") or not is_valid_qobject(self._combo_preview_snap_layer):
            return
        combo = self._combo_preview_snap_layer
        prev_id = str(combo.currentData() or "__auto_bldg_point__")

        if vec_layers is None:
            proj = self.project if self.project else QgsProject.instance()
            vec_layers = []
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

        point_layers = [lyr for lyr in vec_layers if lyr.geometryType() == QgsWkbTypes.PointGeometry]
        auto_match = next(
            (lyr for lyr in point_layers if lyr.name().lower().endswith("_bldg_point")),
            next((lyr for lyr in point_layers if "bldg_point" in lyr.name().lower()), None),
        )
        auto_label = f"Auto (*_bldg_point → {auto_match.name()})" if auto_match else "Auto (*_bldg_point — not loaded)"

        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem(auto_label, "__auto_bldg_point__")
            for lyr in point_layers:
                combo.addItem(lyr.name(), lyr.id())
            idx = combo.findData(prev_id)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            combo.blockSignals(False)

    def _resolve_preview_snap_layer(self) -> Optional[QgsVectorLayer]:
        """Return the active Move Point snap target Point layer, or None if snapping is disabled/unavailable."""
        if not hasattr(self, "_chk_preview_snap") or not is_valid_qobject(self._chk_preview_snap):
            return None
        if not self._chk_preview_snap.isChecked():
            return None
        proj = self.project if self.project else QgsProject.instance()
        chosen_id = (
            str(self._combo_preview_snap_layer.currentData() or "__auto_bldg_point__").strip()
            if (hasattr(self, "_combo_preview_snap_layer") and is_valid_qobject(self._combo_preview_snap_layer))
            else "__auto_bldg_point__"
        )
        if chosen_id and chosen_id != "__auto_bldg_point__" and proj:
            lyr = proj.mapLayer(chosen_id)
            if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.geometryType() == QgsWkbTypes.PointGeometry:
                return lyr
            return None

        # Auto mode: find *_bldg_point point layer
        candidates: List[QgsVectorLayer] = []
        seen_ids = set()
        if self.iface and self.iface.mapCanvas():
            for lyr in self.iface.mapCanvas().layers():
                if (
                    isinstance(lyr, QgsVectorLayer)
                    and lyr.isValid()
                    and lyr.geometryType() == QgsWkbTypes.PointGeometry
                    and lyr.id() not in seen_ids
                ):
                    candidates.append(lyr)
                    seen_ids.add(lyr.id())
        if proj:
            for lyr in proj.mapLayers().values():
                if (
                    isinstance(lyr, QgsVectorLayer)
                    and lyr.isValid()
                    and lyr.geometryType() == QgsWkbTypes.PointGeometry
                    and lyr.id() not in seen_ids
                ):
                    candidates.append(lyr)
                    seen_ids.add(lyr.id())

        for lyr in candidates:
            if lyr.name().lower().endswith("_bldg_point"):
                return lyr
        for lyr in candidates:
            if "bldg_point" in lyr.name().lower():
                return lyr
        return None

    def _find_preview_snap_point(
        self,
        map_pt: Any,
        tol_px: float = 15.0,
    ) -> Tuple[Optional[QgsPointXY], Optional[str], Optional[int]]:
        """Find the nearest point in the configured snap layer within `tol_px` pixels of `map_pt` (in canvas CRS)."""
        canvas = getattr(self, "_preview_canvas", None)
        snap_layer = self._resolve_preview_snap_layer()
        if canvas is None or not is_valid_qobject(canvas) or not snap_layer or not snap_layer.isValid():
            return None, None, None

        proj = self.project if self.project else QgsProject.instance()
        tctx = proj.transformContext() if proj else QgsProject.instance().transformContext()
        dest_crs = canvas.mapSettings().destinationCrs()
        snap_crs = snap_layer.crs() if snap_layer.crs().isValid() else QgsCoordinateReferenceSystem("EPSG:4326")
        tol_dest = max(canvas.mapUnitsPerPixel() * float(tol_px), 1e-9)

        rect_dest = QgsRectangle(
            map_pt.x() - tol_dest,
            map_pt.y() - tol_dest,
            map_pt.x() + tol_dest,
            map_pt.y() + tol_dest,
        )
        search_rect = rect_dest
        xform_to_dest = None
        if dest_crs and dest_crs.isValid() and snap_crs != dest_crs:
            try:
                search_rect = QgsCoordinateTransform(dest_crs, snap_crs, tctx).transformBoundingBox(rect_dest)
                xform_to_dest = QgsCoordinateTransform(snap_crs, dest_crs, tctx)
            except Exception:
                return None, None, None

        best_pt: Optional[QgsPointXY] = None
        best_fid: Optional[int] = None
        best_dist_sq = tol_dest * tol_dest
        try:
            req = QgsFeatureRequest().setFilterRect(search_rect).setSubsetOfAttributes([])
            for cand in snap_layer.getFeatures(req):
                cg = cand.geometry()
                if not cg or cg.isEmpty():
                    continue
                cg_dest = QgsGeometry(cg)
                if xform_to_dest is not None:
                    cg_dest.transform(xform_to_dest)
                if cg_dest.isMultipart():
                    pts = cg_dest.asMultiPoint()
                    if not pts:
                        continue
                    cpt = pts[0]
                else:
                    cpt = cg_dest.asPoint()
                d_sq = (cpt.x() - map_pt.x()) ** 2 + (cpt.y() - map_pt.y()) ** 2
                if d_sq <= best_dist_sq:
                    best_dist_sq = d_sq
                    best_pt = QgsPointXY(cpt.x(), cpt.y())
                    best_fid = cand.id()
        except Exception:
            return None, None, None

        if best_pt is not None:
            return best_pt, snap_layer.name(), best_fid
        return None, None, None

    def _resolve_preview_inspect_layer(self) -> Optional[QgsVectorLayer]:
        """Return the vector layer chosen in the 'Inspect Layer' dropdown (or Auto active/main layer)."""
        proj = self.project if self.project else QgsProject.instance()
        if hasattr(self, "_combo_preview_layer") and is_valid_qobject(self._combo_preview_layer):
            chosen_id = str(self._combo_preview_layer.currentData() or "").strip()
            if chosen_id and proj:
                lyr = proj.mapLayer(chosen_id)
                if isinstance(lyr, QgsVectorLayer) and lyr.isValid() and lyr.isSpatial():
                    return lyr
        if self._preview_last_target and self._preview_last_target[0] and self._preview_last_target[0].isValid():
            return self._preview_last_target[0]
        if hasattr(self, "_get_or_load_main_building_layer"):
            return self._get_or_load_main_building_layer()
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

        # Flash the focused point in Map View right after the canvas finishes redrawing
        def _do_preview_flash(c=self._preview_canvas, lyr=source_layer, f_id=feat.id()):
            try:
                if c is not None and is_valid_qobject(c) and lyr and lyr.isValid():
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

        QTimer.singleShot(150, _do_preview_flash)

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
                        "Move Point active — click on the Map View to relocate the selected point and update lon/lat."
                    )
        else:
            if self._preview_pan_tool is not None:
                canvas.setMapTool(self._preview_pan_tool)
            canvas.unsetCursor()
            if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
                self.lbl_footer_status.setText("Move Point deactivated — returned to Pan mode.")

    def _on_preview_move_point_clicked(self, map_pt: Any, button: Any) -> None:
        """Move the currently focused feature to the clicked point in Map View and sync lon/lat columns."""
        if not is_valid_qobject(self):
            return
        if button != Qt.LeftButton:
            return
        btn_move = getattr(self, "_btn_preview_move_point", None)
        if btn_move is None or not is_valid_qobject(btn_move) or not btn_move.isChecked():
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

        # Apply Move Point snapping (defaults to *_bldg_point if enabled)
        snapped_pt, snap_lyr_name, snap_fid = self._find_preview_snap_point(map_pt, tol_px=15.0)
        if snapped_pt is not None:
            map_pt = snapped_pt

        # Transform clicked (or snapped) point to source_layer CRS (for geometry) and WGS84 (for lon/lat attributes)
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
                    if err_layer and err_layer.isValid():
                        chk_it = tbl.item(row_i, 0)
                        err_fid = chk_it.data(Qt.UserRole + 3) if chk_it is not None else None
                        if err_fid is not None:
                            try:
                                err_fid_int = int(err_fid)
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
                    tbl.setProperty("is_populating", True)
                    try:
                        for c_idx in range(1, tbl.columnCount()):
                            h_it = tbl.horizontalHeaderItem(c_idx)
                            c_low = h_it.text().strip().lower() if h_it else ""
                            cell = tbl.item(row_i, c_idx)
                            if cell is None:
                                continue
                            if c_low in ("sf_longitude", "longitude", "longitud", "x_geometry"):
                                cell.setText(new_lon_str)
                                self._style_table_cell(cell, "modified")
                            elif c_low in ("sf_latitude", "latitude", "latitud", "y_geometry"):
                                cell.setText(new_lat_str)
                                self._style_table_cell(cell, "modified")
                    finally:
                        tbl.setProperty("is_populating", prev_pop)

                    if tbl is getattr(self, "_recenter_table", None):
                        self._mark_recenter_row_state(row_i, "Moved")
                        u_item = tbl.item(row_i, 2)
                        u_str = u_item.text().strip() if u_item is not None else ""
                        if not hasattr(self, "_recenter_moved_coords"):
                            self._recenter_moved_coords = {}
                        self._recenter_moved_coords[int(feat.id())] = (u_str, new_lon_str, new_lat_str)
        finally:
            self._suppress_dirty_ui_refresh = prev_suppress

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
                f"FID #{feat.id()} • ({new_lon_str}, {new_lat_str}) • Moved (Press Ctrl+S to save)"
            )
        if hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            snap_note = f" [snapped to {snap_lyr_name} #{snap_fid}]" if snap_lyr_name else ""
            self.lbl_footer_status.setText(
                f"Moved FID #{feat.id()} to ({new_lon_str}, {new_lat_str}){snap_note} and updated lon/lat (Press Ctrl+S to save)"
            )
        self._mark_unsaved_table_edit()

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

        # Flash the feature right after the canvas finishes redrawing the zoomed extent
        def _do_flash(c=canvas, lyr=source_layer, fid=feat.id()):
            try:
                if c and lyr and lyr.isValid():
                    c.flashFeatureIds(
                        lyr,
                        [fid],
                        QColor(255, 0, 0, 220),
                        QColor(255, 255, 0, 0),
                        5,
                        350,
                    )
            except Exception:
                pass

        QTimer.singleShot(150, _do_flash)

    def eventFilter(self, obj, event):
        """Hide the Map View snap bubble immediately when the cursor leaves the Map View canvas."""
        if obj is getattr(self, "_preview_canvas", None) and event.type() in (QEvent.Leave, QEvent.Hide):
            self._hide_preview_snap_bubble()
        return super().eventFilter(obj, event)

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

        # When Move Point mode is active, show live snap ring for the Move Point snap target instead of inspect bubble
        btn_move = getattr(self, "_btn_preview_move_point", None)
        if btn_move is not None and is_valid_qobject(btn_move) and btn_move.isChecked():
            if hasattr(self, "_preview_bubble") and self._preview_bubble is not None and is_valid_qobject(self._preview_bubble):
                self._preview_bubble.hide()
            snapped_pt, _, _ = self._find_preview_snap_point(map_pt, tol_px=15.0)
            if self._preview_rb_snap is not None and is_valid_qobject(self._preview_rb_snap):
                self._preview_rb_snap.reset(QgsWkbTypes.PointGeometry)
                if snapped_pt is not None:
                    self._preview_rb_snap.setToGeometry(QgsGeometry.fromPointXY(snapped_pt), None)
            return

        # Respect Inspect toggle — hide hover tooltip bubble when turned off
        chk_inspect = getattr(self, "_chk_preview_inspect", None)
        if chk_inspect is not None and is_valid_qobject(chk_inspect) and not chk_inspect.isChecked():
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

        # Find nearest point within 12 px (or polygon containing cursor)
        best_feat = None
        best_geom_dest = None
        best_dist_sq = tol_dest * tol_dest
        cursor_geom_dest = QgsGeometry.fromPointXY(map_pt)
        try:
            req = QgsFeatureRequest().setFilterRect(search_rect)
            for cand in source_layer.getFeatures(req):
                cg = cand.geometry()
                if not cg or cg.isEmpty():
                    continue
                cg_dest = QgsGeometry(cg)
                if xform_to_dest is not None:
                    cg_dest.transform(xform_to_dest)
                if is_poly_layer:
                    if cg_dest.contains(cursor_geom_dest) or cg_dest.intersects(cursor_geom_dest):
                        best_feat = cand
                        best_geom_dest = cursor_geom_dest
                        break
                else:
                    if cg_dest.type() != QgsWkbTypes.PointGeometry:
                        cpt = cg_dest.centroid().asPoint()
                    elif cg_dest.isMultipart():
                        mpts = cg_dest.asMultiPoint()
                        if not mpts:
                            continue
                        cpt = mpts[0]
                    else:
                        cpt = cg_dest.asPoint()
                    d_sq = (cpt.x() - map_pt.x()) ** 2 + (cpt.y() - map_pt.y()) ** 2
                    if d_sq <= best_dist_sq:
                        best_dist_sq = d_sq
                        best_feat = cand
                        best_geom_dest = cg_dest
        except Exception:
            self._hide_preview_snap_bubble()
            return

        if best_feat is None or best_geom_dest is None:
            self._hide_preview_snap_bubble()
            return

        # Lock 12px snap ring onto exact point geometry (for point/line layers)
        if self._preview_rb_snap is not None and is_valid_qobject(self._preview_rb_snap):
            self._preview_rb_snap.reset(QgsWkbTypes.PointGeometry)
            if not is_poly_layer:
                self._preview_rb_snap.setToGeometry(best_geom_dest, None)

        # Build floating bubble HTML only when snapped feature changes (zero lag while hovering same feature)
        snap_key = (source_layer.id(), best_feat.id())
        if snap_key != self._preview_last_snap_key and self._preview_bubble_lbl is not None:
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
                if best_geom_dest.type() != QgsWkbTypes.PointGeometry:
                    spt = best_geom_dest.centroid().asPoint()
                elif best_geom_dest.isMultipart():
                    mpts = best_geom_dest.asMultiPoint()
                    spt = mpts[0] if mpts else map_pt
                else:
                    spt = best_geom_dest.asPoint()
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
        """Safely stop preview rendering and release rubber bands before dialog destruction."""
        try:
            if hasattr(self, "_preview_timer") and self._preview_timer:
                self._preview_timer.stop()
            if hasattr(self, "_preview_hover_timer") and self._preview_hover_timer:
                self._preview_hover_timer.stop()
            self._hide_preview_snap_bubble()
            for rb_name in ("_preview_rb_selected", "_preview_rb_ring", "_preview_rb_nearby", "_preview_rb_snap"):
                rb = getattr(self, rb_name, None)
                if rb is not None and is_valid_qobject(rb):
                    rb.reset(QgsWkbTypes.PointGeometry)
            if hasattr(self, "_preview_canvas") and self._preview_canvas and is_valid_qobject(self._preview_canvas):
                self._preview_canvas.stopRendering()
                self._preview_canvas.setRenderFlag(False)
                self._preview_canvas.setLayers([])
            self._preview_last_target = None
        except Exception:
            pass

    def _load_custom_rule_order(self) -> List[str]:
        """Load user-customized rule sort order from QgsSettings (empty list = built-in default)."""
        try:
            raw = self.settings.value("cbms_mv/custom_rule_order", "", type=str)
            if raw:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
        return []

    def _save_custom_rule_order(self, order: List[str]) -> None:
        """Persist user-customized rule sort order to QgsSettings (empty list clears override)."""
        try:
            if order:
                self.settings.setValue("cbms_mv/custom_rule_order", json.dumps(order))
            else:
                self.settings.remove("cbms_mv/custom_rule_order")
            self.settings.sync()
        except Exception:
            pass

    def _open_custom_sort_order_dialog(
        self,
        execution_summary: List[Dict[str, Any]],
        table: QTableWidget,
        combo_sort: QComboBox,
    ) -> None:
        """Open a dialog allowing users to drag-and-drop or reorder the Default rule sort order."""
        colors = self._get_theme_colors()
        dlg = QDialog(self)
        dlg.setWindowTitle("Customize Default Sort Order")
        dlg.setMinimumSize(560, 480)
        dlg.setStyleSheet(f"""
            QDialog {{
                background-color: {colors['dialog_bg']};
                color: {colors['text_primary']};
            }}
            QLabel {{
                color: {colors['text_primary']};
            }}
            QListWidget {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
                padding: 4px;
                font-size: 11px;
            }}
            QListWidget::item {{
                padding: 6px 8px;
                border-radius: 4px;
            }}
            QListWidget::item:selected {{
                background-color: {colors['selected_item_bg']};
                color: {colors['selected_item_text']};
            }}
            QPushButton {{
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                border-color: {colors['border_focus']};
            }}
        """)

        main_lay = QVBoxLayout(dlg)
        main_lay.setContentsMargins(14, 14, 14, 14)
        main_lay.setSpacing(10)

        hint_lbl = QLabel(
            "Drag and drop rules (or use the buttons) to set your preferred priority order.\n"
            "Flagged checks still appear above Clean checks, ordered by this list."
        )
        hint_lbl.setStyleSheet(f"color: {colors['text_secondary']}; font-size: 11px;")
        hint_lbl.setWordWrap(True)
        main_lay.addWidget(hint_lbl)

        body_row = QHBoxLayout()
        body_row.setSpacing(10)

        list_widget = QListWidget()
        list_widget.setDragDropMode(QAbstractItemView.InternalMove)
        list_widget.setDefaultDropAction(Qt.MoveAction)
        list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        list_widget.setAlternatingRowColors(True)

        # Build rule metadata from execution_summary + discovered rules
        rule_name_map: Dict[str, str] = {}
        for r in getattr(self, "_rules", []):
            if isinstance(r, dict) and r.get("id"):
                rule_name_map[r["id"]] = r.get("name", "")
        for s in execution_summary:
            vid = s.get("id", "")
            if vid and vid not in rule_name_map:
                rule_name_map[vid] = s.get("name", "")

        all_ids = list(rule_name_map.keys())
        current_custom = self._load_custom_rule_order()

        def _populate_list(order_list: Optional[List[str]]) -> None:
            list_widget.clear()
            sorted_ids = sorted(
                all_ids,
                key=lambda vid: get_rule_workflow_info(vid, flags=1, custom_order=order_list)[0],
            )
            for idx, vid in enumerate(sorted_ids, start=1):
                _, default_phase = get_rule_workflow_info(vid, flags=1)
                rname = rule_name_map.get(vid, "")
                label = f"{idx:02d}.  {vid}" + (f"  —  {rname}" if rname and rname != vid else "")
                it = QListWidgetItem(label)
                it.setData(Qt.UserRole, vid)
                it.setToolTip(f"Rule: {vid}\nBuilt-in Default: {default_phase}")
                list_widget.addItem(it)

        def _renumber_items() -> None:
            for i in range(list_widget.count()):
                it = list_widget.item(i)
                vid = it.data(Qt.UserRole)
                rname = rule_name_map.get(vid, "")
                it.setText(f"{i + 1:02d}.  {vid}" + (f"  —  {rname}" if rname and rname != vid else ""))

        _populate_list(current_custom if current_custom else None)
        list_widget.model().rowsMoved.connect(lambda *args: _renumber_items())
        body_row.addWidget(list_widget, 1)

        # Side reorder buttons
        btn_col = QVBoxLayout()
        btn_col.setSpacing(6)
        btn_top = QPushButton("Move to Top")
        btn_up = QPushButton("Move Up")
        btn_down = QPushButton("Move Down")
        btn_bottom = QPushButton("Move to Bottom")
        btn_reset = QPushButton("Reset to Default")

        def _move_selected(delta: Optional[int], to_edge: Optional[str] = None) -> None:
            row_idx = list_widget.currentRow()
            count = list_widget.count()
            if row_idx < 0 or count <= 1:
                return
            if to_edge == "top":
                new_idx = 0
            elif to_edge == "bottom":
                new_idx = count - 1
            else:
                new_idx = max(0, min(count - 1, row_idx + (delta or 0)))
            if new_idx == row_idx:
                return
            item = list_widget.takeItem(row_idx)
            list_widget.insertItem(new_idx, item)
            list_widget.setCurrentRow(new_idx)
            _renumber_items()

        btn_top.clicked.connect(lambda: _move_selected(None, to_edge="top"))
        btn_up.clicked.connect(lambda: _move_selected(-1))
        btn_down.clicked.connect(lambda: _move_selected(1))
        btn_bottom.clicked.connect(lambda: _move_selected(None, to_edge="bottom"))

        state = {"reset_to_default": False}

        def _on_reset() -> None:
            state["reset_to_default"] = True
            _populate_list(None)

        btn_reset.clicked.connect(_on_reset)
        list_widget.model().rowsMoved.connect(lambda *args: state.__setitem__("reset_to_default", False))
        for b in (btn_top, btn_up, btn_down, btn_bottom):
            b.clicked.connect(lambda: state.__setitem__("reset_to_default", False))

        btn_col.addWidget(btn_top)
        btn_col.addWidget(btn_up)
        btn_col.addWidget(btn_down)
        btn_col.addWidget(btn_bottom)
        btn_col.addSpacing(12)
        btn_col.addWidget(btn_reset)
        btn_col.addStretch()
        body_row.addLayout(btn_col)
        main_lay.addLayout(body_row, 1)

        # Bottom Save / Cancel buttons
        footer_row = QHBoxLayout()
        footer_row.addStretch()
        btn_cancel = QPushButton("Cancel")
        btn_save = QPushButton("Save && Apply")
        btn_save.setStyleSheet(f"""
            QPushButton {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                border: none;
                border-radius: 4px;
                padding: 6px 16px;
                font-size: 11px;
                font-weight: 600;
            }}
        """)
        btn_cancel.clicked.connect(dlg.reject)
        btn_save.clicked.connect(dlg.accept)
        footer_row.addWidget(btn_cancel)
        footer_row.addWidget(btn_save)
        main_lay.addLayout(footer_row)

        if dlg.exec_() != QDialog.Accepted:
            return

        if state["reset_to_default"]:
            new_order: List[str] = []
        else:
            new_order = [
                list_widget.item(i).data(Qt.UserRole)
                for i in range(list_widget.count())
                if list_widget.item(i) and list_widget.item(i).data(Qt.UserRole)
            ]

        self._save_custom_rule_order(new_order)

        # Immediately recalculate Workflow Rank column (col 7) and re-sort table
        summary_status_map = {s.get("id", ""): s.get("status", "") for s in execution_summary}
        table.setSortingEnabled(False)
        for r in range(table.rowCount()):
            id_item = table.item(r, 2)
            flag_item = table.item(r, 5)
            rank_item = table.item(r, 7)
            if not (id_item and flag_item and rank_item):
                continue
            vid = id_item.data(Qt.UserRole) or id_item.text()
            f_cnt = int(flag_item.data(Qt.UserRole) or 0)
            st_str = summary_status_map.get(vid, "")
            wf_rank, wf_phase = get_rule_workflow_info(
                vid, flags=f_cnt, status=st_str, custom_order=new_order or None
            )
            rank_item.setText(str(wf_rank))
            rank_item.setData(Qt.UserRole, int(wf_rank))
            id_item.setToolTip(f"Validation ID: {vid}\nWorkflow Priority: {wf_phase}")
        table.setSortingEnabled(True)

        combo_sort.setItemText(0, "Sort: Default (Custom)" if new_order else "Sort: Default")
        combo_sort.setCurrentIndex(0)
        table.sortItems(7, Qt.AscendingOrder)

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
        self._create_kpi_card(kpi_row, "Total Inconsistencies", f"{total_flags:,}", kpi_colors["total"], on_click=lambda: combo_sort.setCurrentIndex(1))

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

        # 4. Quick Sort Helper Combo + Customize Order Button
        custom_rule_order = self._load_custom_rule_order()
        combo_sort = QComboBox()
        combo_sort.addItem("Sort: Default (Custom)" if custom_rule_order else "Sort: Default", (7, Qt.AscendingOrder))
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

        btn_customize_sort = QToolButton()
        btn_customize_sort.setText("Customize Order")
        btn_customize_sort.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        btn_customize_sort.setCursor(Qt.PointingHandCursor)
        sort_cfg_icon = QgsApplication.getThemeIcon("mActionOptions.svg")
        if not sort_cfg_icon.isNull():
            btn_customize_sort.setIcon(sort_cfg_icon)
            btn_customize_sort.setIconSize(QSize(14, 14))
        btn_customize_sort.setToolTip("Customize the Default rule sort order (drag & drop, saved across sessions)")
        btn_customize_sort.setStyleSheet(f"""
            QToolButton {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                padding: 4px 8px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
            }}
            QToolButton:hover {{
                border-color: {colors['border_focus']};
            }}
        """)
        filter_bar.addWidget(btn_customize_sort)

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
            "Inconsistencies Flagged",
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
                custom_order=custom_rule_order or None,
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
            wf_rank, wf_phase = get_rule_workflow_info(
                val_id, flags=flags, status=status, custom_order=custom_rule_order or None
            )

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
        btn_customize_sort.clicked.connect(
            lambda: self._open_custom_sort_order_dialog(execution_summary, table, combo_sort)
        )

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

        icons_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "icons"))

        def _load_fix_icon(filename: str, fallback_theme: str) -> QIcon:
            svg_path = os.path.join(icons_dir, filename)
            if os.path.exists(svg_path):
                ic_obj = QIcon(svg_path)
                if not ic_obj.isNull():
                    return ic_obj
            return QgsApplication.getThemeIcon(fallback_theme)

        # Standardized icons by target dataset:
        #   Map (Green)           -> GeoJSON layer changes
        #   Data (Blue)           -> CSV datafile changes
        #   Map + Data (Split)    -> GeoJSON or CSV depending on chosen column
        #   Delete (Red)          -> Exception: Delete / Deduplicate
        #   Justification (Amber) -> Exception: Add Justification
        map_fix_ic = _load_fix_icon("fix_map.svg", "mActionCapturePoint.svg")
        data_fix_ic = _load_fix_icon("fix_data.svg", "mActionShowTable.svg")
        both_fix_ic = _load_fix_icon("fix_both.svg", "mActionCalculateField.svg")
        del_fix_ic = _load_fix_icon("fix_delete.svg", "mActionDeleteSelected.svg")
        just_fix_ic = _load_fix_icon("fix_justification.svg", "mActionEditCopy.svg")

        actions_catalog = [
            ("concatenate_ea_geocode", "Concatenate the ea_geocode", map_fix_ic),
            ("delete_selected_features", "Delete selected features", del_fix_ic),
            ("generate_point_geometry", "Generate point geometry", map_fix_ic),
            ("deduplicate_features", "Delete duplicate features (retain one)", del_fix_ic),
            ("concatenate_bsn_geoid", "Concatenate the bsn_geoid", map_fix_ic),
            ("copy_geometry_to_coordinates", "Copy the geometry and paste it into the longitude and latitude columns", map_fix_ic),
            ("update_datafiles_coordinates", "Update Datafile's Coordinates", data_fix_ic),
            ("update_point_geometry", "Update point geometry using sf_longitude and sf_latitude", map_fix_ic),
            ("update_values_by_expression", "Update Values by Expression", both_fix_ic),
            ("add_justification", "Add Justification", just_fix_ic),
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

    # -----------------------------------------------------------------------
    # Process: Table In-Place Cell Editing & Feature Lookup
    # -----------------------------------------------------------------------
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

    # -----------------------------------------------------------------------
    # Process: Table Selection & Batch Toolbar Actions
    # -----------------------------------------------------------------------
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

        self._start_process_progress("Marking selected features as deleted...", maximum=100, initial=20)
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
            btn_actions.setText("Actions")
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

        self._start_process_progress("Checking and removing duplicates...", maximum=100, initial=20)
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

            target_rows.append(r)
            if _has_id(e_id):
                target_err_fids.append(e_id)

            dedup_key = ukey if ukey else f"row_{r}"
            if dedup_key in seen_keys:
                return
            seen_keys.add(dedup_key)

            if spatial_fid is not None:
                target_fids.append(spatial_fid)
            elif not best_uuid and _has_id(best_fid):
                target_fids.append(best_fid)
            else:
                target_fids.append(None)
            target_uuids.append(best_uuid)

        for r in range(table.rowCount()):
            item0 = table.item(r, 0)
            if item0 and item0.checkState() == Qt.Checked:
                _collect_row_target(r, item0)

        if not target_rows:
            # Fallback: if no checkboxes are ticked, check if rows are highlighted / selected via selectionModel
            if hasattr(table, "selectionModel") and table.selectionModel():
                sel_rows = sorted(set(idx.row() for idx in table.selectionModel().selectedRows()))
                for r in sel_rows:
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

        if not res.get("success"):
            self._finish_process_progress()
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

            layer_field_idx_map: Dict[str, int] = (
                {f.name(): idx for idx, f in enumerate(layer.fields())}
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
                                # Also update result layer
                                f_idx = layer_field_idx_map.get(fname, -1)
                                if f_idx != -1:
                                    layer.changeAttributeValue(target_layer_fid, f_idx, new_text)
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

    # -----------------------------------------------------------------------
    # Process: Soft Delete & Status Synchronization (Delegated to cbms_mv_fix)
    # -----------------------------------------------------------------------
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

    # -----------------------------------------------------------------------
    # Process: Unsaved Dirty State & Contextual Save/Discard Synchronization
    # -----------------------------------------------------------------------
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

    # -----------------------------------------------------------------------
    # Process: Data Persistence, Save & Discard Confirmation
    # -----------------------------------------------------------------------
    def _on_shortcut_save(self):
        """Handle Ctrl+S shortcut, strictly scoped to this dialog window and its child controls."""
        if not self.isActiveWindow():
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

        self._start_process_progress("Saving changes to disk...", maximum=100, initial=15)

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

        self._update_process_progress(55, "Saving Form 2 data...")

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
        self._update_process_progress(85, saved_msg)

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

    # -----------------------------------------------------------------------
    # Process: Single-Check Validation Re-run & Live Refresh
    # -----------------------------------------------------------------------
    def _rerun_validation_check(
        self,
        val_id: str,
        saved_msg: str = "",
        trigger_full_rerun_on_clean: bool = False,
    ):
        """
        Execute a single validation rule using fresh disk data and update its
        corresponding tab in the Results Workspace as well as the Summary Overview.
        """
        form2_path = self.file_form2.filePath().strip()
        points_path = self.file_points.filePath().strip()
        base_path = self.file_base.filePath().strip()
        satellite_path = self.file_satellite.filePath().strip() if hasattr(self, "file_satellite") else ""

        if not form2_path or not os.path.exists(form2_path):
            self.lbl_footer_status.setText(f"{saved_msg} (Could not re-check: Form 2 file is missing)")
            return
        if not points_path or not os.path.exists(points_path):
            self.lbl_footer_status.setText(f"{saved_msg} (Could not re-check: Building Points file is missing)")
            return

        rule = next((r for r in self._rules if r["id"] == val_id), None)
        if not rule:
            rule = {"id": val_id, "name": val_id.replace("_", " ").title(), "has_base": False}

        if rule.get("has_base") and (not base_path or not os.path.exists(base_path)):
            self.lbl_footer_status.setText(f"{saved_msg} (Could not re-check: Base Layers file is required)")
            return

        reg_id = f"gmd_pipeline:{val_id}"
        is_registered = QgsApplication.processingRegistry().algorithmById(reg_id) is not None
        alg = self._get_algorithm_instance(val_id)
        if not is_registered and not alg:
            self.lbl_footer_status.setText(f"{saved_msg} (Could not start check '{val_id}')")
            return

        alg_target = alg if alg is not None else reg_id

        self._start_process_progress(f"Re-checking '{val_id}'...", maximum=100, initial=20)

        params = {
            "INPUT_DATA": form2_path,
            "INPUT_LAYER": points_path,
            "OUTPUT": "TEMPORARY_OUTPUT",
        }
        if base_path:
            params["BASE_LAYER"] = base_path

        param_defs = [p.name() for p in alg.parameterDefinitions()] if alg else []
        if "OUTPUT_ERRORS" in param_defs:
            params["OUTPUT_ERRORS"] = "TEMPORARY_OUTPUT"
        if "OPEN_FOR_EDITING" in param_defs:
            params["OPEN_FOR_EDITING"] = False

        feedback = ProcessingFeedbackBridge(self._log_info, self._log_warning, self._log_error)
        try:
            feedback.progressChanged.connect(
                lambda p: self._update_process_progress(20 + int(float(p) * 0.70))
            )
        except Exception:
            pass
        self._log_step("RERUN", f"Re-running validation check '{val_id}' after saving changes...")

        try:
            result = processing.run(alg_target, params, context=self.context, feedback=feedback)
            self._update_process_progress(92, f"Refreshing results for '{val_id}'...")
        except Exception as exc:
            self._log_error(f"Execution error re-running '{val_id}': {exc}")
            QMessageBox.critical(
                self,
                "Re-check Failed",
                f"{saved_msg}\n\nSomething went wrong while re-checking '{val_id}':\n{exc}",
            )
            return

        # Retrieve output layer
        out_dest = result.get("OUTPUT")
        out_layer = None
        if out_dest:
            if isinstance(out_dest, QgsVectorLayer):
                out_layer = out_dest
            elif isinstance(out_dest, str):
                proj = self.project if self.project else QgsProject.instance()
                out_layer = QgsProcessingUtils.mapLayerFromString(out_dest, self.context)
                if not out_layer and proj:
                    out_layer = proj.mapLayer(out_dest)
                if not out_layer and os.path.exists(out_dest):
                    out_layer = QgsVectorLayer(out_dest, val_id, "ogr")

        if out_layer and out_layer.isValid():
            new_count = self._count_layer_flagged_features(val_id, out_layer)
        else:
            new_count = 0
            out_layer = QgsVectorLayer("none", val_id, "memory")

        # If saving resolved all remaining issues for this rule, re-run full validation
        # so the Summary Overview reflects updated counts across all enabled checks.
        if new_count == 0 and trigger_full_rerun_on_clean:
            if getattr(self, "_active_review_dock", None):
                dock = self._active_review_dock
                if getattr(dock, "val_id", None) in (None, val_id):
                    self._active_review_dock = None
                    try:
                        try:
                            dock.dock_closed.disconnect(self._on_review_dock_closed)
                        except Exception:
                            pass
                        dock.parent_dialog = None
                        dock.close()
                    except Exception:
                        pass

            self._log_success(
                f"'{val_id}' re-run complete: 0 flagged issues! Re-running full validation to refresh summary..."
            )
            self.lbl_footer_status.setText(
                f"'{val_id}' has 0 remaining issues. Re-running full validation to update summary..."
            )
            QApplication.processEvents()
            self.run_validation(
                auto_rerun=True,
                resolved_val_id=val_id,
                saved_msg=saved_msg,
            )
            return

        # Update result layers dictionary
        self._result_layers[val_id] = {
            "layer": out_layer,
            "rule": rule,
            "count": new_count,
        }

        # Update execution summary entry
        found_in_summary = False
        for s_entry in self._execution_summary:
            if s_entry["id"] == val_id:
                s_entry["features_flagged"] = new_count
                s_entry["status"] = "Flagged" if new_count > 0 else "Passed"
                found_in_summary = True
                break
        if not found_in_summary:
            self._execution_summary.append({
                "id": val_id,
                "name": rule["name"],
                "status": "Flagged" if new_count > 0 else "Passed",
                "features_flagged": new_count,
            })

        # Update KPI scorecards
        total_flagged = sum(item["count"] for item in self._result_layers.values())
        self.lbl_kpi_flagged.setText(f"{total_flagged:,}")
        flagged_layers = sum(1 for item in self._result_layers.values() if item["count"] > 0)
        self.lbl_kpi_layers.setText(str(flagged_layers))

        # Update QGIS Canvas Layer if canvas loading is enabled
        proj = self.project if self.project else QgsProject.instance()
        if proj and self.should_load_canvas:
            # Remove old layer for this val_id if present
            matching_ids = [
                l.id() for l in proj.mapLayers().values()
                if l.name().startswith(f"{val_id} (") or l.name() == val_id
            ]
            if matching_ids:
                proj.removeMapLayers(matching_ids)

            # If new issues exist, load updated layer into group or project
            if new_count > 0 and out_layer.isValid():
                out_layer.setName(f"{val_id} ({new_count})")
                if self.should_group_layers:
                    grp = self._get_or_create_layer_group("2027 CBMS MV Results")
                    proj.addMapLayer(out_layer, False)
                    grp.addLayer(out_layer)
                else:
                    proj.addMapLayer(out_layer)

            if self.iface:
                self.iface.mapCanvas().refresh()

        # Update Results Workspace (rebuilds Two-tier Category Tabs & Summary Scorecard, then jumps to check)
        self._populate_results_workspace(self._execution_summary, self._result_layers)
        self._jump_to_result_tab(val_id)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        self._finish_process_progress()

        # User feedback
        if new_count == 0:
            self._log_success(f"'{val_id}' re-run complete: 0 flagged issues! All issues resolved.")
            self.lbl_footer_status.setText(f"Check '{val_id}': no issues left.")
            QMessageBox.information(
                self,
                "All Issues Resolved",
                f"{saved_msg}\n\n"
                f"Re-checked '{val_id}':\n"
                f"No issues found. Everything for this check is now correct.",
            )
        else:
            status_prefix = "Changes discarded" if (saved_msg and "discarded" in saved_msg.lower()) else "Changes saved"
            self.lbl_footer_status.setText(f"{status_prefix} • '{val_id}': {new_count:,} issue(s) left.")
            QMessageBox.information(
                self,
                "Re-check Complete",
                f"{saved_msg}\n\n"
                f"Re-checked '{val_id}':\n"
                f"{new_count:,} record(s) still need fixing.",
            )

    # -----------------------------------------------------------------------
    # Process: Table Navigation, Row Zoom & CSV Export
    # -----------------------------------------------------------------------
    def _on_table_row_clicked(
        self,
        layer: QgsVectorLayer,
        table: QTableWidget,
        row: int,
        col: Optional[int] = None,
        combo_actions: Optional[QComboBox] = None,
        btn_update_selected: Optional[QPushButton] = None,
    ):
        """Zoom and flash canvas feature when clicking any table row, and sync checkbox if data cell clicked."""
        if col is not None and col > 0:
            self._sync_row_checkbox_with_selection(
                layer, table, row, combo_actions=combo_actions, btn_update_selected=btn_update_selected, from_header=False
            )
            return

        item0 = table.item(row, 0)
        if not item0:
            return
        target_fid = item0.data(Qt.UserRole)
        sf_fid = item0.data(Qt.UserRole + 6)
        map_uuid = item0.data(Qt.UserRole + 1)
        err_fid = item0.data(Qt.UserRole + 3)

        main_layer = self._get_or_load_main_building_layer()
        target_layer = main_layer if (main_layer and main_layer.isValid()) else layer

        if not target_layer or not target_layer.isValid():
            return

        feat = None
        if target_layer == main_layer:
            # Zoom by sf_fid when available; otherwise (CSV-only outputs without sf_fid) match strictly by map_uuid
            feat = self._find_main_feature(main_layer, fid=sf_fid, map_uuid=map_uuid)
            if not feat:
                try:
                    main_layer.removeSelection()
                except Exception:
                    pass
                if layer and layer.isValid() and layer.isSpatial() and err_fid is not None:
                    target_layer = layer
                    feat = layer.getFeature(int(err_fid))
                else:
                    uuid_info = f" (UUID: {map_uuid})" if map_uuid else ""
                    msg = f"No matching point found in '{main_layer.name()}' for FID #{target_fid}{uuid_info}"
                    self.lbl_footer_status.setText(msg)
                    QMessageBox.information(
                        self,
                        "Point Not Found",
                        f"{msg}.\n\nCannot zoom to its location.",
                    )
                    return
        elif layer and layer.isValid() and err_fid is not None:
            feat = layer.getFeature(int(err_fid))

        if not feat or not feat.isValid():
            QMessageBox.information(
                self,
                "Point Not Found",
                f"Could not find a matching point for FID #{target_fid} to zoom to.",
            )
            return

        if feat and feat.isValid():
            self._preview_last_row_ctx = (layer, table, row)
            has_geom = target_layer.isSpatial() and feat.hasGeometry() and not feat.geometry().isEmpty()
            if not has_geom:
                msg = f"Record FID #{sf_fid if sf_fid is not None else target_fid} has no valid geometry to zoom to."
                self.lbl_footer_status.setText(msg)
                QMessageBox.information(self, "Cannot Zoom to Point", msg)
                return

            if self._is_builtin_map_view_visible():
                self._schedule_feature_preview(target_layer, feat)
                self.lbl_footer_status.setText(f"Focused feature FID #{sf_fid if sf_fid is not None else target_fid} in Map View")
                return

            if not self.iface:
                return
            try:
                self.iface.setActiveLayer(target_layer)
                target_layer.selectByIds([feat.id()])
                if target_layer.isSpatial():
                    self._zoom_main_canvas_to_feature(target_layer, feat)
                self.lbl_footer_status.setText(
                    f"Zoomed to feature FID #{sf_fid if sf_fid is not None else target_fid} in '{target_layer.name()}'"
                )
            except Exception as exc:
                self.lbl_footer_status.setText(f"Could not zoom to feature: {exc}")

    def _on_vertical_header_section_clicked(
        self,
        layer: QgsVectorLayer,
        table: QTableWidget,
        row_idx: int,
        combo_actions: Optional[QComboBox] = None,
        btn_update_selected: Optional[QPushButton] = None,
    ):
        """When user clicks a row number in the vertical header, sync checkbox with selection and zoom."""
        self._sync_row_checkbox_with_selection(
            layer, table, row_idx, combo_actions=combo_actions, btn_update_selected=btn_update_selected, from_header=True
        )

    def _sync_row_checkbox_with_selection(
        self,
        layer: QgsVectorLayer,
        table: QTableWidget,
        row_idx: int,
        combo_actions: Optional[QComboBox] = None,
        btn_update_selected: Optional[QPushButton] = None,
        from_header: bool = False,
    ):
        """
        Synchronize row checkbox with selection.
        If Shift or Ctrl is NOT held for multi-selection, unchecks all other rows and checks the selected row.
        If Shift or Ctrl IS held (or multiple rows are selected), checks all selected rows together.
        """
        if not is_valid_qobject(self) or not is_valid_qobject(table) or table.property("is_populating"):
            return

        item0 = table.item(row_idx, 0)
        if not item0:
            return

        modifiers = QApplication.keyboardModifiers() if QApplication else Qt.NoModifier
        is_multi_modifier = bool(modifiers & (Qt.ShiftModifier | Qt.ControlModifier))
        sel_rows = sorted(set(idx.row() for idx in table.selectionModel().selectedRows()))
        is_multi_selection = is_multi_modifier or (len(sel_rows) > 1 and row_idx in sel_rows)

        table.setProperty("is_populating", True)
        try:
            if is_multi_selection:
                rows_to_check = sel_rows if (row_idx in sel_rows and len(sel_rows) > 1) else [row_idx]
                for r in rows_to_check:
                    it = table.item(r, 0)
                    if it:
                        it.setCheckState(Qt.Checked)
            else:
                is_already_only_checked = (
                    item0.checkState() == Qt.Checked and
                    sum(1 for r in range(table.rowCount()) if table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked) == 1
                )
                if from_header and is_already_only_checked:
                    item0.setCheckState(Qt.Unchecked)
                else:
                    for r in range(table.rowCount()):
                        it = table.item(r, 0)
                        if it:
                            it.setCheckState(Qt.Checked if r == row_idx else Qt.Unchecked)
        finally:
            table.setProperty("is_populating", False)

        # Update action buttons and count
        checked_count = sum(
            1 for r in range(table.rowCount())
            if table.item(r, 0) and table.item(r, 0).checkState() == Qt.Checked
        )
        if combo_actions:
            combo_actions.setItemText(0, "Actions")
        if btn_update_selected:
            is_dedup_selected = bool(
                combo_actions and str(combo_actions.currentData(Qt.UserRole) or "") == "deduplicate_features"
            )
            btn_update_selected.setText(f"Apply Fix Action ({checked_count})" if checked_count > 0 else "Apply Fix Action")
            btn_update_selected.setEnabled(checked_count > 0 or is_dedup_selected)

        # Trigger canvas zoom and feature flash
        self._on_table_row_clicked(layer, table, row_idx)

    def _filter_feature_table(self, table: QTableWidget, text: str):
        """Filter table rows matching search string across data columns."""
        search = text.strip().lower()
        last_col = max(0, table.columnCount() - 1)
        for row in range(table.rowCount()):
            if not search:
                table.setRowHidden(row, False)
                continue
            match = False
            for col in range(1, last_col):
                it = table.item(row, col)
                if it and search in it.text().lower():
                    match = True
                    break
            table.setRowHidden(row, not match)

    def _export_layer_to_csv(self, layer: QgsVectorLayer, val_id: str):
        """Export the result layer attributes to a CSV file."""
        if not layer or not layer.isValid():
            QMessageBox.warning(self, "Export Failed", "There is no data to export.")
            return

        filename, _ = QFileDialog.getSaveFileName(
            self,
            f"Export {val_id} to CSV",
            f"{val_id}_results.csv",
            "CSV Files (*.csv);;All Files (*.*)",
        )
        if not filename:
            return

        try:
            with open(filename, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh)
                field_names = [f.name() for f in layer.fields()]
                writer.writerow(field_names)
                for feat in layer.getFeatures():
                    row_vals = [feat[fname] if feat[fname] is not None else "" for fname in field_names]
                    writer.writerow(row_vals)

            QMessageBox.information(
                self,
                "Export Complete",
                f"Exported {layer.featureCount():,} records to:\n{filename}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", f"Could not export the CSV file:\n{exc}")

    # -----------------------------------------------------------------------
    # Review & Fix Dock Integration (Check & Update Pattern)
    # -----------------------------------------------------------------------
    def _find_all_main_building_layers(self) -> List[QgsVectorLayer]:
        """
        Return all loaded QgsVectorLayer instances in the QGIS project matching the
        main Geotagged Building Points file path (or fallback persistent building point layers).
        """
        points_path = self.file_points.filePath().strip() if hasattr(self, "file_points") else ""
        proj = self.project if self.project else QgsProject.instance()
        matched: List[QgsVectorLayer] = []

        if points_path:
            norm_path = os.path.normpath(points_path).lower()
            for layer in proj.mapLayers().values():
                if isinstance(layer, QgsVectorLayer) and layer.isValid():
                    src = os.path.normpath(layer.source().split("|")[0]).lower()
                    if src == norm_path:
                        self._connect_layer_dirty_signals(layer)
                        matched.append(layer)

        if not matched:
            for layer in proj.mapLayers().values():
                if isinstance(layer, QgsVectorLayer) and layer.isValid():
                    if layer.providerType() == "memory":
                        continue
                    is_point = False
                    try:
                        is_point = (layer.geometryType() == QgsWkbTypes.PointGeometry)
                    except Exception:
                        try:
                            is_point = (layer.geometryType() == Qgis.GeometryType.Point)
                        except Exception:
                            pass
                    if is_point:
                        fnames = [f.name().lower() for f in layer.fields()]
                        if "sf_map_uuid" in fnames or "map_uuid" in fnames:
                            self._connect_layer_dirty_signals(layer)
                            matched.append(layer)

        # Prefer modified/editable layers first
        matched.sort(key=lambda lyr: (not (lyr.isEditable() and lyr.isModified()), not lyr.isEditable()))
        return matched

    def _find_existing_main_building_layer(self) -> Optional[QgsVectorLayer]:
        """
        Locate the main Geotagged Building Points layer ONLY if it is already loaded
        in the QGIS project. Never loads or creates new layers in the project.
        """
        layers = self._find_all_main_building_layers()
        return layers[0] if layers else None

    def _get_or_load_main_building_layer(self) -> Optional[QgsVectorLayer]:
        """
        Locate the main Geotagged Building Points layer in the QGIS project matching
        the input file path. If not currently loaded, loads it into the project.
        """
        points_path = self.file_points.filePath().strip() if hasattr(self, "file_points") else ""
        proj = self.project if self.project else QgsProject.instance()

        # 1. Search existing project layers by path
        if points_path:
            norm_path = os.path.normpath(points_path).lower()
            path_matches = []
            for layer in proj.mapLayers().values():
                if isinstance(layer, QgsVectorLayer) and layer.isValid():
                    src = os.path.normpath(layer.source().split("|")[0]).lower()
                    if src == norm_path:
                        self._connect_layer_dirty_signals(layer)
                        path_matches.append(layer)
            if path_matches:
                path_matches.sort(key=lambda lyr: (not (lyr.isEditable() and lyr.isModified()), not lyr.isEditable()))
                return path_matches[0]

        # 2. Load from points_path if file exists on disk
        if points_path and os.path.exists(points_path):
            try:
                layer_name = f"Building Points ({os.path.basename(points_path)})"
                pt_layer = QgsVectorLayer(points_path, layer_name, "ogr")
                if pt_layer.isValid():
                    group_name = "2027 CBMS Primary Inputs"
                    grp = self._get_or_create_layer_group(group_name)
                    proj.addMapLayer(pt_layer, False)
                    grp.addLayer(pt_layer)
                    self._connect_layer_dirty_signals(pt_layer)
                    self._log_info(f"Loaded main building points layer into '{group_name}': {layer_name}")
                    return pt_layer
            except Exception as exc:
                self._log_error(f"Error loading building points layer: {exc}")

        # 3. Fallback: Search existing persistent project layers by geometry and key fields (excluding memory/error layers)
        fallback_layers = self._find_all_main_building_layers()
        if fallback_layers:
            return fallback_layers[0]

        if is_valid_qobject(self):
            QMessageBox.warning(
                self,
                "Building Points File Missing",
                "The Building Points file was not found.\n\n"
                "Please choose a Building Points file in the 'Data Config' tab first.",
            )
        return None

    def _find_all_form2_layers(self) -> List[QgsVectorLayer]:
        """
        Return all loaded Form 2 table layers (CSV/JSON) in the QGIS project.
        """
        form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
        if not form2_path:
            return []

        proj = self.project if self.project else QgsProject.instance()
        norm_path = os.path.normpath(form2_path).lower()
        expected_name = f"Form 2 ({os.path.basename(form2_path)})"
        matched: List[QgsVectorLayer] = []

        for layer in proj.mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and layer.isValid():
                src = os.path.normpath(layer.source().split("|")[0]).lower()
                if src == norm_path or layer.name() == expected_name:
                    self._connect_layer_dirty_signals(layer)
                    matched.append(layer)

        matched.sort(key=lambda lyr: (not (lyr.isEditable() and lyr.isModified()), not lyr.isEditable()))
        return matched

    def _find_existing_form2_layer(self) -> Optional[QgsVectorLayer]:
        """
        Locate the Form 2 table layer (CSV/JSON) ONLY if it is already loaded in the
        QGIS project. Never loads or creates new layers in the project.
        """
        layers = self._find_all_form2_layers()
        return layers[0] if layers else None

    def _get_or_load_form2_layer(self) -> Optional[QgsVectorLayer]:
        """
        Locate the Form 2 table layer (CSV/JSON) in the QGIS project matching
        the input file path. If not currently loaded, loads it into the project.
        """
        form2_path = self.file_form2.filePath().strip() if hasattr(self, "file_form2") else ""
        if not form2_path or not os.path.exists(form2_path):
            return None

        existing = self._find_existing_form2_layer()
        if existing:
            return existing

        proj = self.project if self.project else QgsProject.instance()

        # 2. Not loaded in project yet, load it
        try:
            layer_name = f"Form 2 ({os.path.basename(form2_path)})"
            if form2_path.lower().endswith(".csv"):
                table_layer = QgsVectorLayer(form2_path, layer_name, "ogr")
            else:
                table_layer = load_cbms_json_to_layer(form2_path, layer_name=layer_name, add_to_project=False)

            if table_layer and table_layer.isValid():
                group_name = "2027 CBMS Primary Inputs"
                grp = self._get_or_create_layer_group(group_name)
                proj.addMapLayer(table_layer, False)
                grp.addLayer(table_layer)
                self._connect_layer_dirty_signals(table_layer)
                self._log_info(f"Loaded Form 2 layer into '{group_name}': {layer_name}")
                return table_layer
        except Exception as exc:
            self._log_error(f"Error loading Form 2 layer: {exc}")

        return None

    def _launch_review_dock(
        self,
        val_id: str,
        check_name: str,
        error_layer: QgsVectorLayer,
        start_index: int = 0,
        target_fid: Optional[Any] = None,
        target_uuid: Optional[str] = None,
    ):
        """Launch or update the interactive Check & Update Review Dock."""
        if not error_layer or not error_layer.isValid():
            QMessageBox.warning(self, "Cannot Open Results", "The results for this check could not be opened.")
            return

        if error_layer.featureCount() == 0:
            QMessageBox.information(
                self,
                "No Issues",
                f"Check '{val_id}' has no issues to review.",
            )
            return

        main_layer = self._get_or_load_main_building_layer()
        if not main_layer:
            return

        # Close existing dock if one is already open
        if self._active_review_dock:
            dock = self._active_review_dock
            self._active_review_dock = None
            try:
                try:
                    dock.dock_closed.disconnect(self._on_review_dock_closed)
                except Exception:
                    pass
                dock.parent_dialog = None
                dock.close()
            except Exception:
                pass

        rule_target_fields = None
        for r in getattr(self, "rules", []):
            if r.get("id") == val_id:
                rule_target_fields = r.get("target_fields")
                break

        try:
            dock = CbmsMvReviewDock(
                parent_dialog=self,
                val_id=val_id,
                check_name=check_name,
                error_layer=error_layer,
                main_layer=main_layer,
                start_index=start_index,
                target_fields=rule_target_fields,
            )
            dock.dock_closed.connect(self._on_review_dock_closed)

            if self.iface:
                self.iface.addDockWidget(Qt.RightDockWidgetArea, dock)

            dock.show()
            dock.raise_()
            if target_fid is not None:
                dock.jump_to_fid(target_fid, target_uuid)
            else:
                dock.jump_to_index(start_index)
            self._active_review_dock = dock

            # Minimize main dialog if floating to give full visibility to canvas and dock
            if not getattr(self, "_is_docked", False):
                self.showMinimized()
            self.lbl_footer_status.setText(
                f"Reviewing '{val_id}' in dock (Item {dock.current_index + 1}/{error_layer.featureCount():,})"
            )
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Cannot Open Review Panel",
                f"The review panel could not be opened:\n{exc}",
            )

    def _on_review_dock_closed(self):
        """Slot triggered when review dock is closed."""
        self._active_review_dock = None
        if is_valid_qobject(self):
            getattr(self, "_update_save_discard_ui_state", lambda: None)()
            try:
                if getattr(self, "_is_docked", False) and self._dock_widget:
                    self._dock_widget.show()
                    self._dock_widget.raise_()
                else:
                    self.showNormal()
                    self.raise_()
                    self.activateWindow()
            except Exception:
                pass

    # -----------------------------------------------------------------------
    # Docking Management (Attribute Table style)
    # -----------------------------------------------------------------------
    def toggle_dock(self):
        """Toggle between docked mode (bottom center of QGIS) and floating dialog."""
        if not is_valid_qobject(self):
            return
        if self._is_docked:
            self.undock_window()
        else:
            self.dock_window()

    def _restore_central_container_to_dialog(self):
        """Safely reparent central container back into dialog layout, ensuring it is never deleted."""
        if not hasattr(self, "_central_container") or not self._central_container:
            return
        if not is_valid_qobject(self._central_container):
            return

        try:
            if hasattr(self, "_dock_widget") and self._dock_widget:
                if self._dock_widget.widget() == self._central_container:
                    self._dock_widget.setWidget(None)

            self._central_container.setParent(self)
            self._central_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self._central_container.setMinimumSize(0, 0)
            self._central_container.setMaximumSize(16777215, 16777215)
            self._central_container.setGeometry(self.rect())
            if hasattr(self, "_dialog_layout") and self._dialog_layout:
                self._dialog_layout.removeWidget(self._central_container)
                self._dialog_layout.addWidget(self._central_container, 1)
                self._dialog_layout.activate()
            self._central_container.setVisible(True)
            self._central_container.show()
            if self._central_container.layout():
                self._central_container.layout().activate()
            self._central_container.updateGeometry()
            self._central_container.update()
        except Exception:
            pass

    def dock_window(self):
        """Dock the CBMS MV tool at the bottom center of QGIS mainWindow."""
        if not is_valid_qobject(self):
            return
        if not self.iface or not hasattr(self.iface, "addDockWidget"):
            return

        self._is_switching_dock = True
        try:
            if not self._dock_widget:
                self._dock_widget = CbmsmvDockWidget("2027 CBMS Form 2 Map Validation", self.iface.mainWindow())
                self._dock_widget.setObjectName("CbmsmvMainDock")
                self._dock_widget.setAllowedAreas(
                    Qt.BottomDockWidgetArea | Qt.TopDockWidgetArea | Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea
                )
                self._dock_widget.setFeatures(
                    QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetClosable
                )
                self._dock_widget.closed.connect(self._on_dock_closed)
                self._dock_widget.topLevelChanged.connect(self._on_dock_top_level_changed)
                self._dock_widget.setStyleSheet(self.styleSheet())

            # Reparent central container to dock widget
            self._dialog_layout.removeWidget(self._central_container)
            self._central_container.setParent(self._dock_widget)
            self._central_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self._central_container.setMinimumSize(0, 0)
            self._dock_widget.setWidget(self._central_container)
            self._central_container.setVisible(True)
            self._central_container.show()
            if self._central_container.layout():
                self._central_container.layout().activate()

            # Hide the floating dialog
            self.hide()

            # Add to QGIS bottom dock
            self.iface.addDockWidget(Qt.BottomDockWidgetArea, self._dock_widget)
            self._dock_widget.show()
            self._dock_widget.raise_()

            self._is_docked = True
            if hasattr(self, "btn_dock"):
                self.btn_dock.setText("Switch to Window Mode")
                self.btn_dock.setToolTip("Undock to a floating standalone window (Ctrl+D)")
            self.settings.setValue("cbms_mv/is_docked", True)
        finally:
            self._is_switching_dock = False

    def undock_window(self):
        """Undock the CBMS MV tool from QGIS mainWindow back into a floating dialog."""
        if not is_valid_qobject(self):
            return
        self._is_switching_dock = True
        try:
            if self._dock_widget:
                if self.iface and hasattr(self.iface, "removeDockWidget"):
                    self.iface.removeDockWidget(self._dock_widget)
                self._dock_widget.hide()

            # Reparent central container back to dialog
            self._restore_central_container_to_dialog()

            if hasattr(self, "main_stack") and self.main_stack.currentWidget():
                self.main_stack.currentWidget().show()
                self.main_stack.currentWidget().setVisible(True)
                if self.main_stack.currentWidget().layout():
                    self.main_stack.currentWidget().layout().activate()
                self.main_stack.show()

            self._is_docked = False
            if hasattr(self, "btn_dock"):
                self.btn_dock.setText("Switch to Dock Mode")
                self.btn_dock.setToolTip("Dock this window at the bottom of the QGIS interface (like Attribute Table) (Ctrl+D)")

            self.showNormal()
            self.raise_()
            self.activateWindow()
            if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                self._central_container.setGeometry(self.rect())
                if self._central_container.layout():
                    self._central_container.layout().activate()
            self.updateGeometry()
            self.update()
            if self._dialog_layout:
                self._dialog_layout.activate()
            if self._central_container and self._central_container.layout():
                self._central_container.layout().activate()
            self.settings.setValue("cbms_mv/is_docked", False)
            if hasattr(self, "lbl_footer_status") and self.lbl_footer_status:
                self.lbl_footer_status.setText("")
        finally:
            self._is_switching_dock = False

    def _on_dock_closed(self):
        """Handle dock widget close button [X] clicked by user."""
        if not is_valid_qobject(self):
            return
        if getattr(self, "_is_switching_dock", False) or getattr(self, "_is_closing", False):
            return
        self.close()

    def _on_dock_top_level_changed(self, floating: bool):
        """Handle dock widget becoming floating or re-docking via dragging."""
        if not is_valid_qobject(self):
            return
        if getattr(self, "_is_switching_dock", False) or getattr(self, "_is_closing", False):
            return
        # If the tool is currently in standalone dialog mode (undocked), ignore dock widget signals
        if not getattr(self, "_is_docked", False):
            return
        try:
            if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                self._central_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                self._central_container.setMinimumSize(0, 0)
                if self._central_container.layout():
                    self._central_container.layout().activate()
                self._central_container.updateGeometry()
                self._central_container.update()
            if self._dock_widget and is_valid_qobject(self._dock_widget):
                w = self._dock_widget.widget()
                if w and is_valid_qobject(w):
                    w.setGeometry(self._dock_widget.rect())
                    if w.layout():
                        w.layout().activate()
        except Exception:
            pass
        if hasattr(self, "lbl_footer_status") and self.lbl_footer_status:
            if floating:
                self.lbl_footer_status.setText(" ")
            else:
                self.lbl_footer_status.setText(" ")

    def resizeEvent(self, event):
        """Ensure child layout and stacked widgets recalibrate dimensions on dialog resize."""
        super().resizeEvent(event)
        try:
            if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                self._central_container.setGeometry(self.rect())
                if self._central_container.layout():
                    self._central_container.layout().activate()
                self._central_container.updateGeometry()
            if hasattr(self, "main_stack") and is_valid_qobject(self.main_stack):
                if self.main_stack.layout():
                    self.main_stack.layout().activate()
                cur = self.main_stack.currentWidget()
                if cur and is_valid_qobject(cur):
                    if cur.layout():
                        cur.layout().activate()
                    cur.updateGeometry()
            if hasattr(self, "results_tab_widget") and is_valid_qobject(self.results_tab_widget):
                cur_tab = self.results_tab_widget.currentWidget()
                if cur_tab and is_valid_qobject(cur_tab) and cur_tab.layout():
                    cur_tab.layout().activate()
            if hasattr(self, "_dialog_layout") and self._dialog_layout:
                self._dialog_layout.activate()
            if hasattr(self, "_update_top_bar_responsive_mode"):
                self._update_top_bar_responsive_mode()
        except Exception:
            pass

    def changeEvent(self, event):
        """Handle window state changes (e.g. Maximized, Normalized) and recalibrate layout."""
        super().changeEvent(event)
        try:
            if event.type() == QEvent.WindowStateChange:
                if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                    self._central_container.setGeometry(self.rect())
                    if self._central_container.layout():
                        self._central_container.layout().activate()
                    self._central_container.updateGeometry()
                if hasattr(self, "_dialog_layout") and self._dialog_layout:
                    self._dialog_layout.activate()
        except Exception:
            pass

    def showEvent(self, event):
        """Re-check theme when dialog is shown, update styling if changed, and sync load inputs checkbox default."""
        if not is_valid_qobject(self):
            return
        super().showEvent(event)
        try:
            if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                self._central_container.setGeometry(self.rect())
                if self._central_container.layout():
                    self._central_container.layout().activate()
                self._central_container.updateGeometry()
        except Exception:
            pass
        try:
            if not getattr(self, "_user_toggled_load_inputs", False) and not getattr(self, "_is_switching_dock", False):
                self._update_load_inputs_default()
        except Exception:
            pass
        try:
            palette = self.palette()
            bg_color = palette.color(palette.Window)
            new_theme = "dark" if bg_color.lightness() < 128 else "light"
            if new_theme != getattr(self, "current_theme", None):
                self.current_theme = new_theme
                self._apply_styling()
        except Exception:
            pass

    def closeEvent(self, event):
        """Prompt to save unsaved edits and clean up active review dock and main dock widget."""
        if not is_valid_qobject(self):
            event.accept()
            return
        self._is_closing = True
        self._user_toggled_load_inputs = False
        try:
            has_unsaved = self._has_unsaved_changes()
            if has_unsaved:
                reply = QMessageBox.question(
                    self,
                    "Unsaved Changes",
                    "You have changes that are not saved yet.\n\nDo you want to save them before closing?",
                    QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                    QMessageBox.Save,
                )
                if reply == QMessageBox.Save:
                    if not self._save_changes():
                        event.ignore()
                        self._is_closing = False
                        if getattr(self, "_is_docked", False) and self._dock_widget:
                            self._dock_widget.show()
                        return
                elif reply == QMessageBox.Discard:
                    self._discard_changes()
                elif reply == QMessageBox.Cancel:
                    event.ignore()
                    self._is_closing = False
                    if getattr(self, "_is_docked", False) and self._dock_widget:
                        self._dock_widget.show()
                    return

            # Clean up embedded Features Preview canvas safely before destroying dialog
            if hasattr(self, "_cleanup_feature_preview"):
                self._cleanup_feature_preview()

            # ALWAYS ensure central container is safely reparented back to self BEFORE destroying dock
            self._restore_central_container_to_dialog()

            # Clean up main dock widget if docked
            if hasattr(self, "_dock_widget") and self._dock_widget:
                dock = self._dock_widget
                self._dock_widget = None
                try:
                    if hasattr(dock, "closed"):
                        try:
                            dock.closed.disconnect()
                        except Exception:
                            pass
                    if hasattr(dock, "topLevelChanged"):
                        try:
                            dock.topLevelChanged.disconnect()
                        except Exception:
                            pass
                    if self.iface and hasattr(self.iface, "removeDockWidget"):
                        self.iface.removeDockWidget(dock)
                    dock.deleteLater()
                except Exception:
                    pass

            self._is_docked = False
            self.settings.setValue("cbms_mv/is_docked", False)

            if hasattr(self, "_active_review_dock") and self._active_review_dock:
                dock = self._active_review_dock
                self._active_review_dock = None
                try:
                    try:
                        dock.dock_closed.disconnect(self._on_review_dock_closed)
                    except Exception:
                        pass
                    dock.parent_dialog = None
                    dock.close()
                except Exception:
                    pass

            if self.project:
                try:
                    self.project.projectRead.disconnect(self._on_project_changed)
                except Exception:
                    pass
                try:
                    self.project.cleared.disconnect(self._on_project_changed)
                except Exception:
                    pass

            super().closeEvent(event)
            try:
                self.finished.emit(0)
            except Exception:
                pass
        finally:
            self._is_closing = False


    # -----------------------------------------------------------------------
    # Tab 1: Data Config
    # -----------------------------------------------------------------------
    def _create_tab_data_config(self) -> QWidget:
        """
        Create the Data Config tab containing filepaths for:
          - Form 2 Data File (.json)
          - Geotagged Building Points (.geojson)
          - Base Layers (.gpkg)
        along with output and destination settings.
        """
        colors = self._get_theme_colors()
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(4, 4, 4, 4)
        container_layout.setSpacing(14)

        # -------------------------------------------------------------------
        # Group 1: Primary Input Data Sources (Filepaths)
        # -------------------------------------------------------------------
        grp_sources = QGroupBox("Primary Input Data Sources")
        grp_sources.setObjectName("sectionGroup")
        grid_sources = QGridLayout(grp_sources)
        grid_sources.setContentsMargins(14, 16, 14, 14)
        grid_sources.setSpacing(12)

        # 1. Form 2 Data File (.csv)
        lbl_form2 = QLabel("Form 2 Data File (.csv):")
        lbl_form2.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.file_form2 = QgsFileWidget()
        self.file_form2.setDialogTitle("Select Form 2 Data File (.csv)")
        self.file_form2.setFilter("CBMS Form 2 CSV Files (*.csv *.CSV);;JSON Files (*.json *.JSON);;All Files (*.*)")
        self.file_form2.setStorageMode(QgsFileWidget.GetFile)
        self.file_form2.fileChanged.connect(self._on_inputs_changed)

        self.lbl_status_form2 = QLabel("")
        self.lbl_status_form2.setFixedWidth(24)
        self.lbl_status_form2.setAlignment(Qt.AlignCenter)

        grid_sources.addWidget(lbl_form2, 0, 0)
        grid_sources.addWidget(self.file_form2, 0, 1)
        grid_sources.addWidget(self.lbl_status_form2, 0, 2)

        # 2. Geotagged Building Points (.geojson)
        lbl_points = QLabel("Form 2 Geotagged Building Points (.geojson):")
        lbl_points.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.file_points = QgsFileWidget()
        self.file_points.setDialogTitle("Select Form 2 Geotagged Building Points (.geojson)")
        self.file_points.setFilter("GeoJSON Vector Files (*.geojson);;All Files (*.*)")
        self.file_points.setStorageMode(QgsFileWidget.GetFile)
        self.file_points.fileChanged.connect(self._on_inputs_changed)

        self.lbl_status_points = QLabel("")
        self.lbl_status_points.setFixedWidth(24)
        self.lbl_status_points.setAlignment(Qt.AlignCenter)

        grid_sources.addWidget(lbl_points, 1, 0)
        grid_sources.addWidget(self.file_points, 1, 1)
        grid_sources.addWidget(self.lbl_status_points, 1, 2)

        # 3. Base Layers (.gpkg)
        lbl_base = QLabel("Base Layers (.gpkg):")
        lbl_base.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.file_base = QgsFileWidget()
        self.file_base.setDialogTitle("Select Base Layers (.gpkg)")
        self.file_base.setFilter("GeoPackage Database Files (*.gpkg);;All Files (*.*)")
        self.file_base.setStorageMode(QgsFileWidget.GetFile)
        self.file_base.fileChanged.connect(self._on_inputs_changed)

        self.lbl_status_base = QLabel("")
        self.lbl_status_base.setFixedWidth(24)
        self.lbl_status_base.setAlignment(Qt.AlignCenter)

        grid_sources.addWidget(lbl_base, 2, 0)
        grid_sources.addWidget(self.file_base, 2, 1)
        grid_sources.addWidget(self.lbl_status_base, 2, 2)

        # 4. Satellite Image (pppmm_img.gpkg) — optional local raster GeoPackage
        lbl_sat = QLabel("Satellite Image (pppmm_img.gpkg):")
        lbl_sat.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.file_satellite = QgsFileWidget()
        self.file_satellite.setDialogTitle("Select Satellite Image (pppmm_img.gpkg)")
        self.file_satellite.setFilter("GeoPackage Imagery (*.gpkg);;GeoTIFF / MBTiles (*.tif *.tiff *.mbtiles);;All Files (*.*)")
        self.file_satellite.setStorageMode(QgsFileWidget.GetFile)
        self.file_satellite.fileChanged.connect(self._on_inputs_changed)

        self.lbl_status_satellite = QLabel("")
        self.lbl_status_satellite.setFixedWidth(24)
        self.lbl_status_satellite.setAlignment(Qt.AlignCenter)

        grid_sources.addWidget(lbl_sat, 3, 0)
        grid_sources.addWidget(self.file_satellite, 3, 1)
        grid_sources.addWidget(self.lbl_status_satellite, 3, 2)

        # Optional online Google Satellite XYZ fallback checkbox
        self.chk_use_google_sat = QCheckBox("Use online Google Satellite")
        self.chk_use_google_sat.setChecked(False)
        self.chk_use_google_sat.setToolTip(
            "If checked and no local Satellite Image (pppmm_img.gpkg) is provided, "
            "loads online Google Satellite (XYZ) at the bottom of the QGIS Layers Panel."
        )
        self.chk_use_google_sat.stateChanged.connect(self._on_inputs_changed)
        grid_sources.addWidget(self.chk_use_google_sat, 4, 1, 1, 2)

        # Single option for loading primary input data sources into QGIS Layers Panel
        self.chk_load_inputs_canvas = QCheckBox("Load primary input data sources into QGIS Layers Panel")
        self.chk_load_inputs_canvas.setToolTip(
            "If checked, automatically loads Form 2 CSV/table, Geotagged Building Points, "
            "Base Layers GPKG, and Satellite Image (or online Google Satellite) into QGIS Layers Panel during validation."
        )
        self.chk_load_inputs_canvas.clicked.connect(self._on_user_toggled_load_inputs)
        self.chk_load_inputs_canvas.stateChanged.connect(self._on_inputs_changed)
        self._update_load_inputs_default()
        grid_sources.addWidget(self.chk_load_inputs_canvas, 5, 0, 1, 3)

        container_layout.addWidget(grp_sources)

        # -------------------------------------------------------------------
        # Group 2: Validation Output & Workspace Settings
        # -------------------------------------------------------------------
        grp_output = QGroupBox("Validation && Output Settings")
        grp_output.setObjectName("sectionGroup")
        vbox_output = QVBoxLayout(grp_output)
        vbox_output.setContentsMargins(14, 16, 14, 14)
        vbox_output.setSpacing(10)

        # Output Mode: In-Memory vs GeoPackage
        mode_layout = QHBoxLayout()
        lbl_mode = QLabel("Output Destination:")
        lbl_mode.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.radio_memory = QRadioButton("Temporary In-Memory Layers (Recommended)")
        self.radio_memory.setChecked(True)
        self.radio_file = QRadioButton("Export Results to GeoPackage")

        self.mode_group = QButtonGroup(self)
        self.mode_group.addButton(self.radio_memory)
        self.mode_group.addButton(self.radio_file)
        self.radio_file.toggled.connect(self._toggle_output_file_visibility)

        mode_layout.addWidget(lbl_mode)
        mode_layout.addWidget(self.radio_memory)
        mode_layout.addWidget(self.radio_file)
        mode_layout.addStretch()
        vbox_output.addLayout(mode_layout)

        # File widget for GeoPackage export (initially hidden)
        self.gpkg_widget = QWidget()
        gpkg_layout = QHBoxLayout(self.gpkg_widget)
        gpkg_layout.setContentsMargins(0, 0, 0, 0)
        lbl_gpkg = QLabel("Output GeoPackage:")
        lbl_gpkg.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        self.file_widget_gpkg = QgsFileWidget()
        self.file_widget_gpkg.setStorageMode(QgsFileWidget.SaveFile)
        self.file_widget_gpkg.setFilter("GeoPackage Files (*.gpkg)")
        self.file_widget_gpkg.setDialogTitle("Save Validation Results GeoPackage")
        gpkg_layout.addWidget(lbl_gpkg)
        gpkg_layout.addWidget(self.file_widget_gpkg, stretch=1)
        self.gpkg_widget.setVisible(False)
        vbox_output.addWidget(self.gpkg_widget)

        # Checkboxes
        #self.chk_load_canvas = QCheckBox("Add generated error/flag layers directly into QGIS Canvas")
        #self.chk_load_canvas.setChecked(False)
        #vbox_output.addWidget(self.chk_load_canvas)

        #self.chk_group_layers = QCheckBox("Group validation result layers under '2027 CBMS MV Results'")
        #self.chk_group_layers.setChecked(False)
        #vbox_output.addWidget(self.chk_group_layers)

        self.chk_summary_report = QCheckBox("Generate daily validation audit report (JSONL && Summary CSV)")
        self.chk_summary_report.setChecked(True)
        vbox_output.addWidget(self.chk_summary_report)

        container_layout.addWidget(grp_output)
        container_layout.addStretch()

        scroll_area.setWidget(container)
        layout.addWidget(scroll_area)

        return tab

    def _toggle_output_file_visibility(self, checked: bool):
        """Show or hide GeoPackage export destination widget."""
        self.gpkg_widget.setVisible(checked)

    def _on_inputs_changed(self):
        """Update file existence indicators beside input boxes and persist settings."""
        form2 = self.file_form2.filePath().strip()
        points = self.file_points.filePath().strip()
        base = self.file_base.filePath().strip()
        satellite = self.file_satellite.filePath().strip() if hasattr(self, "file_satellite") else ""

        # Persist paths and load options
        self.settings.setValue(SETTINGS_KEY_FORM2, form2)
        self.settings.setValue(SETTINGS_KEY_POINTS, points)
        self.settings.setValue(SETTINGS_KEY_BASE, base)
        self.settings.setValue(SETTINGS_KEY_SATELLITE, satellite)
        if hasattr(self, "chk_use_google_sat"):
            self.settings.setValue(SETTINGS_KEY_USE_GOOGLE_SAT, self.chk_use_google_sat.isChecked())
        if hasattr(self, "chk_load_inputs_canvas"):
            self.settings.setValue(SETTINGS_KEY_LOAD_INPUTS, self.chk_load_inputs_canvas.isChecked())

        # Update indicator status icons beside input boxes
        succ_icon = QgsApplication.getThemeIcon("mIconSuccess.svg")
        crit_icon = QgsApplication.getThemeIcon("mIconCritical.svg")

        def _update_file_status(lbl: QLabel, path_val: str, ok_tip: str, missing_tip: str, is_optional: bool = False):
            if not path_val:
                if is_optional:
                    lbl.clear()
                    lbl.setToolTip("Optional input")
                else:
                    if not crit_icon.isNull():
                        lbl.setPixmap(crit_icon.pixmap(14, 14))
                    else:
                        lbl.setText("•")
                    lbl.setToolTip(missing_tip)
                return

            if os.path.exists(path_val):
                if not succ_icon.isNull():
                    lbl.setPixmap(succ_icon.pixmap(14, 14))
                else:
                    lbl.setText("•")
                lbl.setToolTip(ok_tip)
            else:
                if not crit_icon.isNull():
                    lbl.setPixmap(crit_icon.pixmap(14, 14))
                else:
                    lbl.setText("•")
                lbl.setToolTip(missing_tip)

        if hasattr(self, "lbl_status_form2"):
            _update_file_status(
                self.lbl_status_form2,
                form2,
                "Form 2 Data file exists",
                "Form 2 Data file required",
                is_optional=False,
            )

        if hasattr(self, "lbl_status_points"):
            _update_file_status(
                self.lbl_status_points,
                points,
                "Geotagged Building Points file exists",
                "Geotagged Building Points file required",
                is_optional=False,
            )

        if hasattr(self, "lbl_status_base"):
            _update_file_status(
                self.lbl_status_base,
                base,
                "Base Layers GeoPackage exists",
                "Base Layers GeoPackage not found",
                is_optional=True,
            )

        if hasattr(self, "lbl_status_satellite"):
            _update_file_status(
                self.lbl_status_satellite,
                satellite,
                "Local Satellite Image file exists",
                "Local Satellite Image file not found",
                is_optional=True,
            )

    def _has_primary_inputs_group(self) -> bool:
        """
        Check if the '2027 CBMS Primary Inputs' group exists and contains layers in the QGIS Layers Panel.
        Returns:
            bool: True if group exists and contains one or more layers; False otherwise.
        """
        proj = self.project if hasattr(self, "project") and self.project else QgsProject.instance()
        if not proj or not hasattr(proj, "layerTreeRoot"):
            return False
        root = proj.layerTreeRoot()
        if not root:
            return False
        grp = root.findGroup("2027 CBMS Primary Inputs")
        if grp is None:
            return False
        if hasattr(grp, "findLayers"):
            tree_layers = grp.findLayers()
            if not tree_layers:
                return False
            valid_layers = [
                tl for tl in tree_layers
                if tl and getattr(tl, "layer", None) and tl.layer() is not None and tl.layer().isValid()
            ]
            if any(getattr(tl, "layer", None) for tl in tree_layers):
                return len(valid_layers) > 0
            return len(tree_layers) > 0
        if hasattr(grp, "children"):
            return len(grp.children()) > 0
        return True

    def _update_load_inputs_default(self):
        """
        Dynamically update the checked state of chk_load_inputs_canvas based on whether
        the '2027 CBMS Primary Inputs' group is already present in the layers panel.
        Checked by default if group is absent or empty, unchecked if already loaded.
        """
        if not hasattr(self, "chk_load_inputs_canvas"):
            return
        has_group = self._has_primary_inputs_group()
        should_check = not has_group
        self.chk_load_inputs_canvas.blockSignals(True)
        try:
            self.chk_load_inputs_canvas.setChecked(should_check)
        finally:
            self.chk_load_inputs_canvas.blockSignals(False)
        self.settings.setValue(SETTINGS_KEY_LOAD_INPUTS, should_check)

    def _on_user_toggled_load_inputs(self):
        """Track explicit user click on the load primary inputs checkbox."""
        self._user_toggled_load_inputs = True

    def _on_project_changed(self):
        """Handle QGIS project read or cleared event to re-evaluate input layer presence."""
        if not is_valid_qobject(self):
            return
        self._user_toggled_load_inputs = False
        self._update_load_inputs_default()

    def _load_saved_settings(self):
        """Load previously saved filepaths and load options from QSettings if available."""
        saved_form2 = self.settings.value(SETTINGS_KEY_FORM2, "", type=str) or self.settings.value(SETTINGS_KEY_FORM2_LEGACY, "", type=str)
        saved_points = self.settings.value(SETTINGS_KEY_POINTS, "", type=str)
        saved_base = self.settings.value(SETTINGS_KEY_BASE, "", type=str)
        saved_sat = self.settings.value(SETTINGS_KEY_SATELLITE, "", type=str)
        saved_use_google = self.settings.value(SETTINGS_KEY_USE_GOOGLE_SAT, False, type=bool)

        if saved_form2:
            self.file_form2.setFilePath(saved_form2)
        if saved_points:
            self.file_points.setFilePath(saved_points)
        if saved_base:
            self.file_base.setFilePath(saved_base)
        if saved_sat and hasattr(self, "file_satellite"):
            self.file_satellite.setFilePath(saved_sat)
        if hasattr(self, "chk_use_google_sat"):
            self.chk_use_google_sat.setChecked(bool(saved_use_google))

        if hasattr(self, "chk_load_inputs_canvas"):
            self._update_load_inputs_default()

        self._on_inputs_changed()

    # -----------------------------------------------------------------------
    # Tab 2: Validation Rules (Dynamic)
    # -----------------------------------------------------------------------
    def _create_tab_validation_rules(self) -> QWidget:
        """
        Create the Validation Rules tab displaying dynamically discovered algorithms.
        Columns:
          - Enable (Checkbox)
          - Category (Label + Icon)
          - Validation ID (Algorithm filename without .py)
          - Validation Check Name (First line of shortHelpString)
        """
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        colors = self._get_theme_colors()

        # Filter & Quick Action Toolbar (styled same as category and summary nav bar)
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("rulesToolbarFrame")
        toolbar_frame.setStyleSheet(f"""
            #rulesToolbarFrame {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border']};
                border-radius: 5px;
            }}
        """)
        toolbar = QHBoxLayout(toolbar_frame)
        toolbar.setContentsMargins(8, 6, 8, 6)
        toolbar.setSpacing(8)

        self.edit_filter = QLineEdit()
        self.edit_filter.setPlaceholderText("Search rules by Validation ID, check name, or keyword...")
        filter_icon = QgsApplication.getThemeIcon("mActionFilter.svg")
        if not filter_icon.isNull():
            self.edit_filter.addAction(filter_icon, QLineEdit.LeadingPosition)
        self.edit_filter.setClearButtonEnabled(True)
        self.edit_filter.setStyleSheet(f"""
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
        self.edit_filter.textChanged.connect(self._filter_rules_table)
        toolbar.addWidget(self.edit_filter, stretch=1)

        self.combo_rule_category = QComboBox()
        self.combo_rule_category.addItem("Category: All", "all")
        self.combo_rule_category.setStyleSheet(f"""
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
        self.combo_rule_category.currentIndexChanged.connect(self._filter_rules_table)
        toolbar.addWidget(self.combo_rule_category)

        btn_rule_style = f"""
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
        """

        btn_select_all = QPushButton("Select All")
        sel_ic = QgsApplication.getThemeIcon("mActionSelectAll.svg")
        if not sel_ic.isNull():
            btn_select_all.setIcon(sel_ic)
        btn_select_all.setStyleSheet(btn_rule_style)
        btn_select_all.clicked.connect(lambda: self._set_all_rules_checked(True))

        btn_deselect_all = QPushButton("Deselect All")
        desel_ic = QgsApplication.getThemeIcon("mActionDeselectAll.svg")
        if not desel_ic.isNull():
            btn_deselect_all.setIcon(desel_ic)
        btn_deselect_all.setStyleSheet(btn_rule_style)
        btn_deselect_all.clicked.connect(lambda: self._set_all_rules_checked(False))

        btn_refresh = QToolButton()
        ref_ic = QgsApplication.getThemeIcon("mActionRefresh.svg")
        if not ref_ic.isNull():
            btn_refresh.setIcon(ref_ic)
        else:
            btn_refresh.setText("Refresh")
        btn_refresh.setToolTip("Refresh and re-scan algorithms in gmd_scripts/cbms_mv")
        btn_refresh.setStyleSheet(f"""
            QToolButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border-radius: 4px;
                border: 1px solid {colors['border']};
                padding: 4px 8px;
                font-size: 11px;
            }}
            QToolButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['title']};
            }}
        """)
        btn_refresh.clicked.connect(self.refresh_rules)

        toolbar.addWidget(btn_select_all)
        toolbar.addWidget(btn_deselect_all)
        toolbar.addWidget(btn_refresh)
        layout.addWidget(toolbar_frame)

        # Rules Table
        self.rules_table = QTableWidget()
        enable_shift_scroll(self.rules_table)
        self.rules_table.setColumnCount(4)
        self.rules_table.setHorizontalHeaderLabels([
            "Enable",
            "Category",
            "Validation ID",
            "Validation Check Name",
        ])
        self.rules_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.rules_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.rules_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.rules_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.rules_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.rules_table.setAlternatingRowColors(True)
        self.rules_table.verticalHeader().setVisible(False)

        layout.addWidget(self.rules_table, stretch=1)

        # Rule counts label
        self.lbl_rules_count = QLabel("")
        self.lbl_rules_count.setStyleSheet(f"font-size: 11px; color: {colors['text_secondary']};")
        layout.addWidget(self.lbl_rules_count)

        return tab

    def _save_rule_settings(self):
        """Persist currently checked validation rule IDs into QSettings."""
        enabled_rules = [
            val_id for val_id, item in self._rule_checkboxes.items()
            if item.checkState() == Qt.Checked
        ]
        self.settings.setValue(SETTINGS_KEY_SELECTED_RULES, json.dumps(enabled_rules))

    def _get_saved_enabled_rule_ids(self) -> Optional[set]:
        """Load the set of saved enabled rule IDs from QSettings if present."""
        raw = self.settings.value(SETTINGS_KEY_SELECTED_RULES, None)
        if raw is not None:
            try:
                if isinstance(raw, str):
                    loaded = json.loads(raw)
                    if isinstance(loaded, list):
                        return set(loaded)
                elif isinstance(raw, list):
                    return set(raw)
            except Exception:
                pass
        return None

    def refresh_rules(self):
        """
        Dynamically scan gmd_scripts/cbms_mv and populate the table.
        Preserves previously checked states when refreshing.
        """
        prev_states = {
            val_id: item.checkState()
            for val_id, item in self._rule_checkboxes.items()
        }

        self._rules = discover_cbms_mv_rules(self.cbms_mv_dir)
        self._populate_rules_table(prev_states)
        self._update_rule_counts()

    def _populate_rules_table(self, prev_states: Optional[Dict[str, Qt.CheckState]] = None):
        """Populate the table with the dynamically discovered cbms_mv algorithms."""
        prev_states = prev_states or {}
        saved_enabled = self._get_saved_enabled_rule_ids()

        # Update category filter dropdown
        if hasattr(self, "combo_rule_category"):
            self.combo_rule_category.blockSignals(True)
            prev_cat = self.combo_rule_category.currentData() or "all"
            self.combo_rule_category.clear()
            self.combo_rule_category.addItem("Category: All", "all")
            used_cats = []
            for r in self._rules:
                ck = r.get("category") or get_rule_category(r.get("id", ""))
                if ck not in used_cats:
                    used_cats.append(ck)
            ordered_cats = [k for k in CBMS_MV_CATEGORIES.keys() if k in used_cats] + [k for k in used_cats if k not in CBMS_MV_CATEGORIES]
            for ck in ordered_cats:
                c_info = get_category_info(ck)
                c_count = sum(1 for r in self._rules if (r.get("category") or get_rule_category(r.get("id", ""))) == ck)
                c_icon = QgsApplication.getThemeIcon(c_info["icon"])
                self.combo_rule_category.addItem(c_icon if not c_icon.isNull() else QIcon(), f"{c_info['label']} ({c_count})", ck)
            idx = self.combo_rule_category.findData(prev_cat)
            if idx >= 0:
                self.combo_rule_category.setCurrentIndex(idx)
            self.combo_rule_category.blockSignals(False)

        self.rules_table.blockSignals(True)
        self.rules_table.setRowCount(len(self._rules))
        self._rule_checkboxes.clear()

        for row, rule in enumerate(self._rules):
            val_id = rule["id"]

            # 0. Checkbox
            item_check = QTableWidgetItem()
            item_check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            
            if prev_states and val_id in prev_states:
                state = prev_states[val_id]
            elif saved_enabled is not None:
                state = Qt.Checked if val_id in saved_enabled else Qt.Unchecked
            else:
                state = Qt.Checked if rule.get("default", True) else Qt.Unchecked

            item_check.setCheckState(state)
            self._rule_checkboxes[val_id] = item_check
            self.rules_table.setItem(row, 0, item_check)

            # 1. Category
            cat_key = rule.get("category") or get_rule_category(val_id)
            cat_info = get_category_info(cat_key)
            item_cat = QTableWidgetItem(cat_info["label"])
            c_ic = QgsApplication.getThemeIcon(cat_info["icon"])
            if not c_ic.isNull():
                item_cat.setIcon(c_ic)
            item_cat.setData(Qt.UserRole, cat_key)
            item_cat.setFont(QFont("Segoe UI", 9))
            item_cat.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.rules_table.setItem(row, 1, item_cat)

            # 2. Validation ID
            item_id = QTableWidgetItem(val_id)
            item_id.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            item_id.setFont(QFont("Consolas", 9))
            self.rules_table.setItem(row, 2, item_id)

            # 3. Validation Check Name
            item_name = QTableWidgetItem(rule["name"])
            tooltip_text = f"{rule['name']}\n\n{rule['desc']}\n\nValidation ID: {val_id}\nCategory: {cat_info['label']}\nFile: {rule.get('file_path', '')}"
            item_name.setToolTip(tooltip_text)
            item_name.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.rules_table.setItem(row, 3, item_name)

        self.rules_table.blockSignals(False)
        self.rules_table.itemChanged.connect(self._on_rule_item_changed)

    def _on_rule_item_changed(self, item):
        """Handle checkbox changes in the rules table."""
        if item.column() == 0:
            self._update_rule_counts()
            self._save_rule_settings()

    def _filter_rules_table(self, *args):
        """Filter rows based on category selection and keyword search matching ID, Name, or Category."""
        search = self.edit_filter.text().strip().lower() if hasattr(self, "edit_filter") else ""
        sel_cat = self.combo_rule_category.currentData() if hasattr(self, "combo_rule_category") else "all"

        for row in range(self.rules_table.rowCount()):
            item_cat = self.rules_table.item(row, 1)
            item_id = self.rules_table.item(row, 2)
            item_name = self.rules_table.item(row, 3)
            if not (item_cat and item_id and item_name):
                continue

            cat_key = item_cat.data(Qt.UserRole) or ""
            match_cat = True
            if sel_cat and sel_cat != "all":
                match_cat = (cat_key == sel_cat)

            match_search = True
            if search:
                match_search = (
                    search in item_id.text().lower()
                    or search in item_name.text().lower()
                    or search in item_cat.text().lower()
                )

            show = match_cat and match_search
            self.rules_table.setRowHidden(row, not show)
        self._update_rule_counts()

    def _set_all_rules_checked(self, checked: bool):
        """Batch set all visible rules checked or unchecked."""
        state = Qt.Checked if checked else Qt.Unchecked
        self.rules_table.blockSignals(True)
        for row in range(self.rules_table.rowCount()):
            if not self.rules_table.isRowHidden(row):
                item = self.rules_table.item(row, 0)
                if item:
                    item.setCheckState(state)
        self.rules_table.blockSignals(False)
        self._update_rule_counts()
        self._save_rule_settings()

    def _update_rule_counts(self):
        """Update the rule counter label, footer status, and KPI metrics."""
        total = len(self._rules)
        enabled = sum(
            1 for item in self._rule_checkboxes.values()
            if item.checkState() == Qt.Checked
        )
        visible = sum(
            1 for row in range(self.rules_table.rowCount())
            if not self.rules_table.isRowHidden(row)
        ) if hasattr(self, "rules_table") else total

        if visible < total:
            self.lbl_rules_count.setText(f"{enabled} of {total} validation rules enabled ({visible} matching filter)")
        else:
            self.lbl_rules_count.setText(f"{enabled} of {total} validation rules enabled")
        self.lbl_footer_status.setText(f"Ready • {enabled} validation rule(s) selected")
        if hasattr(self, "lbl_kpi_rules"):
            self.lbl_kpi_rules.setText(str(enabled))

    # -----------------------------------------------------------------------
    # Tab 3: Execution Logs
    # -----------------------------------------------------------------------
    def _create_tab_execution_logs(self) -> QWidget:
        """Create the Execution Logs tab with metrics, progress bar, and console."""
        colors = self._get_theme_colors()
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        # KPI Cards Row
        kpi_layout = QHBoxLayout()
        kpi_layout.setSpacing(10)

        self.lbl_kpi_rules = self._create_kpi_card(kpi_layout, "Rules Queued", "0", colors["title"])
        self.lbl_kpi_flagged = self._create_kpi_card(kpi_layout, "Inconsistencies Flagged", "0", colors["danger_text"])
        self.lbl_kpi_layers = self._create_kpi_card(kpi_layout, "Result Layers", "0", colors["success_text"])

        layout.addLayout(kpi_layout)

        # Progress Section
        progress_box = QVBoxLayout()
        progress_box.setSpacing(4)

        self.lbl_progress_status = QLabel("Status: Idle — Ready to run validation")
        self.lbl_progress_status.setStyleSheet(f"font-weight: bold; font-size: 11px; color: {colors['title']};")
        progress_box.addWidget(self.lbl_progress_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("validationProgressBar")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        progress_box.addWidget(self.progress_bar)

        layout.addLayout(progress_box)

        # Log Console Header & Utilities
        log_header = QHBoxLayout()
        log_title = QLabel("Execution Log Console:")
        log_title.setStyleSheet(f"font-weight: bold; color: {colors['title']};")
        log_header.addWidget(log_title)
        log_header.addStretch()

        btn_clear_log = QToolButton()
        btn_clear_log.setText("Clear")
        btn_clear_log.setToolTip("Clear the log console")
        btn_clear_log.clicked.connect(self._clear_log)
        log_header.addWidget(btn_clear_log)

        btn_copy_log = QToolButton()
        btn_copy_log.setText("Copy")
        btn_copy_log.setToolTip("Copy entire log content to clipboard")
        btn_copy_log.clicked.connect(self._copy_log)
        log_header.addWidget(btn_copy_log)

        btn_save_log = QToolButton()
        btn_save_log.setText("Save Log...")
        btn_save_log.setToolTip("Save console output to a text file")
        btn_save_log.clicked.connect(self._save_log)
        log_header.addWidget(btn_save_log)

        layout.addLayout(log_header)

        # Dark Styled Console
        self.txt_console = QTextEdit()
        self.txt_console.setObjectName("consoleLog")
        self.txt_console.setReadOnly(True)
        self.txt_console.setFont(QFont("Consolas", 10))
        layout.addWidget(self.txt_console, stretch=1)

        # Initial Welcome Log Message
        self._log_info("2027 CBMS Form 2 Map Validation (CBMS MV) initialized.")
        self._log_info("Algorithms dynamically discovered from gmd_scripts/cbms_mv.")
        self._log_info("Specify input filepaths in 'Data Config', select rules, and click 'Run Validation'.")

        return tab

    def _create_kpi_card(
        self,
        parent_layout: QHBoxLayout,
        title: str,
        initial_val: str,
        color_hex: str,
        on_click: Optional[Callable] = None,
    ) -> QLabel:
        """Helper to create stylized KPI counter card with optional click-to-filter action."""
        card = QFrame()
        card.setObjectName("kpiCard")
        if on_click:
            card.setCursor(Qt.PointingHandCursor)
            card.mousePressEvent = lambda e: on_click()
            card.setToolTip(f"Click to filter by: {title}")
        vbox = QVBoxLayout(card)
        vbox.setContentsMargins(10, 8, 10, 8)
        vbox.setSpacing(2)

        lbl_val = QLabel(initial_val)
        lbl_val.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {color_hex};")
        lbl_val.setAlignment(Qt.AlignCenter)

        colors = self._get_theme_colors()
        lbl_title = QLabel(title)
        lbl_title.setStyleSheet(f"font-size: 9.5px; color: {colors['text_secondary']}; text-transform: uppercase; font-weight: 700; letter-spacing: 0.5px;")
        lbl_title.setAlignment(Qt.AlignCenter)

        vbox.addWidget(lbl_val)
        vbox.addWidget(lbl_title)
        parent_layout.addWidget(card)

        return lbl_val

    # -----------------------------------------------------------------------
    # Bottom Action Bar
    # -----------------------------------------------------------------------
    def _create_bottom_action_bar(self) -> QWidget:
        """Create the bottom footer action bar."""
        colors = self._get_theme_colors()
        footer = QFrame()
        footer.setObjectName("bottomBar")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(8, 8, 8, 4)
        layout.setSpacing(10)

        # Small circular (i) button on bottom-left for Keyboard Shortcuts cheat sheet
        self.btn_shortcuts = QPushButton("i")
        self.btn_shortcuts.setObjectName("btnShortcuts")
        self.btn_shortcuts.setFixedSize(22, 22)
        self.btn_shortcuts.setCursor(Qt.PointingHandCursor)
        self.btn_shortcuts.setToolTip("Keyboard Shortcuts (F1 or Ctrl+/)")
        self.btn_shortcuts.setStyleSheet(f"""
            QPushButton#btnShortcuts {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_secondary']};
                border: 1px solid {colors['border']};
                border-radius: 11px;
                font-family: Georgia, serif;
                font-style: italic;
                font-weight: bold;
                font-size: 12px;
                padding: 0px;
            }}
            QPushButton#btnShortcuts:hover {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                border-color: {colors['accent_light_border']};
            }}
        """)
        self.btn_shortcuts.clicked.connect(self._show_shortcuts_dialog)
        layout.addWidget(self.btn_shortcuts)

        self.lbl_footer_status = QLabel("Ready")
        self.lbl_footer_status.setStyleSheet(f"color: {colors['text_secondary']}; font-size: 11px;")
        layout.addWidget(self.lbl_footer_status, stretch=1)

        # Unified Footer Progress Bar (auto-shown for every plugin process)
        self.footer_progress_bar = QProgressBar()
        self.footer_progress_bar.setObjectName("footerProgressBar")
        self.footer_progress_bar.setRange(0, 100)
        self.footer_progress_bar.setValue(0)
        self.footer_progress_bar.setTextVisible(True)
        self.footer_progress_bar.setFixedWidth(210)
        self.footer_progress_bar.setFixedHeight(18)
        self.footer_progress_bar.setStyleSheet(f"""
            QProgressBar#footerProgressBar {{
                background-color: {colors['surface_elevated']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                text-align: center;
                font-size: 10px;
                color: {colors['text_primary']};
            }}
            QProgressBar#footerProgressBar::chunk {{
                background-color: {colors['accent']};
                border-radius: 3px;
            }}
        """)
        self.footer_progress_bar.setVisible(False)
        self._footer_progress_hide_timer = QTimer(self)
        self._footer_progress_hide_timer.setSingleShot(True)
        self._footer_progress_hide_timer.setInterval(450)
        self._footer_progress_hide_timer.timeout.connect(
            lambda: self.footer_progress_bar.setVisible(False)
            if (is_valid_qobject(self) and hasattr(self, "footer_progress_bar") and is_valid_qobject(self.footer_progress_bar))
            else None
        )
        layout.addWidget(self.footer_progress_bar)

        self.btn_reset = QPushButton("Reset Form")
        ic_reset = QgsApplication.getThemeIcon("mActionUndo.svg")
        if not ic_reset.isNull():
            self.btn_reset.setIcon(ic_reset)
        self.btn_reset.clicked.connect(self._reset_form)
        layout.addWidget(self.btn_reset)

        self.btn_close = QPushButton("Close")
        ic_close = QgsApplication.getThemeIcon("mActionCancel.svg")
        if not ic_close.isNull():
            self.btn_close.setIcon(ic_close)
        self.btn_close.clicked.connect(self.close)
        layout.addWidget(self.btn_close)

        self.btn_run = QPushButton("  Run Validation  ")
        self.btn_run.setObjectName("btnRun")
        ic_run = QgsApplication.getThemeIcon("mActionStart.svg")
        if not ic_run.isNull():
            self.btn_run.setIcon(ic_run)
        self.btn_run.setShortcut("Ctrl+Return")
        self.btn_run.setToolTip("Run Map Validation (Ctrl+Enter)")
        self.btn_run.clicked.connect(self.run_validation)
        layout.addWidget(self.btn_run)

        return footer

    def _start_process_progress(
        self,
        label: str = "Processing...",
        maximum: int = 100,
        initial: int = 5,
        total_items: Optional[int] = None,
    ) -> None:
        """Show and initialize the unified bottom progress bar with optional item count (e.g. '0 / 15 (0%)')."""
        if not is_valid_qobject(self):
            return
        if hasattr(self, "_footer_progress_hide_timer") and self._footer_progress_hide_timer:
            self._footer_progress_hide_timer.stop()
        self._footer_progress_total = int(total_items) if (total_items is not None and int(total_items) > 0) else None
        if hasattr(self, "footer_progress_bar") and is_valid_qobject(self.footer_progress_bar):
            if self._footer_progress_total is not None:
                self.footer_progress_bar.setRange(0, self._footer_progress_total)
                init_c = max(0, min(int(initial), self._footer_progress_total))
                self.footer_progress_bar.setValue(init_c)
                pct = int((init_c / self._footer_progress_total) * 100)
                self.footer_progress_bar.setFormat(f"{init_c:,} / {self._footer_progress_total:,} ({pct}%)")
            else:
                self.footer_progress_bar.setRange(0, maximum)
                if maximum > 0:
                    self.footer_progress_bar.setValue(max(0, min(initial, maximum)))
                self.footer_progress_bar.setFormat("%p%")
            self.footer_progress_bar.setVisible(True)
        if label and hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(label)
        QApplication.processEvents()

    def _update_process_progress(
        self,
        value: int,
        label: Optional[str] = None,
        total_items: Optional[int] = None,
    ) -> None:
        """Update the unified bottom progress bar value, item count format ('current / total (%)'), and status."""
        if not is_valid_qobject(self):
            return
        if total_items is not None and int(total_items) > 0:
            self._footer_progress_total = int(total_items)
        if hasattr(self, "footer_progress_bar") and is_valid_qobject(self.footer_progress_bar):
            if not self.footer_progress_bar.isVisible():
                self.footer_progress_bar.setVisible(True)
            tot = getattr(self, "_footer_progress_total", None)
            if tot is not None and tot > 0:
                if self.footer_progress_bar.maximum() != tot:
                    self.footer_progress_bar.setRange(0, tot)
                cur = max(0, min(int(value), tot))
                pct = int((cur / tot) * 100)
                self.footer_progress_bar.setValue(cur)
                self.footer_progress_bar.setFormat(f"{cur:,} / {tot:,} ({pct}%)")
            else:
                if self.footer_progress_bar.maximum() == 0:
                    self.footer_progress_bar.setRange(0, 100)
                self.footer_progress_bar.setValue(max(0, min(int(value), self.footer_progress_bar.maximum())))
                self.footer_progress_bar.setFormat("%p%")
        if label and hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(label)
        QApplication.processEvents()

    def _finish_process_progress(self, final_label: Optional[str] = None, hide_delay_ms: int = 450) -> None:
        """Complete and smoothly auto-hide the unified bottom progress bar."""
        if not is_valid_qobject(self):
            return
        if hasattr(self, "footer_progress_bar") and is_valid_qobject(self.footer_progress_bar):
            tot = getattr(self, "_footer_progress_total", None)
            if tot is not None and tot > 0:
                self.footer_progress_bar.setRange(0, tot)
                self.footer_progress_bar.setValue(tot)
                self.footer_progress_bar.setFormat(f"{tot:,} / {tot:,} (100%)")
            else:
                if self.footer_progress_bar.maximum() == 0:
                    self.footer_progress_bar.setRange(0, 100)
                self.footer_progress_bar.setValue(100)
                self.footer_progress_bar.setFormat("%p%")
            if hasattr(self, "_footer_progress_hide_timer") and self._footer_progress_hide_timer:
                self._footer_progress_hide_timer.start(hide_delay_ms)
        self._footer_progress_total = None
        if final_label and hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(final_label)
        QApplication.processEvents()

    # -----------------------------------------------------------------------
    # Styling & Theming
    # -----------------------------------------------------------------------
    def _apply_styling(self):
        """Apply modern, polished stylesheets conforming to Gemma plugin standards."""
        colors = self._get_theme_colors()
        qss = f"""
            QDialog {{
                background-color: {colors['dialog_bg']};
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", sans-serif;
                font-size: 11.5px;
                color: {colors['text_primary']};
            }}
            QWidget {{
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", sans-serif;
                color: {colors['text_primary']};
            }}
            #topNavBar {{
                background-color: transparent;
                border: none;
            }}
            #topNavBar QToolButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['title']};
                font-weight: 600;
                padding: 5px 11px;
                border-radius: 5px;
                border: 1px solid {colors['border']};
                font-size: 11px;
            }}
            #topNavBar QToolButton[compact="true"] {{
                padding: 5px 7px;
            }}
            #topNavBar QToolButton:hover {{
                background-color: {colors['surface_hover']};
                color: {colors['accent']};
                border: 1px solid {colors['border_focus']};
            }}
            #topNavBar QToolButton:checked {{
                background-color: {colors['accent_light']};
                color: {colors['accent_light_text']};
                border: 1px solid {colors['accent_light_border']};
            }}
            QDockWidget {{
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", sans-serif;
                font-size: 11px;
                color: {colors['text_primary']};
                background-color: {colors['dialog_bg']};
            }}
            QDockWidget::title {{
                background-color: {colors['surface_elevated']};
                padding: 6px 10px;
                border-bottom: 1px solid {colors['border']};
                font-weight: bold;
                color: {colors['title']};
            }}
            #sectionGroup {{
                font-weight: 600;
                font-size: 12px;
                color: {colors['title']};
                border: 1px solid {colors['border']};
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 12px;
                background-color: {colors['surface_bg']};
            }}
            #sectionGroup::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 8px;
                color: {colors['title']};
            }}
            #kpiCard {{
                background-color: {colors['card_bg']};
                border: 1px solid {colors['border_subtle']};
                border-radius: 6px;
            }}
            #kpiCard:hover {{
                border-color: {colors['border']};
                background-color: {colors['card_hover_bg']};
            }}
            #validationProgressBar {{
                border: 1px solid {colors['border']};
                border-radius: 4px;
                text-align: center;
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                height: 18px;
                font-size: 10px;
                font-weight: 600;
            }}
            #validationProgressBar::chunk {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {colors['accent']}, stop:1 {colors['title']});
                border-radius: 3px;
            }}
            #consoleLog {{
                background-color: {colors['console_bg']};
                color: {colors['console_text']};
                border: 1px solid {colors['console_border']};
                border-radius: 6px;
                padding: 8px;
                font-family: "Consolas", "Cascadia Code", monospace;
                font-size: 10.5px;
                line-height: 1.4;
            }}
            #btnRun {{
                background-color: {colors['accent']};
                color: #FFFFFF;
                font-weight: 600;
                padding: 7px 18px;
                border-radius: 5px;
                border: none;
                font-size: 11.5px;
            }}
            #btnRun:hover {{
                background-color: {colors['accent_hover']};
            }}
            #btnRun:pressed {{
                background-color: {colors['accent_pressed']};
            }}
            #btnRun:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
            }}
            QTableWidget {{
                background-color: {colors['surface_bg']};
                border: 1px solid {colors['border']};
                border-radius: 4px;
                gridline-color: {colors['table_grid']};
                font-size: 11px;
                color: {colors['text_primary']};
            }}
            QTableWidget::item:selected {{
                background-color: {colors['selected_item_bg']};
                color: {colors['selected_item_text']};
            }}
            QHeaderView::section {{
                background-color: {colors['table_header_bg']};
                color: {colors['text_primary']};
                font-size: 11px;
                font-weight: 600;
                padding: 6px 8px;
                border: none;
                border-bottom: 1px solid {colors['border']};
            }}
            QTabWidget::pane {{
                border: 1px solid {colors['border']};
                background-color: {colors['surface_bg']};
                border-radius: 4px;
            }}
            QTabBar::tab {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_secondary']};
                font-size: 11px;
                font-weight: 600;
                padding: 6px 16px;
                min-width: 90px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background-color: {colors['surface_bg']};
                color: {colors['title']};
                border: 1px solid {colors['border']};
                border-bottom-color: {colors['surface_bg']};
            }}
            #resultsTabWidget QTabBar::tab {{
                min-width: 100px;
                padding: 6px 16px;
            }}
            QTabBar QToolButton {{
                background-color: {colors['surface_elevated']};
                border: 1px solid {colors['border']};
                border-radius: 3px;
                margin: 2px;
                padding: 1px;
            }}
            QTabBar QToolButton:hover {{
                background-color: {colors['surface_hover']};
                border-color: {colors['border_focus']};
            }}
            QLineEdit {{
                font-size: 11px;
                padding: 4px 8px;
                border: 1px solid {colors['border']};
                border-radius: 4px;
                background-color: {colors['surface_bg']};
                color: {colors['text_primary']};
            }}
            QLineEdit:focus {{
                border-color: {colors['border_focus']};
            }}
            QPushButton {{
                background-color: {colors['surface_elevated']};
                color: {colors['text_primary']};
                border: 1px solid {colors['border']};
                font-size: 11px;
                font-weight: 600;
                border-radius: 4px;
                padding: 5px 14px;
                min-width: 60px;
                min-height: 20px;
                outline: none;
            }}
            QPushButton:hover {{
                background-color: {colors['surface_hover']};
                border-color: {colors['border_focus']};
                color: {colors['title']};
            }}
            QPushButton:pressed {{
                background-color: {colors['border']};
            }}
            QPushButton:focus {{
                border-color: {colors['border_focus']};
            }}
            QPushButton:disabled {{
                background-color: {colors['disabled_bg']};
                color: {colors['disabled_text']};
                border-color: {colors['disabled_border']};
            }}
            QMessageBox {{
                background-color: {colors['surface_bg']};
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
            QGroupBox {{
                font-weight: 600;
                border: 1px solid {colors['border']};
                border-radius: 6px;
                margin-top: 10px;
                padding-top: 12px;
                background-color: {colors['surface_bg']};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 8px;
                color: {colors['title']};
            }}
            QRadioButton, QCheckBox {{
                color: {colors['text_primary']};
                spacing: 6px;
            }}
        """
        self.setStyleSheet(qss)
        if getattr(self, "_dock_widget", None):
            self._dock_widget.setStyleSheet(qss)

    # -----------------------------------------------------------------------
    # Logging Utilities
    # -----------------------------------------------------------------------
    def _get_timestamp(self) -> str:
        return datetime.datetime.now().strftime("%H:%M:%S")

    def _log_info(self, message: str):
        ts = self._get_timestamp()
        html = f"<span style='color: #48BB78;'>[{ts}]</span> <span style='color: #63B3ED;'>[INFO]</span> {message}"
        self.txt_console.append(html)
        self.txt_console.moveCursor(QTextCursor.End)

    def _log_step(self, step: str, message: str):
        ts = self._get_timestamp()
        html = f"<span style='color: #48BB78;'>[{ts}]</span> <span style='color: #ECC94B;'>[{step}]</span> <b>{message}</b>"
        self.txt_console.append(html)
        self.txt_console.moveCursor(QTextCursor.End)

    def _log_warning(self, message: str):
        ts = self._get_timestamp()
        html = f"<span style='color: #48BB78;'>[{ts}]</span> <span style='color: #ED8936;'>[WARNING]</span> {message}"
        self.txt_console.append(html)
        self.txt_console.moveCursor(QTextCursor.End)

    def _log_error(self, message: str):
        ts = self._get_timestamp()
        html = f"<span style='color: #48BB78;'>[{ts}]</span> <span style='color: #F56565;'>[ERROR]</span> <b>{message}</b>"
        self.txt_console.append(html)
        self.txt_console.moveCursor(QTextCursor.End)

    def _log_success(self, message: str):
        ts = self._get_timestamp()
        html = f"<span style='color: #48BB78;'>[{ts}]</span> <span style='color: #48BB78;'>[SUCCESS]</span> <b>{message}</b>"
        self.txt_console.append(html)
        self.txt_console.moveCursor(QTextCursor.End)

    def _clear_log(self):
        self.txt_console.clear()

    def _copy_log(self):
        self.txt_console.selectAll()
        self.txt_console.copy()
        cursor = self.txt_console.textCursor()
        cursor.clearSelection()
        self.txt_console.setTextCursor(cursor)
        self.lbl_footer_status.setText("Log copied to clipboard")

    def _save_log(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save Validation Log", "cbms_mv_log.txt", "Text Files (*.txt);;All Files (*.*)"
        )
        if filename:
            try:
                with open(filename, "w", encoding="utf-8") as f:
                    f.write(self.txt_console.toPlainText())
                self._log_success(f"Log successfully saved to: {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Save Failed", f"Could not save the log file:\n{e}")

    # -----------------------------------------------------------------------
    # Form Reset
    # -----------------------------------------------------------------------
    def _reset_form(self):
        """Reset inputs, table selections, and results to defaults after user confirmation."""
        reply = QMessageBox.question(
            self,
            "Reset Form",
            "Are you sure you want to reset the form?\n\n"
            "This will clear all selected input files, validation results, and reset rule selections.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        self.file_form2.setFilePath("")
        self.file_points.setFilePath("")
        self.file_base.setFilePath("")
        if hasattr(self, "file_satellite"):
            self.file_satellite.setFilePath("")
        if hasattr(self, "chk_use_google_sat"):
            self.chk_use_google_sat.setChecked(False)
        self.radio_memory.setChecked(True)
        self.file_widget_gpkg.setFilePath("")
        self.settings.remove(SETTINGS_KEY_SELECTED_RULES)
        self._set_all_rules_checked(True)
        self.progress_bar.setValue(0)
        self.lbl_progress_status.setText("Status: Idle — Ready to run validation")
        self.lbl_kpi_flagged.setText("0")
        self.lbl_kpi_layers.setText("0")
        self._pending_json_edits.clear()
        self._has_unsaved_table_edits = False
        self._result_layers.clear()
        self._execution_summary.clear()
        if hasattr(self, "results_tab_widget"):
            self.results_tab_widget.clear()
        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        if hasattr(self, "results_stack"):
            self.results_stack.setCurrentIndex(0)
        self._on_inputs_changed()
        self._log_info("Form reset to default settings.")

    # -----------------------------------------------------------------------
    # Dynamic Algorithm Loader
    # -----------------------------------------------------------------------
    def _get_algorithm_instance(self, val_id: str) -> Optional[QgsProcessingAlgorithm]:
        """
        Locate and instantiate a QgsProcessingAlgorithm for the given val_id.
        Tries:
          1. QgsApplication.processingRegistry() (if registered in GmdPipelineProvider)
          2. Package relative import: ...gmd_scripts.cbms_mv.{val_id}
          3. Direct file location spec loader
        """
        alg = None
        # 1. Processing registry check
        try:
            reg_alg = QgsApplication.processingRegistry().algorithmById(f"gmd_pipeline:{val_id}")
            if reg_alg:
                alg = reg_alg.createInstance()
        except Exception:
            alg = None

        # 2. Package relative import
        if not alg:
            try:
                import importlib
                mod = importlib.import_module(f"...gmd_scripts.cbms_mv.{val_id}", package=__package__)
                for attr in dir(mod):
                    cls = getattr(mod, attr)
                    if (
                        isinstance(cls, type)
                        and issubclass(cls, QgsProcessingAlgorithm)
                        and cls is not QgsProcessingAlgorithm
                    ):
                        alg = cls()
                        break
            except Exception:
                pass

        # 3. Direct file spec loader fallback
        if not alg:
            file_path = os.path.join(self.cbms_mv_dir, f"{val_id}.py")
            if os.path.exists(file_path):
                try:
                    import importlib.util
                    spec = importlib.util.spec_from_file_location(f"gmd_scripts.cbms_mv.{val_id}", file_path)
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        mod.__package__ = "gmd_scripts.cbms_mv"
                        spec.loader.exec_module(mod)
                        for attr in dir(mod):
                            cls = getattr(mod, attr)
                            if (
                                isinstance(cls, type)
                                and issubclass(cls, QgsProcessingAlgorithm)
                                and cls is not QgsProcessingAlgorithm
                            ):
                                alg = cls()
                                break
                except Exception as exc:
                    self._log_error(f"Could not load algorithm file '{val_id}.py': {exc}")

        # Ensure initAlgorithm() has been called so parameterDefinitions() is populated
        if alg and hasattr(alg, "initAlgorithm"):
            try:
                if not alg.parameterDefinitions():
                    alg.initAlgorithm()
            except Exception:
                pass

        return alg

    def _remove_layer_group(self, group_name: str) -> bool:
        """
        Detect if group_name exists in the layer tree. If it does, remove all its layers
        from the project and remove the group node. Returns True if removed, False otherwise.
        """
        proj = self.project if self.project else QgsProject.instance()
        root = proj.layerTreeRoot()
        grp = root.findGroup(group_name)
        if grp:
            layer_ids = [tree_layer.layerId() for tree_layer in grp.findLayers() if tree_layer and tree_layer.layerId()]
            if layer_ids:
                proj.removeMapLayers(layer_ids)
            still_grp = root.findGroup(group_name)
            if still_grp:
                root.removeChildNode(still_grp)
            return True
        return False

    def _get_or_create_layer_group(self, group_name: str):
        """Find or create a top-level group in the QGIS Layer Tree."""
        proj = self.project if self.project else QgsProject.instance()
        root = proj.layerTreeRoot()
        grp = root.findGroup(group_name)
        if not grp:
            grp = root.insertGroup(0, group_name)
        return grp

    def _discover_gpkg_sublayer_uris_and_names(self, gpkg_path: str) -> List[tuple]:
        """Discover all vector sublayer names and URIs inside a GeoPackage file."""
        sublayer_items = []

        # Strategy 1: QgsProviderRegistry OGR provider metadata
        try:
            md = QgsProviderRegistry.instance().providerMetadata("ogr")
            if md:
                subs = md.sublayers(gpkg_path)
                for sub in subs:
                    uri = sub.uri() if hasattr(sub, "uri") else f"{gpkg_path}|layername={sub.name()}"
                    name = sub.name() if hasattr(sub, "name") else os.path.basename(gpkg_path)
                    sublayer_items.append((uri, name))
        except Exception:
            pass

        # Strategy 2: SQLite gpkg_contents table query fallback
        if not sublayer_items:
            try:
                import sqlite3
                conn = sqlite3.connect(gpkg_path)
                cursor = conn.cursor()
                cursor.execute("SELECT table_name FROM gpkg_contents WHERE data_type IN ('features', 'attributes')")
                rows = cursor.fetchall()
                conn.close()
                for r in rows:
                    tname = r[0]
                    sub_uri = f"{gpkg_path}|layername={tname}"
                    sublayer_items.append((sub_uri, tname))
            except Exception:
                pass

        # Strategy 3: Single layer fallback if no sublayers discovered
        if not sublayer_items:
            sublayer_items.append((gpkg_path, os.path.basename(gpkg_path)))

        return sublayer_items

    def _load_primary_input_sources_if_requested(
        self, form2_path: str, points_path: str, base_path: str, satellite_path: str = ""
    ):
        """Load checked primary input data sources into their own QGIS Layer Group."""
        if not hasattr(self, "chk_load_inputs_canvas") or not self.chk_load_inputs_canvas.isChecked():
            return

        proj = self.project if self.project else QgsProject.instance()
        group_name = "2027 CBMS Primary Inputs"
        inputs_group = self._get_or_create_layer_group(group_name)

        # 1. Form 2 Data File (.csv / .json)
        if form2_path and os.path.exists(form2_path) and not self._find_existing_form2_layer():
            try:
                layer_name = f"Form 2 ({os.path.basename(form2_path)})"
                if form2_path.lower().endswith(".csv"):
                    self._log_info(f"Loading Form 2 CSV into QGIS Layers via load_cbms_csv_to_layer: {os.path.basename(form2_path)}")
                    table_layer = load_cbms_csv_to_layer(form2_path, layer_name=layer_name, add_to_project=False)
                else:
                    self._log_info(f"Loading Form 2 JSON into QGIS Layers via load_cbms_json_to_layer: {os.path.basename(form2_path)}")
                    table_layer = load_cbms_json_to_layer(form2_path, layer_name=layer_name, add_to_project=False)

                if table_layer and table_layer.isValid():
                    proj.addMapLayer(table_layer, False)
                    inputs_group.addLayer(table_layer)
                    self._connect_layer_dirty_signals(table_layer)
                    self._log_success(f"Form 2 table layer '{layer_name}' loaded into group '{group_name}'.")
                else:
                    self._log_error(f"Form 2 table layer is invalid: {form2_path}")
            except Exception as e:
                self._log_error(f"Failed to load Form 2 into QGIS Layers: {e}")

        # 2. Geotagged Building Points (.geojson)
        if points_path and os.path.exists(points_path) and not self._find_existing_main_building_layer():
            try:
                self._log_info(f"Loading Geotagged Building Points into QGIS Layers: {os.path.basename(points_path)}")
                layer_name = f"Building Points ({os.path.basename(points_path)})"
                pt_layer = QgsVectorLayer(points_path, layer_name, "ogr")
                if pt_layer.isValid():
                    proj.addMapLayer(pt_layer, False)
                    inputs_group.addLayer(pt_layer)
                    self._connect_layer_dirty_signals(pt_layer)
                    self._log_success(f"Building Points layer '{layer_name}' loaded into group '{group_name}'.")
                else:
                    self._log_error(f"Geotagged Building Points layer is invalid: {points_path}")
            except Exception as e:
                self._log_error(f"Failed to load Geotagged Building Points into QGIS Layers: {e}")

        # 3. Base Layers (.gpkg) - Loads ALL sublayers in the GPKG file into group
        if base_path and os.path.exists(base_path):
            try:
                self._log_info(f"Loading all Base Layers GPKG sublayers into group '{group_name}': {os.path.basename(base_path)}")
                sublayer_items = self._discover_gpkg_sublayer_uris_and_names(base_path)
                loaded_count = 0

                for sub_uri, sub_name in sublayer_items:
                    blayer = QgsVectorLayer(sub_uri, sub_name, "ogr")
                    if blayer.isValid():
                        proj.addMapLayer(blayer, False)
                        inputs_group.addLayer(blayer)
                        loaded_count += 1
                    self._log_success(f"Successfully loaded {loaded_count} Base Layer(s) into group '{group_name}'.")
                else:
                    self._log_error(f"Could not load any valid sublayers from Base Layers GPKG: {base_path}")
            except Exception as e:
                self._log_error(f"Failed to load Base Layers into QGIS Layers Panel: {e}")

        # Uncheck canvas loading checkbox after loading inputs to prevent duplicate loading
        self.chk_load_inputs_canvas.setChecked(False)
        self._user_toggled_load_inputs = False

    def _load_satellite_imagery_if_needed(self, satellite_path: str = "") -> None:
        """
        Load local Satellite Image (pppmm_img.gpkg) raster at the bottom of the QGIS Layers Panel,
        or fall back to online Google Satellite (XYZ) if no valid local file is set and checkbox is checked.
        Always deduplicates against already-loaded layers so it is safe to call on every run.
        """
        proj = self.project if self.project else QgsProject.instance()
        if not proj:
            return
        root = proj.layerTreeRoot()

        # Priority 1: Local Satellite Image (pppmm_img.gpkg / .tif / .mbtiles)
        if satellite_path and os.path.exists(satellite_path):
            try:
                norm_sat = os.path.normcase(os.path.abspath(satellite_path))
                already_loaded = any(
                    isinstance(lyr, QgsRasterLayer)
                    and lyr.isValid()
                    and norm_sat in os.path.normcase(lyr.source().replace("/", os.sep))
                    for lyr in proj.mapLayers().values()
                )
                if already_loaded:
                    return

                sat_layers_to_add: List[Tuple[str, str, str]] = []
                # 1a. Try QGIS Provider Registry sublayer discovery
                try:
                    sublayers = QgsProviderRegistry.instance().querySublayers(satellite_path)
                    for sub in sublayers:
                        if sub.type() == QgsMapLayer.RasterLayer or str(sub.providerKey()).lower() == "gdal":
                            sat_layers_to_add.append((
                                sub.uri(),
                                sub.name() or os.path.splitext(os.path.basename(satellite_path))[0],
                                sub.providerKey() or "gdal",
                            ))
                except Exception:
                    pass

                # 1b. Bulletproof sqlite3 lookup for GeoPackage raster tile tables
                if not sat_layers_to_add and satellite_path.lower().endswith(".gpkg"):
                    try:
                        import sqlite3
                        conn = sqlite3.connect(satellite_path)
                        try:
                            cur = conn.execute(
                                "SELECT table_name FROM gpkg_contents "
                                "WHERE lower(data_type) IN ('tiles', '2d-gridded-coverage')"
                            )
                            for (tbl_name,) in cur.fetchall():
                                if tbl_name:
                                    sat_layers_to_add.append((
                                        f"GPKG:{satellite_path}:{tbl_name}",
                                        str(tbl_name),
                                        "gdal",
                                    ))
                        finally:
                            conn.close()
                    except Exception:
                        pass

                # 1c. Direct GDAL fallback
                if not sat_layers_to_add:
                    sat_layers_to_add.append((
                        satellite_path,
                        os.path.splitext(os.path.basename(satellite_path))[0],
                        "gdal",
                    ))

                sat_loaded = 0
                for s_uri, s_name, s_prov in sat_layers_to_add:
                    rlayer = QgsRasterLayer(s_uri, s_name, s_prov)
                    if rlayer.isValid():
                        proj.addMapLayer(rlayer, False)
                        if root is not None:
                            root.insertLayer(-1, rlayer)
                        else:
                            proj.addMapLayer(rlayer)
                        sat_loaded += 1
                if sat_loaded > 0:
                    self._log_success(
                        f"Loaded local Satellite Image '{os.path.basename(satellite_path)}' ({sat_loaded} raster layer(s)) at bottom of Layers Panel."
                    )
                    if self.iface and self.iface.mapCanvas():
                        self.iface.mapCanvas().refresh()
                else:
                    self._log_error(f"Could not load valid raster layer from Satellite Image: {satellite_path}")
            except Exception as e:
                self._log_error(f"Failed to load local Satellite Image into QGIS Layers Panel: {e}")
            return

        # Priority 2 (Fallback): Online Google Satellite XYZ
        if hasattr(self, "chk_use_google_sat") and self.chk_use_google_sat.isChecked():
            try:
                has_google_sat = any(
                    isinstance(lyr, QgsRasterLayer)
                    and lyr.isValid()
                    and (
                        "mt1.google.com/vt/lyrs" in lyr.source().lower()
                        or lyr.name().strip().lower() == "google satellite"
                    )
                    for lyr in proj.mapLayers().values()
                )
                if not has_google_sat:
                    glayer = QgsRasterLayer(GOOGLE_SATELLITE_XYZ_URI, "Google Satellite", "wms")
                    if glayer.isValid():
                        proj.addMapLayer(glayer, False)
                        if root is not None:
                            root.insertLayer(-1, glayer)
                        else:
                            proj.addMapLayer(glayer)
                        self._log_success("Loaded online Google Satellite (XYZ) at bottom of Layers Panel.")
                        if self.iface and self.iface.mapCanvas():
                            self.iface.mapCanvas().refresh()
                    else:
                        self._log_warning("Could not initialize online Google Satellite (XYZ) layer (check internet connection).")
            except Exception as e:
                self._log_warning(f"Failed to load online Google Satellite (XYZ): {e}")

    # -----------------------------------------------------------------------
    # Lightweight Audit & Session Metadata Helpers
    # -----------------------------------------------------------------------
    def _get_plugin_version(self) -> str:
        """Read plugin version from metadata.txt (cached on instance)."""
        cached = getattr(self, "_cached_plugin_version", None)
        if cached is not None:
            return cached
        version = "unknown"
        try:
            meta_path = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "..", "metadata.txt")
            )
            if os.path.exists(meta_path):
                with open(meta_path, "r", encoding="utf-8") as fh:
                    for line in fh:
                        if line.strip().lower().startswith("version="):
                            version = line.split("=", 1)[1].strip()
                            break
        except Exception:
            pass
        self._cached_plugin_version = version
        return version

    @staticmethod
    def _collect_file_meta(path: str) -> Optional[Dict[str, Any]]:
        """Collect lightweight OS stat metadata (size and modified timestamp) for a file."""
        if not path or not os.path.exists(path):
            return None
        try:
            st = os.stat(path)
            return {
                "path": path,
                "filename": os.path.basename(path),
                "size_bytes": st.st_size,
                "modified_at": datetime.datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            }
        except Exception:
            return {"path": path, "filename": os.path.basename(path)}

    @staticmethod
    def _count_csv_rows_fast(csv_path: str) -> Optional[int]:
        """Fast binary-chunk line count for CSV files (excludes header row)."""
        try:
            newline_count = 0
            last_byte = b""
            with open(csv_path, "rb") as fh:
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    newline_count += chunk.count(b"\n")
                    last_byte = chunk[-1:]
            if newline_count == 0 and not last_byte:
                return 0
            total_lines = newline_count + (0 if last_byte == b"\n" else 1)
            return max(0, total_lines - 1)
        except Exception:
            return None

    def _collect_dataset_stats(
        self,
        form2_path: str,
        points_path: str,
        base_path: str,
        satellite_path: str = "",
    ) -> Dict[str, Any]:
        """Collect lightweight dataset counts and geographic scope for audit logs."""
        form2_meta = self._collect_file_meta(form2_path) or {}
        if form2_path and os.path.exists(form2_path):
            ext = os.path.splitext(form2_path)[1].lower()
            form2_meta["format"] = ext.lstrip(".") or "unknown"
            if ext == ".csv":
                form2_meta["row_count"] = self._count_csv_rows_fast(form2_path)
            elif ext == ".json":
                try:
                    if os.path.getsize(form2_path) <= 50 * 1024 * 1024:
                        with open(form2_path, "r", encoding="utf-8") as fh:
                            parsed = json.load(fh)
                        if isinstance(parsed, list):
                            form2_meta["row_count"] = len(parsed)
                        elif isinstance(parsed, dict):
                            for key in ("data", "records", "features", "rows"):
                                if isinstance(parsed.get(key), list):
                                    form2_meta["row_count"] = len(parsed[key])
                                    break
                except Exception:
                    pass

        points_meta = self._collect_file_meta(points_path) or {}
        if points_path and os.path.exists(points_path):
            try:
                lyr = QgsVectorLayer(points_path, "_cbms_mv_audit_pts", "ogr")
                if lyr.isValid():
                    field_names = [f.name() for f in lyr.fields()]
                    lower_map = {n.lower(): idx for idx, n in enumerate(field_names)}
                    del_idx = lower_map.get("is_deleted", lower_map.get("sf_is_deleted"))
                    ea_idx = lower_map.get("ea_geocode", lower_map.get("sf_ea_geocode"))

                    subset_indices = [idx for idx in (del_idx, ea_idx) if idx is not None]
                    req = QgsFeatureRequest()
                    req.setFlags(QgsFeatureRequest.NoGeometry)
                    req.setSubsetOfAttributes(subset_indices)

                    total_pts = 0
                    deleted_pts = 0
                    ea_set = set()
                    for feat in lyr.getFeatures(req):
                        total_pts += 1
                        if del_idx is not None:
                            dv = feat[del_idx]
                            if dv is True or (
                                dv is not None
                                and dv != NULL
                                and str(dv).strip().lower() in ("true", "1", "t", "yes", "deleted")
                            ):
                                deleted_pts += 1
                        if ea_idx is not None:
                            ev = feat[ea_idx]
                            if ev is not None and ev != NULL:
                                es = str(ev).strip()
                                if es and es.lower() not in ("null", "none", "nan"):
                                    ea_set.add(es)

                    points_meta["total_features"] = total_pts
                    points_meta["deleted_features"] = deleted_pts
                    points_meta["active_features"] = max(0, total_pts - deleted_pts)
                    points_meta["ea_geocode_count"] = len(ea_set)
                    sorted_eas = sorted(ea_set)
                    points_meta["ea_geocodes"] = sorted_eas[:50]
                    if len(sorted_eas) > 50:
                        points_meta["ea_geocodes_truncated"] = True
            except Exception:
                pass

        base_meta = self._collect_file_meta(base_path)
        if base_meta is not None:
            sublayer_counts: Dict[str, int] = {}
            try:
                for sub_uri, sub_name in self._discover_gpkg_sublayer_uris_and_names(base_path):
                    bl = QgsVectorLayer(sub_uri, sub_name, "ogr")
                    if bl.isValid():
                        sublayer_counts[sub_name] = bl.featureCount()
            except Exception:
                pass
            base_meta["sublayers"] = sublayer_counts

        if satellite_path and os.path.exists(satellite_path):
            sat_source = satellite_path
        elif hasattr(self, "chk_use_google_sat") and self.chk_use_google_sat.isChecked():
            sat_source = "Google Satellite (Online XYZ)"
        else:
            sat_source = None

        return {
            "form2": form2_meta,
            "points": points_meta,
            "base_layers": base_meta,
            "satellite": sat_source,
        }

    # -----------------------------------------------------------------------
    # Execution Logic: Iterating Selected Algorithms
    # -----------------------------------------------------------------------
    def run_validation(
        self,
        checked: bool = False,
        auto_rerun: bool = False,
        resolved_val_id: Optional[str] = None,
        saved_msg: str = "",
    ):
        """
        Execute the validation pipeline by iterating through the enabled
        algorithms in gmd_scripts/cbms_mv and passing the three standardized
        Input Data Sources.
        """
        if processing is None:
            QMessageBox.critical(
                self,
                "Cannot Run Checks",
                "The QGIS Processing tools are not available. Please enable the Processing plugin in QGIS.",
            )
            return

        form2_path = self.file_form2.filePath().strip()
        points_path = self.file_points.filePath().strip()
        base_path = self.file_base.filePath().strip()
        satellite_path = self.file_satellite.filePath().strip() if hasattr(self, "file_satellite") else ""

        # 1. Verify primary file inputs
        if not form2_path:
            QMessageBox.warning(
                self,
                "Form 2 File Missing",
                "Please choose the Form 2 data file in the 'Data Config' tab.",
            )
            self._switch_to_config(0)
            return

        if not points_path:
            QMessageBox.warning(
                self,
                "Building Points File Missing",
                "Please choose the Building Points file in the 'Data Config' tab.",
            )
            self._switch_to_config(0)
            return

        if not os.path.exists(form2_path):
            QMessageBox.critical(
                self,
                "File Not Found",
                f"The Form 2 data file could not be found:\n{form2_path}",
            )
            self._switch_to_config(0)
            return

        if not os.path.exists(points_path):
            QMessageBox.critical(
                self,
                "File Not Found",
                f"The Building Points file could not be found:\n{points_path}",
            )
            self._switch_to_config(0)
            return

        # 1b. If user clicks Run Validation manually while unsaved partial edits exist, prompt Save / Discard / Cancel
        if not auto_rerun and hasattr(self, "_has_unsaved_changes") and self._has_unsaved_changes():
            reply = QMessageBox.question(
                self,
                "Unsaved Changes",
                "You have unsaved changes from a recent fix or edit.\n\n"
                "• Click 'Save' to permanently save your changes before running validation.\n"
                "• Click 'Discard' to discard unsaved changes and return to the original files.\n"
                "• Click 'Cancel' to stay on your current work.",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Save,
            )
            if reply == QMessageBox.Cancel:
                return
            elif reply == QMessageBox.Save:
                if not self._save_changes(skip_rerun=True):
                    return
            elif reply == QMessageBox.Discard:
                self._discard_changes(skip_rerun=True)

        self._cached_f2_index = None
        self._cached_ref_bldg_index = None
        if hasattr(self, "_uncommitted_fid_map") and isinstance(self._uncommitted_fid_map, dict):
            self._uncommitted_fid_map.clear()

        # 2. Get enabled validation rules
        selected_rules = [
            rule for rule in self._rules
            if self._rule_checkboxes[rule["id"]].checkState() == Qt.Checked
        ]

        if not selected_rules:
            QMessageBox.warning(
                self,
                "No Checks Selected",
                "Please tick at least one check in the 'Validation Rules' tab.",
            )
            self._switch_to_config(1)
            return

        # 3. Check Base Layer dependency
        skipped_rules_base: List[str] = []
        rules_requiring_base = [r for r in selected_rules if r["has_base"]]
        if rules_requiring_base and (not base_path or not os.path.exists(base_path)):
            if not auto_rerun:
                rule_list = "\n".join(f"  • [{r['id']}] {r['name']}" for r in rules_requiring_base)
                reply = QMessageBox.question(
                    self,
                    "Base Layers File Missing",
                    f"These {len(rules_requiring_base)} check(s) need the Base Layers file:\n\n"
                    f"{rule_list}\n\n"
                    f"Do you want to continue and skip these {len(rules_requiring_base)} check(s)?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if reply == QMessageBox.No:
                    self._switch_to_config(0)
                    return

            skipped_rules_base = [r["id"] for r in rules_requiring_base]
            selected_rules = [r for r in selected_rules if not r["has_base"]]
            if not selected_rules:
                if not auto_rerun:
                    QMessageBox.warning(
                        self,
                        "No Checks to Run",
                        "All selected checks need the Base Layers file. Please choose the Base Layers file to continue.",
                    )
                    self._switch_to_config(0)
                return

        # 4. Switch to Execution Logs tab and initialize session
        session_started_dt = datetime.datetime.now()
        session_t0 = time.perf_counter()
        plugin_version = self._get_plugin_version()
        qgis_version = getattr(Qgis, "QGIS_VERSION", "unknown")
        try:
            current_user = getpass.getuser()
        except Exception:
            current_user = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
        machine_name = platform.node() or "unknown"
        run_mode = "auto_rerun" if auto_rerun else "manual"
        unchecked_rules_count = max(0, len(self._rules) - len(selected_rules) - len(skipped_rules_base))

        self._switch_to_config(2)
        self.btn_run.setEnabled(False)
        self.progress_bar.setValue(0)
        self._start_process_progress(
            f"Starting {len(selected_rules):,} validation check(s)...",
            initial=0,
            total_items=len(selected_rules),
        )
        self.lbl_progress_status.setText("Status: Initializing validation session...")

        dataset_stats = self._collect_dataset_stats(form2_path, points_path, base_path, satellite_path)
        form2_ext = os.path.splitext(form2_path)[1].lower() or ".csv"
        f2_rows = dataset_stats["form2"].get("row_count")
        pts_total = dataset_stats["points"].get("total_features")
        pts_active = dataset_stats["points"].get("active_features")
        pts_deleted = dataset_stats["points"].get("deleted_features")
        ea_count = dataset_stats["points"].get("ea_geocode_count")

        self._log_step("INIT", "=== 2027 CBMS Form 2 Map Validation Session Started ===")
        self._log_info(f"Environment                 : GEMMA v{plugin_version} | QGIS {qgis_version} | {current_user}@{machine_name}")
        self._log_info(f"Run Mode                    : {'Auto Re-run' if auto_rerun else 'Manual'}{f' (after resolving {resolved_val_id})' if resolved_val_id else ''}")
        self._log_info(f"Form 2 Data File ({form2_ext})  : {form2_path}{f' ({f2_rows:,} rows)' if f2_rows is not None else ''}")
        self._log_info(
            f"Geotagged Points (.geojson) : {points_path}"
            + (
                f" ({pts_total:,} total | {pts_active:,} active | {pts_deleted:,} deleted | {ea_count:,} EA(s))"
                if pts_total is not None
                else ""
            )
        )
        self._log_info(f"Base Layers (.gpkg)         : {base_path if base_path else '(None provided)'}")
        self._log_info(f"Satellite Imagery           : {dataset_stats.get('satellite') or '(None)'}")
        self._log_info(f"Destination                 : {'In-Memory Layers' if self.radio_memory.isChecked() else self.file_widget_gpkg.filePath()}")
        self._log_info(
            f"Queued Validation Algorithms: {len(selected_rules)}"
            + (f" ({len(skipped_rules_base)} skipped: missing Base Layer)" if skipped_rules_base else "")
            + (f" ({unchecked_rules_count} unchecked)" if unchecked_rules_count else "")
        )

        # Clear previous results
        self._result_layers.clear()
        self._execution_summary.clear()

        # 5. Execution context and feedback
        ensure_processing_initialized()
        self.context = QgsProcessingContext()
        self.context.setProject(self.project or QgsProject.instance())
        feedback = ProcessingFeedbackBridge(self._log_info, self._log_warning, self._log_error)

        # Load primary input data sources into QGIS Layers Panel if requested by user
        self._load_primary_input_sources_if_requested(form2_path, points_path, base_path, satellite_path)
        # Always ensure configured satellite imagery (local GPKG or online fallback) is loaded if not already present
        self._load_satellite_imagery_if_needed(satellite_path)

        # Remove existing '2027 CBMS MV Results' group to prevent stale error layers
        if self.should_group_layers:
            if self._remove_layer_group("2027 CBMS MV Results"):
                self._log_info("Detected existing '2027 CBMS MV Results' layer group. Removed previous results before writing new layers.")

        total_rules = len(selected_rules)
        total_flagged_issues = 0
        total_output_layers = 0
        execution_summary: List[Dict[str, Any]] = []

        gpkg_export_path = self.file_widget_gpkg.filePath().strip() if self.radio_file.isChecked() else None

        # 6. Iterate through all selected algorithms
        for i, rule in enumerate(selected_rules):
            val_id = rule["id"]
            check_name = rule["name"]
            rule_category = rule.get("category") or get_rule_category(val_id)
            _, rule_phase = get_rule_workflow_info(val_id, flags=1)
            rule_t0 = time.perf_counter()

            pct = int((i / total_rules) * 100)
            self.progress_bar.setValue(pct)
            self._update_process_progress(i + 1, f"Running check {i+1} of {total_rules}...", total_items=total_rules)
            self.lbl_progress_status.setText(f"Status: Executing [{val_id}] ({i+1}/{total_rules})...")
            self._log_step("RUN", f"[{i+1}/{total_rules}] Running '{val_id}'")
            self._log_info(f"Check: {check_name}")

            QApplication.processEvents()

            # Locate algorithm instance or registered algorithm ID
            reg_id = f"gmd_pipeline:{val_id}"
            is_registered = QgsApplication.processingRegistry().algorithmById(reg_id) is not None
            alg = self._get_algorithm_instance(val_id)

            if not is_registered and not alg:
                rule_elapsed = round(time.perf_counter() - rule_t0, 3)
                self._log_error(f"Failed to instantiate algorithm '{val_id}'. Skipping. ({rule_elapsed:.2f}s)")
                execution_summary.append({
                    "id": val_id,
                    "name": check_name,
                    "category": rule_category,
                    "phase": rule_phase,
                    "status": "Failed (Could not load)",
                    "features_flagged": 0,
                    "duration_sec": rule_elapsed,
                })
                continue

            # Prefer direct alg instance execution to avoid registry SIP/createInstance lookup issues;
            # fall back to registered string ID if direct instance was not loaded.
            alg_target = alg if alg is not None else reg_id

            # Assemble standardized parameter dictionary
            params: Dict[str, Any] = {
                "INPUT_DATA": form2_path,
                "INPUT_LAYER": points_path,
                "OUTPUT": "TEMPORARY_OUTPUT",
            }

            # Always pass BASE_LAYER if provided
            if base_path:
                params["BASE_LAYER"] = base_path

            # If user selected GeoPackage export instead of in-memory
            if gpkg_export_path:
                params["OUTPUT"] = f"ogr:dbname='{gpkg_export_path}' table='{val_id}' (geom)"

            # Inspect algorithm parameter definitions for any auxiliary parameters
            param_defs = [p.name() for p in alg.parameterDefinitions()] if alg else []
            if "OUTPUT_ERRORS" in param_defs:
                params["OUTPUT_ERRORS"] = "TEMPORARY_OUTPUT"
            if "OPEN_FOR_EDITING" in param_defs:
                params["OPEN_FOR_EDITING"] = False

            # Execute the algorithm
            try:
                result = processing.run(alg_target, params, context=self.context, feedback=feedback)
            except Exception as exc:
                rule_elapsed = round(time.perf_counter() - rule_t0, 3)
                tb_str = traceback.format_exc()
                self._log_error(f"Execution error running '{val_id}' ({rule_elapsed:.2f}s): {exc}")
                self._log_error(tb_str.strip())
                QgsMessageLog.logMessage(f"CBMS MV execution error for '{val_id}':\n{tb_str}", "CBMS MV", Qgis.Critical)
                execution_summary.append({
                    "id": val_id,
                    "name": check_name,
                    "category": rule_category,
                    "phase": rule_phase,
                    "status": f"Error: {exc}",
                    "features_flagged": 0,
                    "duration_sec": rule_elapsed,
                    "error_traceback": tb_str,
                })
                continue

            # Process output layer
            flagged_count = 0
            out_dest = result.get("OUTPUT")
            out_layer = None

            if out_dest:
                if isinstance(out_dest, QgsVectorLayer):
                    out_layer = out_dest
                elif isinstance(out_dest, str):
                    proj = self.project if self.project else QgsProject.instance()
                    out_layer = QgsProcessingUtils.mapLayerFromString(out_dest, self.context)
                    if not out_layer and proj:
                        out_layer = proj.mapLayer(out_dest)
                    if not out_layer and gpkg_export_path and os.path.exists(gpkg_export_path):
                        gpkg_layer_uri = f"{gpkg_export_path}|layername={val_id}"
                        out_layer = QgsVectorLayer(gpkg_layer_uri, val_id, "ogr")
                    if not out_layer and os.path.exists(out_dest):
                        out_layer = QgsVectorLayer(out_dest, val_id, "ogr")

            rule_elapsed = round(time.perf_counter() - rule_t0, 3)

            if out_layer and out_layer.isValid():
                flagged_count = self._count_layer_flagged_features(val_id, out_layer)
                total_flagged_issues += flagged_count

                if flagged_count > 0:
                    self._log_warning(f"'{val_id}' completed in {rule_elapsed:.2f}s: {flagged_count:,} issue(s) flagged.")
                    total_output_layers += 1

                    # Register in result layers dictionary for the Results Workspace tabs
                    self._result_layers[val_id] = {
                        "layer": out_layer,
                        "rule": rule,
                        "count": flagged_count,
                    }

                    # Add layer to QGIS canvas
                    if self.should_load_canvas:
                        if hasattr(self.context, "takeResultLayer"):
                            try:
                                take_lyr = self.context.takeResultLayer(out_dest if isinstance(out_dest, str) else out_layer.id())
                                if take_lyr and take_lyr.isValid():
                                    out_layer = take_lyr
                                    self._result_layers[val_id]["layer"] = out_layer
                            except Exception:
                                pass

                        out_layer.setName(f"{val_id} ({flagged_count})")
                        proj = self.project if self.project else QgsProject.instance()

                        if self.should_group_layers:
                            grp = self._get_or_create_layer_group("2027 CBMS MV Results")
                            proj.addMapLayer(out_layer, False)
                            grp.addLayer(out_layer)
                        else:
                            proj.addMapLayer(out_layer)
                else:
                    self._log_success(f"'{val_id}' completed in {rule_elapsed:.2f}s: 0 inconsistencies flagged (Clean).")

            # Check auxiliary output (e.g. remarks error summary)
            aux_dest = result.get("OUTPUT_ERRORS")
            if aux_dest:
                aux_layer = None
                if isinstance(aux_dest, QgsVectorLayer):
                    aux_layer = aux_dest
                elif isinstance(aux_dest, str):
                    proj = self.project if self.project else QgsProject.instance()
                    aux_layer = QgsProcessingUtils.mapLayerFromString(aux_dest, self.context)
                    if not aux_layer and proj:
                        aux_layer = proj.mapLayer(aux_dest)

                if aux_layer and aux_layer.isValid() and aux_layer.featureCount() > 0:
                    if self.should_load_canvas:
                        if hasattr(self.context, "takeResultLayer"):
                            try:
                                take_aux = self.context.takeResultLayer(aux_dest if isinstance(aux_dest, str) else aux_layer.id())
                                if take_aux and take_aux.isValid():
                                    aux_layer = take_aux
                            except Exception:
                                pass

                        aux_layer.setName(f"{val_id}_summary ({aux_layer.featureCount()})")
                        proj = self.project if self.project else QgsProject.instance()

                        if self.should_group_layers:
                            grp = self._get_or_create_layer_group("2027 CBMS MV Results")
                            proj.addMapLayer(aux_layer, False)
                            grp.addLayer(aux_layer)
                        else:
                            proj.addMapLayer(aux_layer)

            # Record summary entry
            execution_summary.append({
                "id": val_id,
                "name": check_name,
                "category": rule_category,
                "phase": rule_phase,
                "status": "Flagged" if flagged_count > 0 else "Passed",
                "features_flagged": flagged_count,
                "duration_sec": rule_elapsed,
            })

            # Update live KPIs
            self.lbl_kpi_flagged.setText(f"{total_flagged_issues:,}")
            self.lbl_kpi_layers.setText(str(total_output_layers))

        # 7. Finalize execution session
        session_finished_dt = datetime.datetime.now()
        total_duration_sec = round(time.perf_counter() - session_t0, 3)
        passed_count = sum(1 for s in execution_summary if s.get("status") == "Passed")
        flagged_rules_count = sum(1 for s in execution_summary if s.get("status") == "Flagged")
        error_count = sum(1 for s in execution_summary if str(s.get("status", "")).startswith(("Error", "Failed")))

        self.progress_bar.setValue(100)
        self._finish_process_progress("Validation complete!")
        self.lbl_progress_status.setText("Status: Validation complete!")
        self.btn_run.setEnabled(True)

        self._log_step("SUMMARY", "=== Validation Execution Finished ===")
        self._log_info(f"Total Elapsed Time        : {total_duration_sec:.2f}s")
        self._log_info(
            f"Rules Executed            : {len(execution_summary)} "
            f"(Passed: {passed_count} | Flagged: {flagged_rules_count} | Errors: {error_count}"
            + (f" | Skipped: {len(skipped_rules_base)}" if skipped_rules_base else "")
            + ")"
        )
        self._log_info(f"Total Inconsistencies Flagged      : {total_flagged_issues:,}")
        self._log_info(f"Generated Result Layers   : {total_output_layers}")

        # Populate Results Workspace and switch to it
        if not self._pending_json_edits:
            self._has_unsaved_table_edits = False
        self._execution_summary = execution_summary
        self._populate_results_workspace(execution_summary, self._result_layers)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        self._switch_to_results()

        # Append daily per-dataset audit report files (JSONL and flattened Summary CSV) if selected
        if self.chk_summary_report.isChecked():
            report_dir = r"C:\PSA-GIS\UAT Logs"
            try:
                os.makedirs(report_dir, exist_ok=True)
            except Exception:
                report_dir = os.path.dirname(points_path) if points_path and os.path.exists(os.path.dirname(points_path)) else tempfile.gettempdir()

            date_tag = session_finished_dt.strftime('%Y%m%d')
            time_tag = session_finished_dt.strftime('%H%M%S')
            raw_stem = os.path.splitext(os.path.basename(points_path or form2_path or ""))[0]
            safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_stem).strip("_")[:40]
            daily_tag = f"{safe_stem}_{date_tag}" if safe_stem else date_tag

            jsonl_path = os.path.join(report_dir, f"cbms_mv_summary_{daily_tag}.jsonl")
            csv_path = os.path.join(report_dir, f"cbms_mv_summary_{daily_tag}.csv")

            run_started_str = session_started_dt.isoformat(timespec="seconds")
            run_finished_str = session_finished_dt.isoformat(timespec="seconds")

            audit_payload = {
                "session_date": session_finished_dt.isoformat(),
                "session_started_at": run_started_str,
                "session_finished_at": run_finished_str,
                "total_duration_sec": total_duration_sec,
                "run_mode": run_mode,
                "resolved_val_id": resolved_val_id,
                "dataset": raw_stem,
                "environment": {
                    "plugin_version": plugin_version,
                    "qgis_version": qgis_version,
                    "user": current_user,
                    "machine": machine_name,
                },
                "form2_data": form2_path,
                "points_data": points_path,
                "base_data": base_path,
                "inputs": dataset_stats,
                "total_algorithms_run": len(execution_summary),
                "total_issues_flagged": total_flagged_issues,
                "summary": {
                    "total_algorithms_run": len(execution_summary),
                    "passed_count": passed_count,
                    "flagged_rules_count": flagged_rules_count,
                    "error_count": error_count,
                    "skipped_count": len(skipped_rules_base),
                    "skipped_rules": skipped_rules_base,
                    "unchecked_rules_count": unchecked_rules_count,
                    "total_issues_flagged": total_flagged_issues,
                    "generated_result_layers": total_output_layers,
                },
                "results": execution_summary,
            }

            # 1. Append single-line JSON record to daily JSONL
            try:
                jsonl_line = json.dumps(audit_payload, ensure_ascii=False) + "\n"
                try:
                    with open(jsonl_path, "a", encoding="utf-8") as rf:
                        rf.write(jsonl_line)
                    self._log_success(f"Audit log appended to: {jsonl_path}")
                except PermissionError:
                    fallback_jsonl = os.path.join(
                        report_dir, f"cbms_mv_summary_{daily_tag}_{time_tag}.jsonl"
                    )
                    with open(fallback_jsonl, "a", encoding="utf-8") as rf:
                        rf.write(jsonl_line)
                    self._log_warning(
                        f"Daily JSONL was locked; saved run to spillover file: {fallback_jsonl}"
                    )
            except Exception as r_exc:
                self._log_warning(f"Could not write audit JSONL file: {r_exc}")

            # 2. Append flattened tabular rows to daily Summary CSV
            csv_headers = [
                "Run Started",
                "Run Finished",
                "Run Mode",
                "Dataset",
                "Check ID",
                "Check Name",
                "Category",
                "Phase",
                "Status",
                "Flagged Count",
                "Duration (s)",
                "Run Total Duration (s)",
                "Run Total Flagged Issues",
                "Form 2 Rows",
                "Building Points Total",
                "Building Points Active",
                "Building Points Deleted",
                "Distinct EA Geocodes",
                "User",
                "Machine",
                "Plugin Version",
                "QGIS Version",
            ]
            pts_total_val = pts_total if pts_total is not None else "N/A"
            pts_active_val = pts_active if pts_active is not None else "N/A"
            pts_deleted_val = pts_deleted if pts_deleted is not None else "N/A"
            f2_rows_val = f2_rows if f2_rows is not None else "N/A"
            ea_count_val = ea_count if ea_count is not None else "N/A"

            csv_rows = []
            for row in execution_summary:
                csv_rows.append([
                    run_started_str,
                    run_finished_str,
                    run_mode,
                    raw_stem,
                    row.get("id", ""),
                    row.get("name", ""),
                    row.get("category", ""),
                    row.get("phase", ""),
                    row.get("status", ""),
                    row.get("features_flagged", 0),
                    row.get("duration_sec", 0.0),
                    total_duration_sec,
                    total_flagged_issues,
                    f2_rows_val,
                    pts_total_val,
                    pts_active_val,
                    pts_deleted_val,
                    ea_count_val,
                    current_user,
                    machine_name,
                    plugin_version,
                    qgis_version,
                ])
            if not csv_rows:
                csv_rows.append([
                    run_started_str,
                    run_finished_str,
                    run_mode,
                    raw_stem,
                    "",
                    "",
                    "",
                    "",
                    "No Checks Run",
                    0,
                    0.0,
                    total_duration_sec,
                    total_flagged_issues,
                    f2_rows_val,
                    pts_total_val,
                    pts_active_val,
                    pts_deleted_val,
                    ea_count_val,
                    current_user,
                    machine_name,
                    plugin_version,
                    qgis_version,
                ])

            def _append_csv_rows(target_csv_path: str) -> None:
                is_new = (
                    (not os.path.exists(target_csv_path))
                    or (os.path.getsize(target_csv_path) == 0)
                )
                mode = "w" if is_new else "a"
                encoding = "utf-8-sig" if is_new else "utf-8"
                with open(target_csv_path, mode, newline="", encoding=encoding) as cf:
                    writer = csv.writer(cf)
                    if is_new:
                        writer.writerow(csv_headers)
                    writer.writerows(csv_rows)

            try:
                try:
                    _append_csv_rows(csv_path)
                    self._log_success(f"Summary CSV appended to: {csv_path}")
                except PermissionError:
                    fallback_csv = os.path.join(
                        report_dir, f"cbms_mv_summary_{daily_tag}_{time_tag}.csv"
                    )
                    _append_csv_rows(fallback_csv)
                    self._log_warning(
                        f"Daily CSV was locked (possibly open in Excel); saved run to spillover file: {fallback_csv}"
                    )
            except Exception as c_exc:
                self._log_warning(f"Could not write summary CSV file: {c_exc}")

        self.lbl_footer_status.setText(f"Validation complete • {total_flagged_issues:,} issue(s) flagged")

        if auto_rerun:
            msg_lines = []
            if saved_msg:
                msg_lines.append(saved_msg)
            if resolved_val_id:
                msg_lines.append(
                    f"All issues for '{resolved_val_id}' are now resolved (0 remaining)."
                )
            if total_flagged_issues == 0:
                msg_lines.append(
                    "Full validation was re-run: 0 issues remaining across all enabled checks."
                )
            else:
                msg_lines.append(
                    f"Full validation was re-run to update the summary:\n"
                    f"{total_flagged_issues:,} total inconsistencies(s) remaining across {total_output_layers} check(s)."
                )
            QMessageBox.information(
                self,
                "All Issues Resolved — Summary Updated",
                "\n\n".join(msg_lines),
            )
