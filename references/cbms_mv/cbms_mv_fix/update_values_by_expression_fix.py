# -*- coding: utf-8 -*-
"""
CBMS Map Validation - Update Values by Expression Process
Action: "Update Values by Expression"
Universal Fix Action: Accessible across all CBMS map validation rules.

Prompts the user with a compact dialog to:
  1. Enter a valid QGIS expression (with native Expression Builder button & live preview).
  2. Select the target column to update from the results table.

Performance optimizations:
  - Constant/literal expressions (no referenced fields, geometry, or per-feature tokens)
    are evaluated ONCE and reused across all selected rows.
  - Field-dependent expressions only read referenced columns (and batch-fetch geometries
    via QgsFeatureRequest.setFilterFids only when needsGeometry() is True).
  - Target features in main_layer / form2_layer are resolved via batch FID lookup +
    single-pass UUID index (O(N + M) instead of O(N * M)).
  - Table repaints/signals/sorting are suspended during the batch update, and QGIS
    layer edits are wrapped in a single beginEditCommand/endEditCommand.
"""
from typing import Any, Dict, List, Optional, Set, Tuple

from qgis.core import (
    NULL,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsFeatureRequest,
    QgsField,
    QgsFields,
    QgsProcessingFeedback,
    QgsProject,
    QgsVectorLayer,
)

try:
    from qgis.gui import QgsExpressionLineEdit
except ImportError:
    QgsExpressionLineEdit = None

try:
    from qgis.PyQt.QtCore import Qt, QVariant
    from qgis.PyQt.QtGui import QBrush, QColor
    from qgis.PyQt.QtWidgets import (
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QVBoxLayout,
    )
except ImportError:
    try:
        from PyQt5.QtCore import Qt, QVariant
        from PyQt5.QtGui import QBrush, QColor
        from PyQt5.QtWidgets import (
            QComboBox,
            QDialog,
            QDialogButtonBox,
            QFormLayout,
            QLabel,
            QLineEdit,
            QMessageBox,
            QVBoxLayout,
        )
    except ImportError:
        Qt = None
        QVariant = None
        QBrush = None
        QColor = None
        QComboBox = None
        QDialog = None
        QDialogButtonBox = None
        QFormLayout = None
        QLabel = None
        QLineEdit = None
        QMessageBox = None
        QVBoxLayout = None

try:
    from .common import is_valid_qobject
except ImportError:
    from common import is_valid_qobject


FIX_ID = "update_values_by_expression"
FIX_NAME = "Update Values by Expression"
FIX_DESCRIPTION = (
    "Evaluates a QGIS expression against each checked or selected row and writes "
    "the result into the chosen target column."
)

_NON_EDITABLE_COLS = {
    "",
    "fid",
    "sf_fid",
    "df_fid",
    "ref_fid",
    "x_geometry",
    "y_geometry",
    "distance_m",
    "action",
}

_UUID_FIELD_NAMES = (
    "map_uuid",
    "mapid",
    "sf_map_uuid",
    "df_map_uuid",
    "df_mapid",
    "sf_mapid",
    "uuid",
)

_PER_FEATURE_TOKENS = ("$", "rand", "uuid", "row_number", "feature", "attribute(", "attributes(")


def _is_editable_column(col_name: str) -> bool:
    """Return True if a results-table column can be edited in-place."""
    low = str(col_name or "").strip().lower()
    if low in _NON_EDITABLE_COLS or low.startswith("ref_"):
        return False
    return True


def _is_constant_expression(qexpr: QgsExpression, expr_text: str) -> bool:
    """
    Return True when an expression does not depend on any feature attributes,
    geometry, or per-feature functions/variables (e.g. `'01'`, `123`, `upper('abc')`).
    """
    try:
        if qexpr.needsGeometry():
            return False
        ref_cols = qexpr.referencedColumns()
        if ref_cols:
            return False
    except Exception:
        return False
    low = expr_text.lower()
    if any(tok in low for tok in _PER_FEATURE_TOKENS):
        return False
    return True


def _collect_selected_rows(table: Any) -> List[int]:
    """Return checked row indices, falling back to highlighted rows if none are checked."""
    if not table or not is_valid_qobject(table):
        return []

    checked_rows: List[int] = []
    checked_state = Qt.Checked if Qt is not None else 2
    for r in range(table.rowCount()):
        if hasattr(table, "isRowHidden") and table.isRowHidden(r):
            continue
        item0 = table.item(r, 0)
        if item0 is not None and hasattr(item0, "checkState") and item0.checkState() == checked_state:
            checked_rows.append(r)

    if checked_rows:
        return checked_rows

    if hasattr(table, "selectionModel") and table.selectionModel():
        sel_rows = sorted(
            {
                idx.row()
                for idx in table.selectionModel().selectedRows()
                if not (hasattr(table, "isRowHidden") and table.isRowHidden(idx.row()))
            }
        )
        if sel_rows:
            return sel_rows

    return []


def _collect_editable_columns(table: Any) -> List[Tuple[int, str]]:
    """Return list of (col_index, col_name) for editable data columns in the results table."""
    if not table or not is_valid_qobject(table):
        return []
    cols: List[Tuple[int, str]] = []
    col_count = table.columnCount()
    for c in range(1, max(1, col_count - 1)):
        h_item = table.horizontalHeaderItem(c)
        name = h_item.text().strip() if h_item else ""
        if name and _is_editable_column(name):
            cols.append((c, name))
    return cols


