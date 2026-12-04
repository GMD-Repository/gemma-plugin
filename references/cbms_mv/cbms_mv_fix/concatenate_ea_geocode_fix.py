# -*- coding: utf-8 -*-
"""
CBMS Map Validation - Concatenate EA Geocode Process
Action: "Concatenate the ea_geocode"
Validation ID: mv_2027_hp_4c_1101_geocode__missing

Computes missing EA geocode following a 4-step prioritized fallback cascade:
  1) Direct sf_* columns (sf_province_code, sf_city_mun_code, sf_barangay_code, sf_ean)
  2) Direct standard boundary columns (province_code, city_mun_code, barangay_code, ean)
  3) sf_bsn_geoid (first 14 chars)
  4) bsn_geoid (first 14 chars)
"""
from typing import Any, Dict, List, Optional

from qgis.core import (
    NULL,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsProcessingFeedback,
    QgsVectorLayer,
)
try:
    from qgis.PyQt.QtCore import Qt, QVariant
    from qgis.PyQt.QtWidgets import QMessageBox
except ImportError:
    try:
        from PyQt5.QtCore import Qt, QVariant
        from PyQt5.QtWidgets import QMessageBox
    except ImportError:
        Qt = None
        QVariant = None
        QMessageBox = None

try:
    from .common import _flatten_ids, _get_val, is_valid_qobject, make_unique_feature_key
except ImportError:
    from common import _flatten_ids, _get_val, is_valid_qobject, make_unique_feature_key

FIX_ID = "mv_2027_hp_4c_1101_geocode__missing"
FIX_NAME = "Concatenate and paste EA geocode"
FIX_DESCRIPTION = (
    "Calculates and assigns 'sf_ea_geocode' using 4 prioritized fallback steps: "
    "1) Direct concatenation of sf_* columns, 2) Direct concatenation of standard boundary columns, "
    "3) sf_bsn_geoid (first 14 chars), 4) bsn_geoid (first 14 chars)."
)


def compute_ea_geocode_field_calculator(
    feature: QgsFeature,
    layer: Optional[QgsVectorLayer] = None,
) -> str:
    """
    Computes EA geocode using the 4-step priority process:
      1. All sf_* columns (sf_province_code, sf_city_mun_code, sf_barangay_code, sf_ean)
      2. All standard columns (province_code, city_mun_code, barangay_code, ean)
      3. left(sf_bsn_geoid, 14)
      4. left(bsn_geoid, 14)
    """
    # 1. Try QGIS Expression Engine
    exp_str = (
        'coalesce('
        # 1st Priority: sf_* columns (all must be non-null & non-empty & not NULL/NONE, direct concat)
        'if("sf_province_code" IS NOT NULL AND upper(trim(to_string("sf_province_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"sf_city_mun_code" IS NOT NULL AND upper(trim(to_string("sf_city_mun_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"sf_barangay_code" IS NOT NULL AND upper(trim(to_string("sf_barangay_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"sf_ean" IS NOT NULL AND upper(trim(to_string("sf_ean"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\'), '
        'concat(to_string("sf_province_code"), to_string("sf_city_mun_code"), '
        'to_string("sf_barangay_code"), to_string("sf_ean")), NULL), '
        # 2nd Priority: standard boundary columns (all must be non-null & non-empty & not NULL/NONE, direct concat)
        'if("province_code" IS NOT NULL AND upper(trim(to_string("province_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"city_mun_code" IS NOT NULL AND upper(trim(to_string("city_mun_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"barangay_code" IS NOT NULL AND upper(trim(to_string("barangay_code"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\') AND '
        '"ean" IS NOT NULL AND upper(trim(to_string("ean"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\'), '
        'concat(to_string("province_code"), to_string("city_mun_code"), '
        'to_string("barangay_code"), to_string("ean")), NULL), '
        # 3rd Priority: left(sf_bsn_geoid, 14)
        'if("sf_bsn_geoid" IS NOT NULL AND upper(trim(to_string("sf_bsn_geoid"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\'), '
        'substr(to_string("sf_bsn_geoid"), 1, 14), NULL), '
        # 4th Priority: left(bsn_geoid, 14)
        'if("bsn_geoid" IS NOT NULL AND upper(trim(to_string("bsn_geoid"))) NOT IN (\'\', \'NULL\', \'NONE\', \'NAN\'), '
        'substr(to_string("bsn_geoid"), 1, 14), NULL), '
        '\'\')'
    )

    try:
        exp = QgsExpression(exp_str)
        ctx = QgsExpressionContext()
        if layer and hasattr(QgsExpressionContextUtils, "globalProjectLayerScopes"):
            ctx.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        ctx.setFeature(feature)
        res = exp.evaluate(ctx)
        if res and res != NULL and not str(res).startswith(("<", "Mock")) and str(res).strip():
            return str(res).strip()
    except Exception:
        pass

    # 2. Resilient Python Fallback Engine (Direct Concatenation)
    # 1st Priority: sf_* columns
    p1, m1, b1, e1 = (
        _get_val(feature, "sf_province_code"),
        _get_val(feature, "sf_city_mun_code"),
        _get_val(feature, "sf_barangay_code"),
        _get_val(feature, "sf_ean"),
    )
    if p1 is not None and m1 is not None and b1 is not None and e1 is not None:
        return f"{p1}{m1}{b1}{e1}"

    # 2nd Priority: standard boundary columns
    p2, m2, b2, e2 = (
        _get_val(feature, "province_code"),
        _get_val(feature, "city_mun_code"),
        _get_val(feature, "barangay_code"),
        _get_val(feature, "ean"),
    )
    if p2 is not None and m2 is not None and b2 is not None and e2 is not None:
        return f"{p2}{m2}{b2}{e2}"

    # 3rd Priority: left(sf_bsn_geoid, 14)
    bsn1 = _get_val(feature, "sf_bsn_geoid")
    if bsn1 is not None:
        return bsn1[:14]

    # 4th Priority: left(bsn_geoid, 14)
    bsn2 = _get_val(feature, "bsn_geoid")
    if bsn2 is not None:
        return bsn2[:14]

    return ""


