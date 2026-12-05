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

try:
    from .cbmsmv_ui_helpers import *  # noqa: F401,F403
    from .cbmsmv_pages_mixin import CbmsmvPagesMixin
    from .cbmsmv_map_view_mixin import CbmsmvMapViewMixin
    from .cbmsmv_results_mixin import CbmsmvResultsMixin
    from .cbmsmv_actions_mixin import CbmsmvActionsMixin
    from .cbmsmv_persistence_mixin import CbmsmvPersistenceMixin
except (ImportError, ValueError):
    from cbmsmv_ui_helpers import *  # noqa: F401,F403
    from cbmsmv_pages_mixin import CbmsmvPagesMixin
    from cbmsmv_map_view_mixin import CbmsmvMapViewMixin
    from cbmsmv_results_mixin import CbmsmvResultsMixin
    from cbmsmv_actions_mixin import CbmsmvActionsMixin
    from cbmsmv_persistence_mixin import CbmsmvPersistenceMixin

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


class CbmsmvDialog(
    CbmsmvPagesMixin,
    CbmsmvMapViewMixin,
    CbmsmvResultsMixin,
    CbmsmvActionsMixin,
    CbmsmvPersistenceMixin,
    QDialog,
):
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

        self._move_point_undo_stack: List[Dict[str, Any]] = []

        self._setup_dialog_icon()
        self._init_ui()

        # Parent all scoped shortcuts to _central_container so they keep working in both Window & Dock modes
        shortcut_host = getattr(self, "_central_container", None) or self
        self._save_shortcut = QShortcut(QKeySequence("Ctrl+S"), shortcut_host)
        self._save_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._save_shortcut.activated.connect(self._on_shortcut_save)

        self._recenter_next_shortcut = QShortcut(QKeySequence("Ctrl+Space"), shortcut_host)
        self._recenter_next_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._recenter_next_shortcut.activated.connect(lambda: self._recenter_step_row(1))

        self._recenter_prev_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Space"), shortcut_host)
        self._recenter_prev_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._recenter_prev_shortcut.activated.connect(lambda: self._recenter_step_row(-1))

        self._move_point_shortcut = QShortcut(QKeySequence("Ctrl+M"), shortcut_host)
        self._move_point_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._move_point_shortcut.activated.connect(self._on_shortcut_toggle_move_point)

        self._undo_move_shortcut = QShortcut(QKeySequence("Ctrl+Z"), shortcut_host)
        self._undo_move_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._undo_move_shortcut.activated.connect(self._on_shortcut_undo_move)

        self._esc_move_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), shortcut_host)
        self._esc_move_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._esc_move_shortcut.activated.connect(self._on_shortcut_escape_move_point)

        self._shortcuts_f1 = QShortcut(QKeySequence("F1"), shortcut_host)
        self._shortcuts_f1.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcuts_f1.activated.connect(self._show_shortcuts_dialog)

        self._shortcuts_slash = QShortcut(QKeySequence("Ctrl+/"), shortcut_host)
        self._shortcuts_slash.setContext(Qt.WidgetWithChildrenShortcut)
        self._shortcuts_slash.activated.connect(self._show_shortcuts_dialog)

        self._auto_style_shortcut = QShortcut(QKeySequence("Ctrl+Shift+L"), shortcut_host)
        self._auto_style_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._auto_style_shortcut.activated.connect(lambda: self._quick_auto_style_layers(reorder=False))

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
        self.btn_feature_preview.setToolTip("Map View — Show or hide the live Map View side panel")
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

    def _schedule_responsive_toolbar_sync(self) -> None:
        """Debounced post-layout sync so maximize/restore/splitter transitions settle to final widths."""
        if not is_valid_qobject(self):
            return
        if not hasattr(self, "_responsive_sync_timer") or not is_valid_qobject(self._responsive_sync_timer):
            self._responsive_sync_timer = QTimer(self)
            self._responsive_sync_timer.setSingleShot(True)
            self._responsive_sync_timer.setInterval(20)
            self._responsive_sync_timer.timeout.connect(self._update_top_bar_responsive_mode)
        self._responsive_sync_timer.start()

    def _is_responsive_compact(self) -> bool:
        """Return True when the dialog/dock is narrow enough that header toolbars should use icon-only mode."""
        if getattr(self, "_is_docked", False) and getattr(self, "_dock_widget", None) and is_valid_qobject(self._dock_widget):
            eff_width = self._dock_widget.width()
            is_max = False
        else:
            eff_width = self.width()
            is_max = bool(self.isMaximized() or self.isFullScreen())
        return (not is_max) and (eff_width < 1140)

    def _update_top_bar_responsive_mode(self) -> None:
        """
        Switch top-bar buttons between icon-only (compact) and icon+text (expanded)
        based on dialog/dock width and maximized/fullscreen state, synced with Map View header.
        """
        if not is_valid_qobject(self) or not hasattr(self, "_top_bar_buttons"):
            return
        if not getattr(self, "_is_docked", False) and self.isMinimized():
            return
        try:
            compact = self._is_responsive_compact()
            if compact != getattr(self, "_top_bar_compact_mode", None):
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
            self._update_preview_header_responsive_mode()
        except Exception:
            pass

    def _update_preview_header_responsive_mode(self) -> None:
        """Switch Map View header buttons in sync with the top bar (and keep compact if splitter is dragged narrow)."""
        if not is_valid_qobject(self) or not hasattr(self, "_preview_header_buttons"):
            return
        if not getattr(self, "_is_docked", False) and self.isMinimized():
            return
        panel = getattr(self, "_preview_panel", None)
        if panel is None or not is_valid_qobject(panel) or not panel.isVisible():
            return
        try:
            panel_w = panel.width()
            compact = self._is_responsive_compact() or (panel_w > 0 and panel_w < 430)
            if compact == getattr(self, "_preview_header_compact_mode", None):
                return
            self._preview_header_compact_mode = compact
            style_mode = Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextBesideIcon
            for btn in self._preview_header_buttons:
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


    # -----------------------------------------------------------------------
    # Page 3: Recenter Building Points View (Active GeoJSON Features)
    # -----------------------------------------------------------------------


    # -----------------------------------------------------------------------
    # Collapsible Live Features Preview Side Panel (All Tabs + Restore Deleted)
    # -----------------------------------------------------------------------


    def keyPressEvent(self, event):
        """Allow Esc to exit Move Point mode cleanly without closing the dialog."""
        if event is not None and event.key() == Qt.Key_Escape:
            btn_move = getattr(self, "_btn_preview_move_point", None)
            if btn_move is not None and is_valid_qobject(btn_move) and btn_move.isChecked():
                btn_move.setChecked(False)
                event.accept()
                return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        """Handle Map View hover bubble cleanup, panel resize responsiveness, and left-click picking in Pan mode."""
        panel = getattr(self, "_preview_panel", None)
        if obj is panel and event.type() in (QEvent.Resize, QEvent.Show):
            self._schedule_responsive_toolbar_sync()
        canvas = getattr(self, "_preview_canvas", None)
        viewport = canvas.viewport() if (canvas is not None and is_valid_qobject(canvas)) else None
        if obj is canvas and event.type() in (QEvent.Leave, QEvent.Hide):
            self._hide_preview_snap_bubble()
        elif obj is viewport and canvas is not None:
            btn_move = getattr(self, "_btn_preview_move_point", None)
            move_active = bool(btn_move is not None and is_valid_qobject(btn_move) and btn_move.isChecked())
            if not move_active:
                etype = event.type()
                if etype == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                    self._preview_pan_press_pos = event.pos()
                elif etype == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                    press_pos = getattr(self, "_preview_pan_press_pos", None)
                    self._preview_pan_press_pos = None
                    if press_pos is not None and (event.pos() - press_pos).manhattanLength() <= 5:
                        try:
                            map_pt = canvas.getCoordinateTransform().toMapCoordinates(
                                event.pos().x(), event.pos().y()
                            )
                            self._pick_preview_feature_at(map_pt)
                        except Exception:
                            pass
        return super().eventFilter(obj, event)


    # -----------------------------------------------------------------------
    # Process: Table In-Place Cell Editing & Feature Lookup
    # -----------------------------------------------------------------------


    # -----------------------------------------------------------------------
    # Process: Table Selection & Batch Toolbar Actions
    # -----------------------------------------------------------------------


    # -----------------------------------------------------------------------
    # Process: Soft Delete & Status Synchronization (Delegated to cbms_mv_fix)
    # -----------------------------------------------------------------------


    # -----------------------------------------------------------------------
    # Process: Unsaved Dirty State & Contextual Save/Discard Synchronization
    # -----------------------------------------------------------------------


    # -----------------------------------------------------------------------
    # Process: Data Persistence, Save & Discard Confirmation
    # -----------------------------------------------------------------------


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

        _recheck_total = 100
        try:
            _ml = self._get_or_load_main_building_layer() if hasattr(self, "_get_or_load_main_building_layer") else None
            if _ml and _ml.isValid() and _ml.featureCount() > 0:
                _recheck_total = int(_ml.featureCount())
        except Exception:
            pass
        self._start_process_progress(f"Re-checking '{val_id}'...", initial=0, total_items=_recheck_total)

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
                lambda p, _t=_recheck_total: self._update_process_progress(
                    int((float(p) / 100.0) * _t), total_items=_t
                )
            )
        except Exception:
            pass
        self._log_step("RERUN", f"Re-running validation check '{val_id}' after saving changes...")

        try:
            result = processing.run(alg_target, params, context=self.context, feedback=feedback)
            self._update_process_progress(
                max(1, int(_recheck_total * 0.95)),
                f"Refreshing results for '{val_id}'...",
                total_items=_recheck_total,
            )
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
        map_uuid = item0.data(Qt.UserRole + 1)
        err_fid = item0.data(Qt.UserRole + 3)

        main_layer = self._get_or_load_main_building_layer()
        target_layer = main_layer if (main_layer and main_layer.isValid()) else layer

        if not target_layer or not target_layer.isValid():
            return

        feat = None
        if target_layer == main_layer:
            feat = self._find_main_feature(main_layer, fid=target_fid, map_uuid=map_uuid)
        if not feat and layer and layer.isValid() and err_fid is not None:
            feat = layer.getFeature(int(err_fid))

        if feat and feat.isValid():
            self._preview_last_row_ctx = (layer, table, row)
            if self._is_builtin_map_view_visible():
                self._schedule_feature_preview(target_layer, feat)
                self.lbl_footer_status.setText(f"Focused feature FID #{target_fid} in Map View")
                return

            if not self.iface:
                return
            try:
                canvas = self.iface.mapCanvas()
                self.iface.setActiveLayer(target_layer)
                target_layer.selectByIds([feat.id()])
                if target_layer.isSpatial():
                    self._zoom_main_canvas_to_feature(target_layer, feat)
                    canvas.flashFeatureIds(target_layer, [feat.id()])
                self.lbl_footer_status.setText(f"Zoomed to feature FID #{target_fid} in '{target_layer.name()}'")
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

    def _get_or_load_main_building_layer(self, silent: bool = False) -> Optional[QgsVectorLayer]:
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

        if not silent and is_valid_qobject(self):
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
                self._dock_widget.resized.connect(self._schedule_responsive_toolbar_sync)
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
            self._schedule_responsive_toolbar_sync()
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
            self._schedule_responsive_toolbar_sync()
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
                if w and is_valid_qobject(w) and w.layout():
                    w.layout().activate()
            self._schedule_responsive_toolbar_sync()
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
            if self.isMinimized():
                return
            if not getattr(self, "_is_docked", False) and hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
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
            if hasattr(self, "_schedule_responsive_toolbar_sync"):
                self._schedule_responsive_toolbar_sync()
        except Exception:
            pass

    def changeEvent(self, event):
        """Handle window state changes (e.g. Maximized, Minimized, Restored) and recalibrate layout."""
        super().changeEvent(event)
        try:
            if event.type() == QEvent.WindowStateChange:
                if self.isMinimized():
                    return
                if not getattr(self, "_is_docked", False):
                    if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                        self._central_container.setGeometry(self.rect())
                        if self._central_container.layout():
                            self._central_container.layout().activate()
                        self._central_container.updateGeometry()
                    if hasattr(self, "_dialog_layout") and self._dialog_layout:
                        self._dialog_layout.activate()
                if hasattr(self, "_schedule_responsive_toolbar_sync"):
                    self._schedule_responsive_toolbar_sync()
        except Exception:
            pass

    def showEvent(self, event):
        """Re-check theme when dialog is shown, update styling if changed, and sync load inputs checkbox default."""
        if not is_valid_qobject(self):
            return
        super().showEvent(event)
        try:
            if not getattr(self, "_is_docked", False) and not self.isMinimized():
                if hasattr(self, "_central_container") and is_valid_qobject(self._central_container):
                    self._central_container.setGeometry(self.rect())
                    if self._central_container.layout():
                        self._central_container.layout().activate()
                    self._central_container.updateGeometry()
            if hasattr(self, "_schedule_responsive_toolbar_sync"):
                self._schedule_responsive_toolbar_sync()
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

            # Preserve user's Dock Mode preference across sessions
            self.settings.setValue("cbms_mv/is_docked", bool(getattr(self, "_is_docked", False)))
            self._is_docked = False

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

        # Single option for loading primary input data sources into QGIS Layers Panel
        self.chk_load_inputs_canvas = QCheckBox("Load primary input data sources into QGIS Layers Panel")
        self.chk_load_inputs_canvas.setToolTip(
            "If checked, automatically loads Form 2 CSV/table, Geotagged Building Points, "
            "and all sublayers in Base Layers GPKG into QGIS Layers Panel during validation."
        )
        self.chk_load_inputs_canvas.clicked.connect(self._on_user_toggled_load_inputs)
        self.chk_load_inputs_canvas.stateChanged.connect(self._on_inputs_changed)
        self._update_load_inputs_default()
        grid_sources.addWidget(self.chk_load_inputs_canvas, 3, 0, 1, 3)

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

        self.chk_summary_report = QCheckBox("Generate validation audit report (JSON && Summary CSV)")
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

        # Persist paths and load options
        self.settings.setValue(SETTINGS_KEY_FORM2, form2)
        self.settings.setValue(SETTINGS_KEY_POINTS, points)
        self.settings.setValue(SETTINGS_KEY_BASE, base)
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

        if saved_form2:
            self.file_form2.setFilePath(saved_form2)
        if saved_points:
            self.file_points.setFilePath(saved_points)
        if saved_base:
            self.file_base.setFilePath(saved_base)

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
        self.lbl_kpi_flagged = self._create_kpi_card(kpi_layout, "Issues Flagged", "0", colors["danger_text"])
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
        self._footer_progress_total = (
            int(total_items)
            if (total_items is not None and int(total_items) > 0)
            else (int(maximum) if maximum and int(maximum) > 0 else 100)
        )
        if hasattr(self, "footer_progress_bar") and is_valid_qobject(self.footer_progress_bar):
            tot = self._footer_progress_total
            self.footer_progress_bar.setRange(0, tot)
            init_c = max(0, min(int(initial), tot))
            self.footer_progress_bar.setValue(init_c)
            pct = int((init_c / tot) * 100) if tot > 0 else 0
            self.footer_progress_bar.setFormat(f"{init_c:,} / {tot:,} ({pct}%)")
            self.footer_progress_bar.setVisible(True)
        if label and hasattr(self, "lbl_footer_status") and is_valid_qobject(self.lbl_footer_status):
            self.lbl_footer_status.setText(label)
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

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
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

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
        QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)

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
        self._clear_move_point_undo_stack()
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

    def _load_primary_input_sources_if_requested(self, form2_path: str, points_path: str, base_path: str):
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

                if loaded_count > 0:
                    self._log_success(f"Successfully loaded {loaded_count} Base Layer(s) into group '{group_name}'.")
                else:
                    self._log_error(f"Could not load any valid sublayers from Base Layers GPKG: {base_path}")
            except Exception as e:
                self._log_error(f"Failed to load Base Layers into QGIS Layers Panel: {e}")

        # Uncheck canvas loading checkbox after loading inputs to prevent duplicate loading
        self.chk_load_inputs_canvas.setChecked(False)
        self._user_toggled_load_inputs = False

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
        self._switch_to_config(2)
        self.btn_run.setEnabled(False)
        self.progress_bar.setValue(0)
        self._start_process_progress(
            f"Starting {len(selected_rules):,} validation check(s)...",
            initial=0,
            total_items=len(selected_rules),
        )
        self.lbl_progress_status.setText("Status: Initializing validation session...")

        self._log_step("INIT", "=== 2027 CBMS Form 2 Map Validation Session Started ===")
        self._log_info(f"Form 2 Data File (.json)    : {form2_path}")
        self._log_info(f"Geotagged Points (.geojson) : {points_path}")
        self._log_info(f"Base Layers (.gpkg)         : {base_path if base_path else '(None provided)'}")
        self._log_info(f"Destination                 : {'In-Memory Layers' if self.radio_memory.isChecked() else self.file_widget_gpkg.filePath()}")
        self._log_info(f"Queued Validation Algorithms: {len(selected_rules)}")

        # Clear previous results
        self._result_layers.clear()
        self._execution_summary.clear()

        # 5. Execution context and feedback
        ensure_processing_initialized()
        self.context = QgsProcessingContext()
        self.context.setProject(self.project or QgsProject.instance())
        feedback = ProcessingFeedbackBridge(self._log_info, self._log_warning, self._log_error)

        # Load primary input data sources into QGIS Layers Panel if requested by user
        self._load_primary_input_sources_if_requested(form2_path, points_path, base_path)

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
                self._log_error(f"Failed to instantiate algorithm '{val_id}'. Skipping.")
                execution_summary.append({
                    "id": val_id,
                    "name": check_name,
                    "status": "Failed (Could not load)",
                    "features_flagged": 0,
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
                self._log_error(f"Execution error running '{val_id}': {exc}")
                execution_summary.append({
                    "id": val_id,
                    "name": check_name,
                    "status": f"Error: {exc}",
                    "features_flagged": 0,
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

            if out_layer and out_layer.isValid():
                flagged_count = self._count_layer_flagged_features(val_id, out_layer)
                total_flagged_issues += flagged_count

                if flagged_count > 0:
                    self._log_warning(f"'{val_id}' completed: {flagged_count:,} issue(s) flagged.")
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
                    self._log_success(f"'{val_id}' completed: 0 issues flagged (Clean).")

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
                "status": "Flagged" if flagged_count > 0 else "Passed",
                "features_flagged": flagged_count,
            })

            # Update live KPIs
            self.lbl_kpi_flagged.setText(f"{total_flagged_issues:,}")
            self.lbl_kpi_layers.setText(str(total_output_layers))

        # 7. Finalize execution session
        self.progress_bar.setValue(100)
        self._finish_process_progress("Validation complete!")
        self.lbl_progress_status.setText("Status: Validation complete!")
        self.btn_run.setEnabled(True)

        self._log_step("SUMMARY", "=== Validation Execution Finished ===")
        self._log_info(f"Total Algorithms Executed : {len(execution_summary)}")
        self._log_info(f"Total Issues Flagged      : {total_flagged_issues:,}")
        self._log_info(f"Generated Result Layers   : {total_output_layers}")

        # Populate Results Workspace and switch to it
        if not self._pending_json_edits:
            self._has_unsaved_table_edits = False
        self._execution_summary = execution_summary
        self._populate_results_workspace(execution_summary, self._result_layers)
        getattr(self, "_update_save_discard_ui_state", lambda: None)()
        self._switch_to_results()

        # Generate summary audit report file if selected
        if self.chk_summary_report.isChecked():
            report_dir = r"C:\PSA-GIS\UAT Logs"
            try:
                os.makedirs(report_dir, exist_ok=True)
            except Exception:
                report_dir = os.path.dirname(points_path) if points_path and os.path.exists(os.path.dirname(points_path)) else tempfile.gettempdir()

            ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            report_path = os.path.join(report_dir, f"cbms_mv_summary_{ts}.json")
            csv_path = os.path.join(report_dir, f"cbms_mv_summary_{ts}.csv")
            try:
                with open(report_path, "w", encoding="utf-8") as rf:
                    json.dump({
                        "session_date": datetime.datetime.now().isoformat(),
                        "form2_data": form2_path,
                        "points_data": points_path,
                        "base_data": base_path,
                        "total_algorithms_run": len(execution_summary),
                        "total_issues_flagged": total_flagged_issues,
                        "results": execution_summary,
                    }, rf, indent=2)

                with open(csv_path, "w", newline="", encoding="utf-8-sig") as cf:
                    writer = csv.writer(cf)
                    writer.writerow(["Check ID", "Check Name", "Status", "Flagged Count"])
                    for row in execution_summary:
                        writer.writerow([
                            row.get("id", ""),
                            row.get("name", ""),
                            row.get("status", ""),
                            row.get("features_flagged", 0),
                        ])
                    writer.writerow([])
                    writer.writerow(["Total Checks Run", len(execution_summary)])
                    writer.writerow(["Total Flagged Issues", total_flagged_issues])

                self._log_success(f"Audit report saved to: {report_path}")
                self._log_success(f"Summary CSV saved to: {csv_path}")
            except Exception as r_exc:
                self._log_warning(f"Could not write audit report file: {r_exc}")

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
                    f"{total_flagged_issues:,} total issue(s) remaining across {total_output_layers} check(s)."
                )
            QMessageBox.information(
                self,
                "All Issues Resolved — Summary Updated",
                "\n\n".join(msg_lines),
            )