def _populate_feature_attrs_from_table(
    feat: QgsFeature,
    table: Any,
    row: int,
    col_map: List[Tuple[int, int, Any]],
) -> None:
    """Overlay only the requested (table_col_idx, feat_field_idx, field_type) cells onto `feat`."""
    for c_idx, f_idx, f_type in col_map:
        cell = table.item(row, c_idx)
        if cell is None:
            feat.setAttribute(f_idx, NULL)
            continue
        txt = cell.text().strip()
        if txt == "" or txt.upper() == "NULL":
            feat.setAttribute(f_idx, NULL)
        else:
            try:
                if QVariant is not None and f_type in (QVariant.Int, QVariant.LongLong, QVariant.UInt, QVariant.ULongLong):
                    feat.setAttribute(f_idx, int(float(txt)))
                elif QVariant is not None and f_type == QVariant.Double:
                    feat.setAttribute(f_idx, float(txt))
                elif QVariant is not None and f_type == QVariant.Bool:
                    feat.setAttribute(f_idx, txt.lower() in ("true", "1", "t", "yes", "y"))
                else:
                    feat.setAttribute(f_idx, txt)
            except (ValueError, TypeError):
                feat.setAttribute(f_idx, txt)


def _build_eval_feature(
    table: Any,
    row: int,
    layer: Optional[QgsVectorLayer],
    col_headers: Dict[int, str],
) -> QgsFeature:
    """Build a single QgsFeature for live preview on `row`."""
    feat: Optional[QgsFeature] = None
    if layer and layer.isValid():
        chk_item = table.item(row, 0)
        err_fid = chk_item.data(Qt.UserRole + 3) if (chk_item is not None and Qt is not None) else None
        if err_fid is not None:
            try:
                cand = layer.getFeature(int(err_fid))
                if cand and cand.isValid():
                    feat = QgsFeature(cand)
            except Exception:
                feat = None

    if feat is None:
        fields = QgsFields(layer.fields()) if (layer and layer.isValid()) else QgsFields()
        if fields.count() == 0:
            for c_name in col_headers.values():
                if c_name:
                    fields.append(QgsField(c_name, QVariant.String if QVariant is not None else 10))
        feat = QgsFeature(fields)

    feat_fields = feat.fields()
    col_map: List[Tuple[int, int, Any]] = []
    for c_idx, c_name in col_headers.items():
        f_idx = feat_fields.indexOf(c_name)
        if f_idx != -1:
            col_map.append((c_idx, f_idx, feat_fields.at(f_idx).type()))
    _populate_feature_attrs_from_table(feat, table, row, col_map)
    return feat


def _build_expression_context(layer: Optional[QgsVectorLayer]) -> QgsExpressionContext:
    """Create a QGIS expression context using ownership-safe appendScopes()."""
    ctx = QgsExpressionContext()
    if layer is not None and layer.isValid():
        ctx.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
    else:
        ctx.appendScope(QgsExpressionContextUtils.globalScope())
        proj = QgsProject.instance()
        if proj is not None:
            ctx.appendScope(QgsExpressionContextUtils.projectScope(proj))
    return ctx


def _evaluate_expression_for_feature(
    expr_str: str,
    feat: QgsFeature,
    layer: Optional[QgsVectorLayer],
) -> Tuple[bool, Any, str]:
    """Parse and evaluate `expr_str` on a single `feat` (used for live preview)."""
    expr = QgsExpression(expr_str)
    if expr.hasParserError():
        return False, None, f"Expression syntax error: {expr.parserErrorString()}"

    ctx = _build_expression_context(layer)
    ctx.setFeature(feat)
    if not expr.prepare(ctx):
        err = expr.evalErrorString() or expr.parserErrorString() or "Failed to prepare expression."
        return False, None, err

    val = expr.evaluate(ctx)
    if expr.hasEvalError():
        return False, None, f"Evaluation error: {expr.evalErrorString()}"

    return True, val, ""