def _compute_ea_geocode_from_dict(attrs: Dict[str, Any]) -> str:
    """Compute EA Geocode from a row attribute dictionary using the 4-step priority cascade."""
    a_lower = {}
    for k, v in attrs.items():
        if v is not None and v != NULL:
            s = str(v).strip()
            if s and s.upper() not in ("", "NULL", "NONE", "NAN"):
                a_lower[str(k).strip().lower()] = s

    p1 = a_lower.get("sf_province_code")
    m1 = a_lower.get("sf_city_mun_code")
    b1 = a_lower.get("sf_barangay_code")
    e1 = a_lower.get("sf_ean")
    if p1 and m1 and b1 and e1:
        return f"{p1}{m1}{b1}{e1}"

    p2 = a_lower.get("province_code") or a_lower.get("df_province_code")
    m2 = a_lower.get("city_mun_code") or a_lower.get("df_city_mun_code")
    b2 = a_lower.get("barangay_code") or a_lower.get("df_barangay_code")
    e2 = a_lower.get("ean") or a_lower.get("df_ean")
    if p2 and m2 and b2 and e2:
        return f"{p2}{m2}{b2}{e2}"

    bsn1 = a_lower.get("sf_bsn_geoid")
    if bsn1:
        return bsn1[:14]

    bsn2 = a_lower.get("bsn_geoid") or a_lower.get("df_bsn_geoid")
    if bsn2:
        return bsn2[:14]

    return ""


def _inspect_missing_ea_geocode_columns(
    feat: Optional[QgsFeature] = None,
    row_attrs: Optional[Dict[str, Any]] = None,
    ef: Optional[QgsFeature] = None,
) -> List[str]:
    """Return the list of required columns that are NULL/empty when EA Geocode concatenation produces NULL."""
    a_lower: Dict[str, str] = {}
    if row_attrs:
        for k, v in row_attrs.items():
            if v is not None and v != NULL:
                s = str(v).strip()
                if s and s.upper() not in ("", "NULL", "NONE", "NAN"):
                    a_lower[str(k).strip().lower()] = s

    def _has_any(*col_names: str) -> bool:
        for cn in col_names:
            if feat is not None and _get_val(feat, cn) is not None:
                return True
            if ef is not None and _get_val(ef, cn) is not None:
                return True
            if cn.lower() in a_lower:
                return True
        return False

    missing_cols: List[str] = []
    if not _has_any("sf_province_code", "province_code", "df_province_code"):
        missing_cols.append("sf_province_code / province_code")
    if not _has_any("sf_city_mun_code", "city_mun_code", "df_city_mun_code"):
        missing_cols.append("sf_city_mun_code / city_mun_code")
    if not _has_any("sf_barangay_code", "barangay_code", "df_barangay_code"):
        missing_cols.append("sf_barangay_code / barangay_code")
    if not _has_any("sf_ean", "ean", "df_ean"):
        missing_cols.append("sf_ean / ean")
    if not _has_any("sf_bsn_geoid", "bsn_geoid", "df_bsn_geoid"):
        missing_cols.append("sf_bsn_geoid / bsn_geoid")
    return missing_cols


