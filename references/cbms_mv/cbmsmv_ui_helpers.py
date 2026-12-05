# -*- coding: utf-8 -*-
"""
Shared Qt/QGIS imports, widget helpers, and fix/target utilities for CBMS MV Dialog & Mixins.
"""
import os
import sys
import ast
import json
import csv
import datetime
import tempfile
from typing import Optional, List, Dict, Any, Tuple, Callable

from qgis.core import (
    Qgis,
    NULL,
    QgsProject,
    QgsVectorLayer,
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
from qgis.PyQt.QtCore import Qt, QTimer, pyqtSignal, QSize, QEvent, QEventLoop, QObject, QVariant, QPoint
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
    QStyle,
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
SETTINGS_KEY_LOAD_INPUTS = "gemma/cbmsmv/load_inputs_in_layers"
SETTINGS_KEY_SELECTED_RULES = "gemma/cbmsmv/selected_rules"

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
        get_rule_workflow_info = lambda v, f=0: (5000000, "Phase 5: Other Checks")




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
    resized = pyqtSignal()

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        if parent is not None and not isinstance(parent, QWidget):
            parent = None
        super().__init__(title, parent)

    def resizeEvent(self, event):
        """Notify host dialog to update responsive toolbars without overriding QDockWidget's title-bar layout."""
        super().resizeEvent(event)
        try:
            w = self.widget()
            if w and is_valid_qobject(w):
                if w.layout():
                    w.layout().activate()
                w.updateGeometry()
            self.resized.emit()
        except Exception:
            pass

    def closeEvent(self, event):
        """Emit closed signal when user clicks the [X] button on the dock widget."""
        try:
            self.closed.emit()
        except Exception:
            pass
        super().closeEvent(event)