def _prompt_expression_and_column(
    parent: Any,
    editable_cols: List[Tuple[int, str]],
    layer: Optional[QgsVectorLayer],
    sample_feature: Optional[QgsFeature],
    selected_count: int,
    default_col_name: Optional[str] = None,
) -> Optional[Tuple[str, int, str]]:
    """
    Display a compact popup asking for a QGIS expression and a target column.
    Returns (expression_text, col_index, col_name) or None if cancelled.
    """
    if QDialog is None:
        return None

    dlg = QDialog(parent)
    dlg.setWindowTitle(FIX_NAME)
    dlg.setMinimumWidth(480)

    is_dark = bool(getattr(parent, "is_dark", False))
    colors = parent._get_theme_colors() if (parent and hasattr(parent, "_get_theme_colors")) else {}
    text_secondary = colors.get("text_secondary", "#9AA0A6" if is_dark else "#5F6368")
    ok_color = "#4ADE80" if is_dark else "#15803D"
    err_color = "#FC8181" if is_dark else "#C53030"

    main_layout = QVBoxLayout(dlg)
    main_layout.setContentsMargins(14, 14, 14, 14)
    main_layout.setSpacing(10)

    lbl_header = QLabel(
        f"<b>{FIX_NAME}</b><br>"
        f"<span style='color: {text_secondary}; font-size: 11px;'>"
        f"Will update <b>{selected_count:,}</b> selected row(s). "
        f"Enter a valid QGIS expression and choose the target column."
        f"</span>"
    )
    lbl_header.setWordWrap(True)
    main_layout.addWidget(lbl_header)

    form = QFormLayout()
    form.setSpacing(8)

    if QgsExpressionLineEdit is not None:
        expr_widget = QgsExpressionLineEdit(dlg)
        if layer and layer.isValid():
            expr_widget.setLayer(layer)
    else:
        expr_widget = QLineEdit(dlg)
        expr_widget.setPlaceholderText("e.g. '01', lpad(\"sf_region_code\", 2, '0'), left(\"sf_bsn_geoid\", 2)")

    form.addRow("Expression:", expr_widget)

    combo_col = QComboBox(dlg)
    default_idx = 0
    for idx, (col_idx, col_name) in enumerate(editable_cols):
        combo_col.addItem(col_name, col_idx)
        if default_col_name and col_name.lower() == default_col_name.lower():
            default_idx = idx
    combo_col.setCurrentIndex(default_idx)
    form.addRow("Target Column:", combo_col)

    main_layout.addLayout(form)

    lbl_preview = QLabel(
        f"<span style='color: {text_secondary}; font-size: 10.5px;'>"
        "Examples: <code>'01'</code>, <code>lpad(\"sf_region_code\", 2, '0')</code>, "
        "<code>left(\"sf_bsn_geoid\", 2)</code>"
        "</span>"
    )
    lbl_preview.setWordWrap(True)
    main_layout.addWidget(lbl_preview)

    button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dlg)
    ok_btn = button_box.button(QDialogButtonBox.Ok)
    if ok_btn is not None:
        ok_btn.setText("Apply")
        ok_btn.setEnabled(False)
    button_box.accepted.connect(dlg.accept)
    button_box.rejected.connect(dlg.reject)
    main_layout.addWidget(button_box)

    def _get_expr_text() -> str:
        if hasattr(expr_widget, "expression"):
            return str(expr_widget.expression() or "").strip()
        return str(expr_widget.text() or "").strip()

    def _validate_and_preview(*_args) -> None:
        expr_text = _get_expr_text()
        if not expr_text:
            lbl_preview.setText(
                f"<span style='color: {text_secondary}; font-size: 10.5px;'>"
                "Examples: <code>'01'</code>, <code>lpad(\"sf_region_code\", 2, '0')</code>, "
                "<code>left(\"sf_bsn_geoid\", 2)</code>"
                "</span>"
            )
            if ok_btn is not None:
                ok_btn.setEnabled(False)
            return

        if sample_feature is not None:
            ok, val, err = _evaluate_expression_for_feature(expr_text, sample_feature, layer)
            if not ok:
                lbl_preview.setText(
                    f"<span style='color: {err_color}; font-size: 10.5px;'>{err}</span>"
                )
                if ok_btn is not None:
                    ok_btn.setEnabled(False)
                return
            preview_val = "NULL" if (val is None or val == NULL) else repr(str(val))
            lbl_preview.setText(
                f"<span style='color: {ok_color}; font-size: 10.5px;'>"
                f"<b>Preview (first selected row):</b> {preview_val}</span>"
            )
            if ok_btn is not None:
                ok_btn.setEnabled(True)
        else:
            qexpr = QgsExpression(expr_text)
            if qexpr.hasParserError():
                lbl_preview.setText(
                    f"<span style='color: {err_color}; font-size: 10.5px;'>"
                    f"Expression syntax error: {qexpr.parserErrorString()}</span>"
                )
                if ok_btn is not None:
                    ok_btn.setEnabled(False)
            else:
                lbl_preview.setText(
                    f"<span style='color: {ok_color}; font-size: 10.5px;'>Expression is valid.</span>"
                )
                if ok_btn is not None:
                    ok_btn.setEnabled(True)

    if hasattr(expr_widget, "expressionChanged"):
        expr_widget.expressionChanged.connect(_validate_and_preview)
    elif hasattr(expr_widget, "textChanged"):
        expr_widget.textChanged.connect(_validate_and_preview)

    accepted = (dlg.exec_() == QDialog.Accepted)
    final_expr = _get_expr_text()
    sel_idx = combo_col.currentIndex()
    target_col_idx = int(combo_col.itemData(sel_idx)) if sel_idx >= 0 else -1
    target_col_name = combo_col.itemText(sel_idx).strip() if sel_idx >= 0 else ""

    if QgsExpressionLineEdit is not None and isinstance(expr_widget, QgsExpressionLineEdit):
        try:
            expr_widget.setLayer(None)
        except Exception:
            pass
    dlg.deleteLater()

    if not accepted or not final_expr or target_col_idx < 0 or not target_col_name:
        return None

    return final_expr, target_col_idx, target_col_name


def _coerce_value_for_field(val_str: str, field_type: Any) -> Any:
    """Convert string value to an appropriate Python/QGIS value for a target QgsField type."""
    if val_str == "" or val_str.upper() == "NULL":
        return NULL
    if QVariant is not None:
        if field_type == QVariant.Bool:
            return val_str.strip().lower() in ("true", "1", "t", "yes", "y", "deleted")
        if field_type in (QVariant.Int, QVariant.LongLong, QVariant.UInt, QVariant.ULongLong):
            try:
                return int(float(val_str))
            except (ValueError, TypeError):
                return val_str
        if field_type == QVariant.Double:
            try:
                return float(val_str)
            except (ValueError, TypeError):
                return val_str
    return val_str


def _clean_int_fid(val: Any) -> Optional[int]:
    """Return int feature ID if `val` is a valid integer-like ID, else None."""
    if val is None or val == NULL:
        return None
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan"):
        return None
    try:
        return int(s)
    except (ValueError, TypeError):
        return None


def _clean_uuid(val: Any) -> str:
    """Return normalized lowercase UUID string or empty string."""
    if val is None or val == NULL:
        return ""
    s = str(val).strip()
    if not s or s.lower() in ("null", "none", "nan"):
        return ""
    return s.lower()