def _build_null_ea_geocode_message(
    null_records: List[Dict[str, Any]],
    selected_count: int = 0,
) -> str:
    """Build a detailed user-facing prompt indicating that all required columns need to be checked when EA Geocode remains NULL."""
    count = len(null_records) or selected_count
    count_str = f"{count} selected record(s)" if count > 0 else "all selected record(s)"
    header = (
        f"The concatenated EA GEOCODE is still NULL for {count_str}.\n"
        "All required columns need to be checked because one or more values are missing or NULL.\n\n"
    )
    row_lines: List[str] = []
    for item in null_records[:5]:
        label = item.get("label", "Record")
        missing = item.get("missing_cols") or []
        if missing:
            row_lines.append(f"  • {label}: check {', '.join(missing)}")
        else:
            row_lines.append(f"  • {label}: all required columns need to be checked")
    if len(null_records) > 5:
        row_lines.append(f"  • ...and {len(null_records) - 5} more record(s).")

    rows_section = ("Affected Record(s):\n" + "\n".join(row_lines) + "\n\n") if row_lines else ""

    columns_guide = (
        "All columns that need to be checked:\n\n"
        "1st Scenario (Geographic Codes):\n"
        "  • sf_province_code (or province_code)\n"
        "  • sf_city_mun_code (or city_mun_code)\n"
        "  • sf_barangay_code (or barangay_code)\n"
        "  • sf_ean (or ean)\n\n"
        "2nd Scenario (BSN GEOID — first 14 chars):\n"
        "  • sf_bsn_geoid (or bsn_geoid)"
    )
    return f"{header}{rows_section}{columns_guide}"