def _resolve_layer_feature_ids_batch(
    target_layer: QgsVectorLayer,
    row_requests: List[Tuple[int, Optional[int], str]],
    uuid_candidates: Tuple[str, ...],
) -> Dict[int, int]:
    """
    Resolve target_layer feature IDs for a list of (row, preferred_fid, uuid_lower) in O(N + M):
      1. Batch-fetch all preferred_fids with a single QgsFeatureRequest.setFilterFids (no geometry).
      2. Only if some rows didn't match by FID, do ONE single-pass UUID scan over target_layer.
    Returns {row: resolved_layer_fid}.
    """
    resolved: Dict[int, int] = {}
    if not target_layer or not target_layer.isValid() or not row_requests:
        return resolved

    flds = target_layer.fields()
    u_idx = -1
    for cand in uuid_candidates:
        idx = flds.lookupField(cand)
        if idx != -1:
            u_idx = idx
            break

    # Step 1: Batch FID fetch (attributes only, no geometry)
    fids_to_check: Set[int] = {fid for _, fid, _ in row_requests if fid is not None}
    fid_uuid_map: Dict[int, str] = {}
    if fids_to_check:
        req = QgsFeatureRequest().setFilterFids(list(fids_to_check))
        req.setFlags(QgsFeatureRequest.NoGeometry)
        if u_idx != -1:
            req.setSubsetOfAttributes([u_idx])
        else:
            req.setSubsetOfAttributes([])
        for feat in target_layer.getFeatures(req):
            fid_uuid_map[feat.id()] = _clean_uuid(feat.attribute(u_idx)) if u_idx != -1 else ""

    unresolved_uuids: List[Tuple[int, str]] = []
    for row, pref_fid, req_uuid in row_requests:
        if pref_fid is not None and pref_fid in fid_uuid_map:
            feat_u = fid_uuid_map[pref_fid]
            if not req_uuid or not feat_u or feat_u == req_uuid:
                resolved[row] = pref_fid
                continue
        if req_uuid:
            unresolved_uuids.append((row, req_uuid))
        elif pref_fid is not None and pref_fid in fid_uuid_map:
            resolved[row] = pref_fid

    # Step 2: Single-pass UUID lookup ONLY for rows not resolved by FID
    if unresolved_uuids and u_idx != -1:
        needed_uuids = {u for _, u in unresolved_uuids}
        uuid_to_fid: Dict[str, int] = {}
        req = QgsFeatureRequest()
        req.setFlags(QgsFeatureRequest.NoGeometry)
        req.setSubsetOfAttributes([u_idx])
        for feat in target_layer.getFeatures(req):
            fu = _clean_uuid(feat.attribute(u_idx))
            if fu and fu in needed_uuids and fu not in uuid_to_fid:
                uuid_to_fid[fu] = feat.id()
                if len(uuid_to_fid) == len(needed_uuids):
                    break
        for row, req_uuid in unresolved_uuids:
            if req_uuid in uuid_to_fid:
                resolved[row] = uuid_to_fid[req_uuid]

    return resolved


def update_values_by_expression(
    dialog: Any,
    layer: Optional[QgsVectorLayer],
    table: Any,
    **kwargs,
) -> Dict[str, Any]:
    """
    Interactive fix handler for "Update Values by Expression":
      1. Collects checked/selected rows in `table`.
      2. Opens popup for QGIS expression input + target column selection.
      3. Evaluates the expression (constant fast-path = 1 eval; field/geom expressions = minimal batch).
      4. Batch-applies results to table cells, error_layer, and underlying GeoJSON/CSV
         with UI repaints/signals suspended and single QGIS edit commands.
    """
    if not is_valid_qobject(table):
        return {"success": False, "fixed_count": 0, "message": "Results table is no longer available."}

    selected_rows = _collect_selected_rows(table)
    if not selected_rows:
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.information(
                dialog,
                "Nothing Selected",
                "Please tick or select at least one row before applying Update Values by Expression.",
            )
        return {"success": False, "fixed_count": 0, "message": "No rows selected."}

    editable_cols = _collect_editable_columns(table)
    if not editable_cols:
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(
                dialog,
                FIX_NAME,
                "No editable columns were found in the current results table.",
            )
        return {"success": False, "fixed_count": 0, "message": "No editable columns found."}

    # Smart default target column from current tab's target_cols property
    default_col_name: Optional[str] = None
    try:
        parent_w = table.parentWidget()
        while parent_w is not None:
            t_cols = parent_w.property("target_cols")
            if t_cols and isinstance(t_cols, (list, tuple)):
                editable_names_lower = {name.lower(): name for _, name in editable_cols}
                for tc in t_cols:
                    if str(tc).strip().lower() in editable_names_lower:
                        default_col_name = editable_names_lower[str(tc).strip().lower()]
                        break
                if default_col_name:
                    break
            parent_w = parent_w.parentWidget()
    except Exception:
        pass

    col_headers: Dict[int, str] = {}
    for c in range(1, max(1, table.columnCount() - 1)):
        h_it = table.horizontalHeaderItem(c)
        if h_it and h_it.text().strip():
            col_headers[c] = h_it.text().strip()

    sample_feat = _build_eval_feature(table, selected_rows[0], layer, col_headers)

    prompt_result = _prompt_expression_and_column(
        parent=dialog if is_valid_qobject(dialog) else None,
        editable_cols=editable_cols,
        layer=layer,
        sample_feature=sample_feat,
        selected_count=len(selected_rows),
        default_col_name=default_col_name,
    )
    if prompt_result is None:
        return {"success": False, "fixed_count": 0, "cancelled": True, "message": "Cancelled by user."}

    expr_text, target_col_idx, target_col_name = prompt_result
    total_selected = len(selected_rows)

    if dialog and hasattr(dialog, "_start_process_progress"):
        dialog._start_process_progress(
            f"Updating '{target_col_name}' for {total_selected:,} row(s)...",
            total_items=total_selected,
            initial=0,
        )

    prev_suppress_dirty = getattr(dialog, "_suppress_dirty_ui_refresh", False) if dialog else False
    if dialog is not None:
        dialog._suppress_dirty_ui_refresh = True

    try:
        return _execute_update_values_by_expression(
            dialog=dialog,
            layer=layer,
            table=table,
            selected_rows=selected_rows,
            col_headers=col_headers,
            sample_feat=sample_feat,
            expr_text=expr_text,
            target_col_idx=target_col_idx,
            target_col_name=target_col_name,
        )
    finally:
        if dialog is not None:
            dialog._suppress_dirty_ui_refresh = prev_suppress_dirty
        if dialog and hasattr(dialog, "_finish_process_progress"):
            dialog._finish_process_progress()


def _execute_update_values_by_expression(
    dialog: Any,
    layer: Optional[QgsVectorLayer],
    table: Any,
    selected_rows: List[int],
    col_headers: Dict[int, str],
    sample_feat: QgsFeature,
    expr_text: str,
    target_col_idx: int,
    target_col_name: str,
) -> Dict[str, Any]:
    """Internal implementation wrapped by progress bar and dirty-signal suppression."""
    # Pass 1: Prepare ONE expression & ONE context
    qexpr = QgsExpression(expr_text)
    if qexpr.hasParserError():
        err_msg = f"Invalid expression: {qexpr.parserErrorString()}"
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(dialog, FIX_NAME, err_msg)
        return {"success": False, "fixed_count": 0, "message": err_msg}

    ctx = _build_expression_context(layer)
    if not qexpr.prepare(ctx):
        err_msg = qexpr.evalErrorString() or qexpr.parserErrorString() or "Failed to prepare expression."
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(dialog, FIX_NAME, err_msg)
        return {"success": False, "fixed_count": 0, "message": err_msg}

    evaluated_updates: List[Tuple[int, str]] = []
    errors: List[str] = []

    if _is_constant_expression(qexpr, expr_text):
        # Fast path: evaluate literal/constant expression ONCE for all selected rows
        ctx.setFeature(sample_feat)
        val = qexpr.evaluate(ctx)
        if qexpr.hasEvalError():
            err_msg = f"Evaluation error: {qexpr.evalErrorString()}"
            if QMessageBox is not None and is_valid_qobject(dialog):
                QMessageBox.warning(dialog, FIX_NAME, err_msg)
            return {"success": False, "fixed_count": 0, "message": err_msg}
        const_val_str = "" if (val is None or val == NULL) else str(val)
        evaluated_updates = [(r, const_val_str) for r in selected_rows]
    else:
        # Field/geometry path: only read referenced columns & batch-fetch geometry if needed
        needs_geom = bool(qexpr.needsGeometry())
        ref_cols_lower = {str(c).lower() for c in qexpr.referencedColumns()}
        layer_fields = QgsFields(layer.fields()) if (layer and layer.isValid()) else QgsFields()
        if layer_fields.count() == 0:
            for c_name in col_headers.values():
                layer_fields.append(QgsField(c_name, QVariant.String if QVariant is not None else 10))

        # Build minimal column map for only referenced columns (or all if expression uses dynamic lookup)
        use_subset = bool(ref_cols_lower) and ("attribute(" not in expr_text.lower()) and ("attributes(" not in expr_text.lower())
        col_map: List[Tuple[int, int, Any]] = []
        for c_idx, c_name in col_headers.items():
            if use_subset and c_name.lower() not in ref_cols_lower:
                continue
            f_idx = layer_fields.indexOf(c_name)
            if f_idx != -1:
                col_map.append((c_idx, f_idx, layer_fields.at(f_idx).type()))

        # Batch-fetch base features from error_layer only when geometry or $id is needed
        base_feats_by_fid: Dict[int, QgsFeature] = {}
        if (needs_geom or "$" in expr_text) and layer and layer.isValid() and Qt is not None:
            needed_err_fids: List[int] = []
            for r in selected_rows:
                chk = table.item(r, 0)
                ef = _clean_int_fid(chk.data(Qt.UserRole + 3)) if chk is not None else None
                if ef is not None:
                    needed_err_fids.append(ef)
            if needed_err_fids:
                req = QgsFeatureRequest().setFilterFids(needed_err_fids)
                if not needs_geom:
                    req.setFlags(QgsFeatureRequest.NoGeometry)
                for bf in layer.getFeatures(req):
                    base_feats_by_fid[bf.id()] = bf

        reusable_feat = QgsFeature(layer_fields)
        for r in selected_rows:
            if base_feats_by_fid and Qt is not None:
                chk = table.item(r, 0)
                ef = _clean_int_fid(chk.data(Qt.UserRole + 3)) if chk is not None else None
                feat = QgsFeature(base_feats_by_fid[ef]) if (ef is not None and ef in base_feats_by_fid) else reusable_feat
            else:
                feat = reusable_feat

            _populate_feature_attrs_from_table(feat, table, r, col_map)
            ctx.setFeature(feat)
            val = qexpr.evaluate(ctx)
            if qexpr.hasEvalError():
                errors.append(f"Row {r + 1}: {qexpr.evalErrorString()}")
                continue
            val_str = "" if (val is None or val == NULL) else str(val)
            evaluated_updates.append((r, val_str))

    if not evaluated_updates:
        err_msg = "No rows were updated."
        if errors:
            err_msg += "\n\nEvaluation error(s):\n" + "\n".join(errors[:5])
        if QMessageBox is not None and is_valid_qobject(dialog):
            QMessageBox.warning(dialog, FIX_NAME, err_msg)
        return {"success": False, "fixed_count": 0, "message": err_msg}

    # Pass 2: Extract row metadata & batch-resolve target feature IDs (O(N + M))
    fn_lower = target_col_name.strip().lower()
    is_uuid_edit = fn_lower in _UUID_FIELD_NAMES
    is_df_field = fn_lower.startswith("df_")
    clean_prop = target_col_name[3:] if is_df_field else target_col_name

    row_meta: List[Dict[str, Any]] = []
    main_requests: List[Tuple[int, Optional[int], str]] = []
    form2_requests: List[Tuple[int, Optional[int], str]] = []

    for r, val_str in evaluated_updates:
        cell = table.item(r, target_col_idx)
        if cell is None:
            continue
        chk_item = table.item(r, 0)
        if Qt is not None:
            target_fid = cell.data(Qt.UserRole) if cell.data(Qt.UserRole) is not None else (chk_item.data(Qt.UserRole) if chk_item else None)
            orig_map_uuid = cell.data(Qt.UserRole + 1) or (chk_item.data(Qt.UserRole + 1) if chk_item else None)
            err_fid = cell.data(Qt.UserRole + 3) if cell.data(Qt.UserRole + 3) is not None else (chk_item.data(Qt.UserRole + 3) if chk_item else None)
            df_fid = cell.data(Qt.UserRole + 4) if cell.data(Qt.UserRole + 4) is not None else (chk_item.data(Qt.UserRole + 4) if chk_item else None)
            orig_df_uuid = cell.data(Qt.UserRole + 5) or (chk_item.data(Qt.UserRole + 5) if chk_item else None)
            raw_sf_fid = None
            for cand_sf in (cell.data(Qt.UserRole + 6), chk_item.data(Qt.UserRole + 6) if chk_item else None):
                if cand_sf is not None and str(cand_sf).strip() not in ("", "NULL", "None"):
                    raw_sf_fid = cand_sf
                    break
            sf_fid = (
                raw_sf_fid
                if raw_sf_fid is not None
                else (
                    target_fid
                    if (df_fid is None or str(df_fid).strip() in ("", "NULL", "None")) and target_fid != err_fid
                    else None
                )
            )
            orig_sf_uuid = cell.data(Qt.UserRole + 7) or (chk_item.data(Qt.UserRole + 7) if chk_item else None) or orig_map_uuid
        else:
            target_fid = orig_map_uuid = err_fid = df_fid = orig_df_uuid = sf_fid = orig_sf_uuid = None

        row_meta.append({
            "row": r,
            "val_str": val_str,
            "cell": cell,
            "chk_item": chk_item,
            "err_fid": _clean_int_fid(err_fid if err_fid is not None else target_fid),
            "df_fid": df_fid,
            "orig_df_uuid": orig_df_uuid,
            "orig_map_uuid": orig_map_uuid,
        })
        if is_df_field or is_uuid_edit:
            form2_requests.append((r, _clean_int_fid(df_fid), _clean_uuid(orig_df_uuid or orig_map_uuid)))
        if (not is_df_field) or is_uuid_edit:
            main_requests.append((r, _clean_int_fid(sf_fid), _clean_uuid(orig_sf_uuid or orig_map_uuid or orig_df_uuid)))

    # Resolve layers & field indices once
    err_field_idx = -1
    err_field_type = None
    if layer and layer.isValid():
        err_field_idx = layer.fields().indexOf(target_col_name)
        if err_field_idx != -1:
            err_field_type = layer.fields().at(err_field_idx).type()
            if not layer.isEditable():
                layer.startEditing()

    form2_layer = None
    form2_field_idx = -1
    form2_field_type = None
    form2_fid_by_row: Dict[int, int] = {}
    if (is_df_field or is_uuid_edit) and dialog and hasattr(dialog, "_get_or_load_form2_layer"):
        form2_layer = dialog._get_or_load_form2_layer()
        if form2_layer and form2_layer.isValid():
            cand_names = (
                ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid")
                if is_uuid_edit
                else (clean_prop, target_col_name, f"df_{clean_prop}")
            )
            for cand in cand_names:
                idx = form2_layer.fields().lookupField(cand)
                if idx != -1:
                    form2_field_idx = idx
                    form2_field_type = form2_layer.fields().at(idx).type()
                    break
            if form2_field_idx != -1:
                form2_fid_by_row = _resolve_layer_feature_ids_batch(
                    form2_layer, form2_requests, ("mapid", "df_mapid", "map_uuid", "df_map_uuid", "uuid")
                )
                if form2_fid_by_row and not form2_layer.isEditable():
                    form2_layer.startEditing()

    main_layer = None
    main_field_idx = -1
    main_field_type = None
    main_fid_by_row: Dict[int, int] = {}
    if (not is_df_field or is_uuid_edit) and dialog and hasattr(dialog, "_get_or_load_main_building_layer"):
        main_layer = dialog._get_or_load_main_building_layer()
        if main_layer and main_layer.isValid():
            cand_names = (
                ("map_uuid", "sf_map_uuid", "mapid", "uuid")
                if is_uuid_edit
                else (target_col_name[3:] if target_col_name.startswith("sf_") else target_col_name, target_col_name)
            )
            for cand in cand_names:
                idx = main_layer.fields().lookupField(cand)
                if idx != -1:
                    main_field_idx = idx
                    main_field_type = main_layer.fields().at(idx).type()
                    break
            if main_field_idx != -1:
                main_fid_by_row = _resolve_layer_feature_ids_batch(
                    main_layer, main_requests, ("map_uuid", "sf_map_uuid", "mapid", "uuid")
                )
                if main_fid_by_row and not main_layer.isEditable():
                    main_layer.startEditing()

    # Pre-create modified cell brushes once outside the loop
    mod_bg_brush = None
    mod_fg_brush = None
    if QBrush is not None and QColor is not None and dialog and hasattr(dialog, "_get_theme_colors"):
        try:
            colors = dialog._get_theme_colors()
            mod_bg_brush = QBrush(QColor(colors["warning_bg"]))
            mod_fg_brush = QBrush(QColor(colors["warning_text"]))
        except Exception:
            mod_bg_brush = None
            mod_fg_brush = None

    # Suspend table signals, sorting, and repaints + suppress layer signals during batch edit
    err_can_edit = bool(layer and layer.isValid() and err_field_idx != -1 and layer.isEditable())
    f2_can_edit = bool(form2_layer and form2_layer.isValid() and form2_field_idx != -1 and form2_layer.isEditable())
    main_can_edit = bool(main_layer and main_layer.isValid() and main_field_idx != -1 and main_layer.isEditable())

    if err_can_edit:
        layer.beginEditCommand(FIX_NAME)
    if f2_can_edit:
        form2_layer.beginEditCommand(FIX_NAME)
    if main_can_edit:
        main_layer.beginEditCommand(FIX_NAME)

    prev_err_blocked = layer.blockSignals(True) if err_can_edit else False
    prev_f2_blocked = form2_layer.blockSignals(True) if f2_can_edit else False
    prev_main_blocked = main_layer.blockSignals(True) if main_can_edit else False

    prev_populating = bool(table.property("is_populating"))
    prev_sorting = bool(table.isSortingEnabled()) if hasattr(table, "isSortingEnabled") else False
    prev_blocked = table.blockSignals(True)
    if hasattr(table, "setUpdatesEnabled"):
        table.setUpdatesEnabled(False)
    if prev_sorting:
        table.setSortingEnabled(False)
    table.setProperty("is_populating", True)

    updated_count = 0
    total_to_write = len(row_meta)
    progress_step = max(1, total_to_write // 10)
    try:
        unchecked_state = Qt.Unchecked if Qt is not None else 0
        pending_edits = getattr(dialog, "_pending_json_edits", None) if dialog else None

        for idx_i, meta in enumerate(row_meta):
            r = meta["row"]
            val_str = meta["val_str"]
            cell = meta["cell"]
            chk_item = meta["chk_item"]

            # 1. Update table cell text & modified styling
            cell.setText(val_str)
            if mod_bg_brush is not None and mod_fg_brush is not None:
                cell.setBackground(mod_bg_brush)
                cell.setForeground(mod_fg_brush)
            elif dialog and hasattr(dialog, "_style_table_cell"):
                dialog._style_table_cell(cell, "modified")

            # 2. Update error/results memory layer
            if err_can_edit and meta["err_fid"] is not None:
                err_val = _coerce_value_for_field(val_str, err_field_type)
                layer.changeAttributeValue(meta["err_fid"], err_field_idx, err_val)

            # 3. Update Form 2 layer + pending JSON/CSV edits if df_* or UUID
            if is_df_field or is_uuid_edit:
                f2_fid = form2_fid_by_row.get(r)
                if f2_can_edit and f2_fid is not None:
                    f2_val = _coerce_value_for_field(val_str, form2_field_type)
                    form2_layer.changeAttributeValue(f2_fid, form2_field_idx, f2_val)

                if pending_edits is not None:
                    df_fid = meta["df_fid"]
                    disk_uuid = meta["orig_df_uuid"] or meta["orig_map_uuid"]
                    rec_k = f"fid_{df_fid}" if df_fid is not None else (f"uuid_{disk_uuid}" if disk_uuid else None)
                    if rec_k is None:
                        continue
                    if rec_k not in pending_edits:
                        pending_edits[rec_k] = {
                            "df_fid": df_fid,
                            "uuid": disk_uuid,
                            "props": {},
                        }
                    if is_uuid_edit:
                        pending_edits[rec_k]["props"]["map_uuid"] = val_str
                        pending_edits[rec_k]["props"]["mapid"] = val_str
                        pending_edits[rec_k]["props"]["df_map_uuid"] = val_str
                        pending_edits[rec_k]["props"]["df_mapid"] = val_str
                    else:
                        pending_edits[rec_k]["props"][clean_prop] = val_str

                if Qt is not None and (is_uuid_edit or fn_lower in ("df_map_uuid", "df_mapid")):
                    cell.setData(Qt.UserRole + 5, val_str)
                    if chk_item is not None:
                        chk_item.setData(Qt.UserRole + 5, val_str)

            # 4. Update main building points GeoJSON layer if sf_* / unprefixed or UUID
            if (not is_df_field) or is_uuid_edit:
                m_fid = main_fid_by_row.get(r)
                if main_can_edit and m_fid is not None:
                    m_val = _coerce_value_for_field(val_str, main_field_type)
                    main_layer.changeAttributeValue(m_fid, main_field_idx, m_val)

                if Qt is not None and is_uuid_edit:
                    cell.setData(Qt.UserRole + 7, val_str)
                    cell.setData(Qt.UserRole + 1, val_str)
                    if chk_item is not None:
                        chk_item.setData(Qt.UserRole + 7, val_str)
                        chk_item.setData(Qt.UserRole + 1, val_str)

            # Uncheck processed row
            if chk_item is not None and hasattr(chk_item, "setCheckState"):
                chk_item.setCheckState(unchecked_state)

            updated_count += 1
            if (
                dialog
                and hasattr(dialog, "_update_process_progress")
                and ((idx_i + 1) % progress_step == 0 or (idx_i + 1) == total_to_write)
            ):
                dialog._update_process_progress(
                    idx_i + 1,
                    f"Updating '{target_col_name}' ({idx_i + 1:,} / {total_to_write:,})...",
                    total_items=total_to_write,
                )
    finally:
        if err_can_edit:
            layer.blockSignals(prev_err_blocked)
            layer.endEditCommand()
        if f2_can_edit:
            form2_layer.blockSignals(prev_f2_blocked)
            form2_layer.endEditCommand()
        if main_can_edit:
            main_layer.blockSignals(prev_main_blocked)
            main_layer.endEditCommand()

        table.setProperty("is_populating", prev_populating)
        if prev_sorting:
            table.setSortingEnabled(True)
        table.blockSignals(prev_blocked)
        if hasattr(table, "setUpdatesEnabled"):
            table.setUpdatesEnabled(True)
            table.viewport().update()

    if updated_count > 0:
        if dialog and hasattr(dialog, "_mark_unsaved_table_edit"):
            dialog._mark_unsaved_table_edit()

        if dialog and hasattr(dialog, "_scroll_to_column"):
            try:
                field_names = [col_headers[c] for c in sorted(col_headers.keys())]
                dialog._scroll_to_column(table, target_col_name, field_names)
            except Exception:
                pass

    msg = f"Updated '{target_col_name}' for {updated_count} of {len(selected_rows)} selected row(s)."
    if errors:
        preview_errs = "\n".join(errors[:5])
        if len(errors) > 5:
            preview_errs += f"\n...and {len(errors) - 5} more error(s)."
        msg += f"\n\nEvaluation error(s):\n{preview_errs}"

    if dialog and hasattr(dialog, "_finish_process_progress"):
        dialog._finish_process_progress(
            f"Updated '{target_col_name}' on {updated_count} row(s) via expression (Press Ctrl+S to save)"
        )
    elif dialog and hasattr(dialog, "lbl_footer_status") and is_valid_qobject(dialog.lbl_footer_status):
        dialog.lbl_footer_status.setText(
            f"Updated '{target_col_name}' on {updated_count} row(s) via expression (Press Ctrl+S to save)"
        )

    if QMessageBox is not None and is_valid_qobject(dialog):
        if errors:
            QMessageBox.warning(dialog, FIX_NAME, msg)
        else:
            QMessageBox.information(dialog, FIX_NAME, msg)

    return {
        "success": updated_count > 0 and not errors,
        "fixed_count": updated_count,
        "target_column": target_col_name,
        "expression": expr_text,
        "message": msg,
    }


def _run_fix_update_values_by_expression(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Headless or UI-backed entry point for Update Values by Expression.
    If `dialog` and `table` are passed, launches the interactive expression + column popup.
    Otherwise, requires `expression` and `target_column` kwargs to evaluate directly on `main_layer`.
    """
    dialog = kwargs.get("dialog")
    table = kwargs.get("table")
    error_layer = kwargs.get("error_layer")
    if dialog is not None and table is not None and is_valid_qobject(dialog) and is_valid_qobject(table):
        return update_values_by_expression(
            dialog,
            error_layer or main_layer,
            table,
            **kwargs,
        )

    expr_text = str(kwargs.get("expression") or "").strip()
    target_col = str(kwargs.get("target_column") or "").strip()
    if not expr_text or not target_col:
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": "Both 'expression' and 'target_column' are required for headless execution.",
        }

    active_layer = main_layer if (main_layer and main_layer.isValid()) else error_layer
    if not active_layer or not active_layer.isValid():
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": "No valid layer provided.",
        }

    f_idx = active_layer.fields().indexOf(target_col)
    if f_idx == -1 and target_col.lower().startswith("sf_"):
        f_idx = active_layer.fields().indexOf(target_col[3:])
    if f_idx == -1:
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": f"Target column '{target_col}' not found in layer.",
        }

    qexpr = QgsExpression(expr_text)
    if qexpr.hasParserError():
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": f"Expression syntax error: {qexpr.parserErrorString()}",
        }

    ctx = _build_expression_context(active_layer)
    if not qexpr.prepare(ctx):
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": qexpr.evalErrorString() or "Failed to prepare expression.",
        }

    req = QgsFeatureRequest()
    if target_fids:
        req.setFilterFids([int(f) for f in target_fids if f is not None])
    if not qexpr.needsGeometry():
        req.setFlags(QgsFeatureRequest.NoGeometry)

    updates: List[Tuple[int, Any]] = []
    if _is_constant_expression(qexpr, expr_text):
        val = qexpr.evaluate(ctx)
        if not qexpr.hasEvalError():
            const_val = val if val is not None else NULL
            req.setSubsetOfAttributes([])
            for feat in active_layer.getFeatures(req):
                updates.append((feat.id(), const_val))
    else:
        for feat in active_layer.getFeatures(req):
            ctx.setFeature(feat)
            val = qexpr.evaluate(ctx)
            if qexpr.hasEvalError():
                continue
            updates.append((feat.id(), val if val is not None else NULL))

    if not active_layer.isEditable() and not active_layer.startEditing():
        return {
            "success": False,
            "fixed_count": 0,
            "updated_values": {},
            "message": "Layer could not be opened for editing.",
        }

    active_layer.beginEditCommand(FIX_NAME)
    try:
        for fid, val in updates:
            active_layer.changeAttributeValue(fid, f_idx, val)
    finally:
        active_layer.endEditCommand()

    if feedback:
        feedback.pushInfo(f"Updated '{target_col}' for {len(updates)} feature(s) using expression.")

    return {
        "success": True,
        "fixed_count": len(updates),
        "updated_values": {},
        "message": f"Updated '{target_col}' for {len(updates)} feature(s).",
    }


def run_fix(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Execute Update Values by Expression fix."""
    return _run_fix_update_values_by_expression(
        main_layer,
        target_fids=target_fids,
        target_uuids=target_uuids,
        feedback=feedback,
        **kwargs,
    )