def _run_fix_ea_geocode(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    target_keys: Optional[Any] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Execute automated fix: computes EA geocode using the 4-step priority logic
    and assigns it to building points layer.
    """
    error_layer = kwargs.get("error_layer")
    target_err_fids = kwargs.get("target_err_fids")
    target_err_set = _flatten_ids(target_err_fids) if target_err_fids is not None else set()

    active_layer = main_layer if (main_layer and main_layer.isValid()) else error_layer
    if not active_layer or not active_layer.isValid():
        return {"success": False, "message": "The Building Points file is missing or could not be opened.", "fixed_count": 0, "updated_values": {}}

    target_keys_set = set(target_keys) if target_keys else set()
    target_keys_lower = {str(k).strip().lower() for k in target_keys_set if k}
    is_targeted = (
        (target_fids is not None)
        or (target_uuids is not None)
        or bool(target_keys_set)
        or (target_err_fids is not None)
    )
    target_set = _flatten_ids(target_fids) | _flatten_ids(target_uuids)

    if is_targeted and not target_set and not target_keys_set and not target_err_set:
        return {"success": True, "fixed_count": 0, "updated_values": {}, "message": "No valid target ID or UUID provided."}

    field_names = active_layer.fields().names() if hasattr(active_layer.fields(), "names") else []
    target_fields = [f for f in ("sf_ea_geocode", "ea_geocode", "geocode") if f in field_names]

    if not target_fields:
        if not active_layer.isEditable():
            active_layer.startEditing()
        new_fld = QgsField("ea_geocode", QVariant.String, len=30)
        if hasattr(active_layer, "addAttribute") and active_layer.isEditable() and getattr(active_layer, "providerType", lambda: "memory")() != "memory":
            active_layer.addAttribute(new_fld)
        else:
            active_layer.dataProvider().addAttributes([new_fld])
            active_layer.updateFields()
        target_fields.append("ea_geocode")
        field_names = active_layer.fields().names() if hasattr(active_layer.fields(), "names") else []

    if not active_layer.isEditable() and not active_layer.startEditing():
        return {"success": False, "fixed_count": 0, "updated_values": {}, "message": "The Building Points file could not be opened for editing."}

    if error_layer and error_layer.isValid() and error_layer != active_layer:
        if not error_layer.isEditable():
            try:
                error_layer.startEditing()
            except Exception:
                pass

    is_error_active = (error_layer is not None and active_layer == error_layer)
    updated_values: Dict[Any, Dict[str, str]] = {}
    fixed_count = 0
    null_records: List[Dict[str, Any]] = []
    table = kwargs.get("table")
    dialog = kwargs.get("dialog")
    target_rows = kwargs.get("target_rows")

    rows_to_process: List[int] = []
    if target_rows is not None:
        rows_to_process = [r for r in target_rows if r is not None]
    elif table is not None and is_valid_qobject(table):
        for r in range(table.rowCount()):
            item0 = table.item(r, 0)
            if item0:
                is_checked = (
                    (item0.checkState() == (Qt.Checked if Qt else 2))
                    if hasattr(item0, "checkState")
                    else getattr(item0, "isChecked", lambda: False)()
                )
                if is_checked:
                    rows_to_process.append(r)
        if not rows_to_process and hasattr(table, "selectionModel") and table.selectionModel():
            selected_indexes = table.selectionModel().selectedRows()
            if selected_indexes:
                rows_to_process = [idx.row() for idx in selected_indexes]

    # Branch A: Process strictly by selected table rows (1-to-1 row counting)
    if rows_to_process and table is not None and is_valid_qobject(table):
        for r in rows_to_process:
            if feedback and feedback.isCanceled():
                break
            item0 = table.item(r, 0)
            s_fid = item0.data(Qt.UserRole) if item0 else None
            u_str = str(item0.data(Qt.UserRole + 1) or "").strip() if item0 else ""
            e_fid = item0.data(Qt.UserRole + 3) if item0 else None
            df_f = item0.data(Qt.UserRole + 4) if item0 else None
            df_u = str(item0.data(Qt.UserRole + 5) or "").strip() if item0 else ""
            sf_f = item0.data(Qt.UserRole + 6) if item0 else None
            sf_u = str(item0.data(Qt.UserRole + 7) or "").strip() if item0 else ""

            target_idx = target_rows.index(r) if (target_rows and r in target_rows) else r
            if (s_fid is None or str(s_fid).strip() in ("", "NULL", "None")) and target_fids and target_idx < len(target_fids):
                s_fid = target_fids[target_idx]
            if not u_str and target_uuids and target_idx < len(target_uuids):
                u_str = str(target_uuids[target_idx] or "").strip()

            if sf_f is not None and str(sf_f).strip() not in ("", "NULL", "None"):
                row_main_fid = sf_f
            elif (
                s_fid is not None
                and str(s_fid).strip() not in ("", "NULL", "None")
                and (df_f is None or str(df_f).strip() in ("", "NULL", "None"))
                and s_fid != e_fid
            ):
                row_main_fid = s_fid
            else:
                row_main_fid = None

            row_uuid = sf_u or u_str or df_u
            key_fid = (
                row_main_fid
                if row_main_fid is not None
                else (df_f if (df_f is not None and str(df_f).strip() not in ("", "NULL", "None")) else e_fid)
            )
            row_ukey = make_unique_feature_key(key_fid, row_uuid)

            row_attrs = {}
            for c in range(table.columnCount()):
                h_item = table.horizontalHeaderItem(c)
                col_name = h_item.text().strip() if h_item else ""
                it = table.item(r, c)
                if it and col_name:
                    row_attrs[col_name] = it.text().strip()

            feat = None
            if active_layer and active_layer.isValid():
                lookup_fid = e_fid if is_error_active else row_main_fid
                if not is_error_active and dialog and hasattr(dialog, "_find_main_feature"):
                    try:
                        lookup_uuid = sf_u if row_main_fid is not None else row_uuid
                        cand_f = dialog._find_main_feature(active_layer, fid=lookup_fid, map_uuid=lookup_uuid)
                        if cand_f and cand_f.isValid():
                            feat = cand_f
                    except Exception:
                        feat = None
                if (not feat or not feat.isValid()) and lookup_fid is not None:
                    try:
                        fid_int = int(str(lookup_fid).strip()) if str(lookup_fid).strip().lstrip("-").isdigit() else lookup_fid
                        cand_feat = active_layer.getFeature(fid_int)
                        if cand_feat and cand_feat.isValid():
                            if row_uuid and not is_error_active:
                                f_u = ""
                                for col in ("sf_map_uuid", "map_uuid", "uuid"):
                                    if col in field_names:
                                        v = cand_feat.attribute(col)
                                        if v is not None and v != NULL and str(v).strip().lower() not in ("", "null", "none"):
                                            f_u = str(v).strip()
                                            break
                                if not f_u or f_u.lower() == row_uuid.lower():
                                    feat = cand_feat
                            else:
                                feat = cand_feat
                    except Exception:
                        feat = None
                if (not feat or not feat.isValid()) and row_uuid:
                    for f in active_layer.getFeatures():
                        u_cand = ""
                        for col in ("sf_map_uuid", "map_uuid", "uuid"):
                            if col in field_names:
                                v = f.attribute(col)
                                if v is not None and v != NULL and str(v).strip().lower() not in ("", "null", "none"):
                                    u_cand = str(v).strip()
                                    break
                        if u_cand and u_cand.lower() == row_uuid.lower():
                            feat = f
                            break

            ef = None
            if error_layer and error_layer.isValid():
                if e_fid is not None:
                    try:
                        efid_int = int(str(e_fid).strip()) if str(e_fid).strip().lstrip("-").isdigit() else e_fid
                        ef = error_layer.getFeature(efid_int)
                    except Exception:
                        ef = None
                if (not ef or not ef.isValid()) and row_uuid:
                    err_fnames = error_layer.fields().names() if hasattr(error_layer.fields(), "names") else []
                    for f in error_layer.getFeatures():
                        u_cand = ""
                        for col in ("sf_map_uuid", "map_uuid", "uuid"):
                            if col in err_fnames:
                                v = f.attribute(col)
                                if v and str(v).strip().lower() not in ("", "null", "none"):
                                    u_cand = str(v).strip()
                                    break
                        if u_cand and u_cand.lower() == row_uuid.lower():
                            ef = f
                            break

            target_feat = feat if (feat and feat.isValid()) else (ef if (ef and ef.isValid()) else None)
            concat_geocode = ""
            if target_feat:
                concat_geocode = compute_ea_geocode_field_calculator(target_feat, active_layer if feat else error_layer)
            if not concat_geocode and row_attrs:
                concat_geocode = _compute_ea_geocode_from_dict(row_attrs)
            if not concat_geocode and ef and ef.isValid():
                concat_geocode = compute_ea_geocode_field_calculator(ef, error_layer)

            if not concat_geocode:
                fid_disp = key_fid if key_fid is not None else (r + 1)
                null_records.append({
                    "label": f"Row #{r + 1} (FID: {fid_disp})",
                    "missing_cols": _inspect_missing_ea_geocode_columns(target_feat, row_attrs, ef),
                })
                continue

            if not is_error_active and (not feat or not feat.isValid()):
                fid_disp = key_fid if key_fid is not None else (r + 1)
                null_records.append({
                    "label": f"Row #{r + 1} (FID: {fid_disp})",
                    "missing_cols": ["matching feature in Building Points (.geojson)"],
                })
                continue

            if feat and feat.isValid():
                for tf_name in target_fields:
                    idx = active_layer.fields().indexOf(tf_name)
                    if idx != -1:
                        active_layer.changeAttributeValue(feat.id(), idx, concat_geocode)

            if error_layer and error_layer.isValid() and ef and ef.isValid() and error_layer != active_layer:
                err_target_fields = [f for f in ("sf_ea_geocode", "ea_geocode", "geocode") if f in error_layer.fields().names()]
                for tf_name in err_target_fields:
                    idx = error_layer.fields().indexOf(tf_name)
                    if idx != -1:
                        error_layer.changeAttributeValue(ef.id(), idx, concat_geocode)

            payload = {"sf_ea_geocode": concat_geocode, "ea_geocode": concat_geocode}
            updated_values[f"row_{r}"] = payload
            if row_ukey:
                updated_values[row_ukey] = payload
                updated_values[row_ukey.lower()] = payload
                updated_values[f"sf_{row_ukey}"] = payload
                updated_values[f"sf_{row_ukey.lower()}"] = payload
            if row_main_fid is not None and str(row_main_fid).strip() not in ("", "NULL", "None"):
                updated_values[row_main_fid] = payload
                updated_values[f"fid_{row_main_fid}"] = payload
            if row_uuid:
                updated_values[row_uuid] = payload
                updated_values[row_uuid.lower()] = payload
                updated_values[f"uuid_{row_uuid.lower()}"] = payload
            if e_fid is not None and str(e_fid).strip() not in ("", "NULL", "None"):
                updated_values[f"err_{e_fid}"] = payload

            fixed_count += 1

    # Branch B: Headless / direct layer iteration fallback
    else:
        for feat in active_layer.getFeatures():
            if feedback and feedback.isCanceled():
                break

            f_id = feat.id()
            spatial_ids = _flatten_ids(f_id)
            feat_ids = set(spatial_ids)
            feat_uuid = ""

            if "sf_fid" in field_names:
                try:
                    sf_val = feat.attribute("sf_fid")
                    if sf_val is not None and sf_val != NULL:
                        if is_error_active:
                            spatial_ids = _flatten_ids(sf_val)
                        else:
                            spatial_ids.update(_flatten_ids(sf_val))
                        feat_ids.update(_flatten_ids(sf_val))
                except Exception:
                    pass

            for col in ("sf_map_uuid", "map_uuid", "uuid"):
                if col in field_names:
                    try:
                        val = feat.attribute(col)
                        if val is not None and val != NULL:
                            s_val = str(val).strip()
                            if s_val and s_val.lower() not in ("null", "none"):
                                feat_ids.update(_flatten_ids(s_val))
                                if not feat_uuid:
                                    feat_uuid = s_val
                    except Exception:
                        pass

            if is_error_active or not target_keys_set or (f_id is not None and f_id < 0):
                for col in ("fid", "df_fid"):
                    if col in field_names:
                        try:
                            val = feat.attribute(col)
                            if val is not None and val != NULL:
                                feat_ids.update(_flatten_ids(val))
                                if is_error_active or (f_id is not None and f_id < 0):
                                    spatial_ids.update(_flatten_ids(val))
                        except Exception:
                            pass

            cand_keys = {make_unique_feature_key(fid_val, feat_uuid) for fid_val in spatial_ids}
            if feat_uuid:
                cand_keys.add(make_unique_feature_key(None, feat_uuid))
            cand_keys.discard("")
            cand_keys_lower = {k.lower() for k in cand_keys}

            if is_targeted:
                if is_error_active and target_err_set:
                    matched = bool(_flatten_ids(f_id) & target_err_set)
                elif target_keys_set:
                    matched = bool(cand_keys & target_keys_set) or bool(cand_keys_lower & target_keys_lower)
                    if not matched and not feat_uuid and target_set:
                        matched = bool(spatial_ids & target_set)
                else:
                    matched = bool(target_set and (feat_ids & target_set))
                if not matched:
                    continue

            concat_geocode = compute_ea_geocode_field_calculator(feat, active_layer)
            if not concat_geocode:
                null_records.append({
                    "label": f"FID: {f_id}",
                    "missing_cols": _inspect_missing_ea_geocode_columns(feat, None, None),
                })
                continue

            for tf_name in target_fields:
                idx = active_layer.fields().indexOf(tf_name)
                if idx != -1:
                    active_layer.changeAttributeValue(f_id, idx, concat_geocode)

            payload = {"sf_ea_geocode": concat_geocode, "ea_geocode": concat_geocode}
            if is_error_active:
                updated_values[f"err_{f_id}"] = payload
            sf_keys = {make_unique_feature_key(fid_val, feat_uuid) for fid_val in spatial_ids} - {""}
            for uk in sf_keys:
                updated_values[uk] = payload
                updated_values[uk.lower()] = payload
                updated_values[f"sf_{uk}"] = payload
                updated_values[f"sf_{uk.lower()}"] = payload
            if feat_uuid:
                updated_values[f"uuid_{feat_uuid.lower()}"] = payload
            for k in feat_ids:
                updated_values[k] = payload
            for ck in cand_keys:
                updated_values[ck] = payload
                updated_values[ck.lower()] = payload

            fixed_count += 1

        # Also synchronize error_layer if active_layer is main_layer
        if error_layer and error_layer.isValid() and error_layer != active_layer:
            err_fields = error_layer.fields().names() if hasattr(error_layer.fields(), "names") else []
            err_target_fields = [f for f in ("sf_ea_geocode", "ea_geocode", "geocode") if f in err_fields]
            has_err_sf_fid = ("sf_fid" in err_fields or "fid" in err_fields)
            if err_target_fields:
                for ef in error_layer.getFeatures():
                    ef_uuid = ""
                    for col in ("sf_map_uuid", "map_uuid", "uuid", "df_map_uuid"):
                        if col in err_fields:
                            try:
                                val = ef.attribute(col)
                                if val is not None and val != NULL and str(val).strip():
                                    ef_uuid = str(val).strip()
                                    break
                            except Exception:
                                pass

                    matched_payload = None
                    if has_err_sf_fid:
                        sf_col_name = "sf_fid" if "sf_fid" in err_fields else "fid"
                        try:
                            ef_sf_val = ef.attribute(sf_col_name)
                        except Exception:
                            ef_sf_val = None
                        if ef_sf_val is not None and ef_sf_val != NULL:
                            for fid_c in _flatten_ids(ef_sf_val):
                                uk = make_unique_feature_key(fid_c, ef_uuid)
                                if uk and f"sf_{uk}" in updated_values:
                                    matched_payload = updated_values[f"sf_{uk}"]
                                    break
                                if uk and f"sf_{uk.lower()}" in updated_values:
                                    matched_payload = updated_values[f"sf_{uk.lower()}"]
                                    break
                    elif ef_uuid and f"uuid_{ef_uuid.lower()}" in updated_values:
                        matched_payload = updated_values[f"uuid_{ef_uuid.lower()}"]

                    if matched_payload:
                        gc = matched_payload["sf_ea_geocode"]
                        for etf in err_target_fields:
                            idx = error_layer.fields().indexOf(etf)
                            if idx != -1:
                                error_layer.changeAttributeValue(ef.id(), idx, gc)

    if feedback:
        feedback.pushInfo(f"Calculated and assigned EA geocode for {fixed_count} feature(s).")

    selected_count = len(rows_to_process or target_rows or target_fids or target_uuids or [])
    null_warning_msg = (
        _build_null_ea_geocode_message(null_records, selected_count=selected_count)
        if (null_records or fixed_count == 0)
        else ""
    )
    if fixed_count == 0:
        if dialog is None and QMessageBox is not None and kwargs.get("parent") is not None:
            try:
                QMessageBox.warning(kwargs["parent"], "Check all columns", null_warning_msg)
            except Exception:
                pass
        return {
            "success": True,
            "fixed_count": 0,
            "updated_values": {},
            "title": "Check all columns",
            "null_columns_warning": null_warning_msg,
            "message": null_warning_msg,
        }

    return {
        "success": True,
        "fixed_count": fixed_count,
        "updated_values": updated_values,
        "title": "Check all columns" if null_warning_msg else "Fix Applied",
        "null_columns_warning": null_warning_msg,
        "message": f"Updated EA geocode for {fixed_count} record(s).",
    }


def concatenate_ea_geocode(
    dialog: Any,
    *args,
    **kwargs,
) -> None:
    """
    Process handler for concatenating EA geocode on checked table rows.
    Processes the action directly regardless of validation check or file.
    """
    if len(args) >= 2 and hasattr(args[1], "rowCount"):
        layer, table = args[0], args[1]
    elif len(args) >= 3 and hasattr(args[2], "rowCount"):
        layer, table = args[1], args[2]
    else:
        layer = kwargs.get("layer")
        table = kwargs.get("table")

    action_id = "concatenate_ea_geocode"
    if hasattr(dialog, "_fix_selected_features"):
        dialog._fix_selected_features(action_id, layer, table)


def run_fix(
    main_layer: QgsVectorLayer,
    target_fids: Optional[List[Any]] = None,
    target_uuids: Optional[List[str]] = None,
    feedback: Optional[QgsProcessingFeedback] = None,
    target_keys: Optional[Any] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Execute automated fix for mv_2027_hp_4b_ea_geocode__missing."""
    return _run_fix_ea_geocode(
        main_layer,
        target_fids=target_fids,
        target_uuids=target_uuids,
        feedback=feedback,
        target_keys=target_keys,
        **kwargs,
    )
