"""
Target Field Resolution for 2027 CBMS Form 2 Map Validation.

Resolves target fields defined directly in algorithm scripts (via TARGET_FIELDS)
against actual layer attribute columns for UI highlighting, focus chips,
auto-scrolling, and Review Dock guidance.
"""
from typing import Any, Dict, List, Optional, Tuple
import re

# Optional dictionary for legacy / external overrides if needed
CBMS_MV_RULE_TARGET_FIELDS: Dict[str, List[str]] = {}

# Canonical Fix Actions Registry for 2027 CBMS Map Validation
# Standardized icon indicator by target dataset:
#   - fix_map.svg           : applies primarily to GeoJSON map layer
#   - fix_data.svg          : applies primarily to CSV datafile
#   - fix_both.svg          : applies to GeoJSON or CSV depending on chosen column
#   - fix_delete.svg        : exception — soft-delete / deduplicate actions
#   - fix_justification.svg : exception — justification note action
CBMS_MV_FIX_ACTIONS: Dict[str, Dict[str, Any]] = {
    "concatenate_ea_geocode": {
        "label": "Concatenate the ea_geocode",
        "icon": "fix_map.svg",
        "aliases": ["concat_ea_geocode", "ea_geocode"],
    },
    "concatenate_bsn_geoid": {
        "label": "Concatenate the bsn_geoid",
        "icon": "fix_map.svg",
        "aliases": ["concat_bsn_geoid", "bsn_geoid"],
    },
    "generate_point_geometry": {
        "label": "Generate point geometry",
        "icon": "fix_map.svg",
        "aliases": ["generate_point", "point_geometry", "create_point_geometry"],
    },
    "deduplicate_features": {
        "label": "Deduplicate features",
        "icon": "fix_delete.svg",
        "aliases": ["deduplicate", "dedup_features"],
    },
    "copy_geometry_to_coordinates": {
        "label": "Copy geometry to coordinate fields",
        "icon": "fix_map.svg",
        "aliases": ["copy_geometry", "copy_geom_to_coords", "geometry_to_coordinates"],
    },
    "update_datafiles_coordinates": {
        "label": "Update datafile's coordinates",
        "icon": "fix_data.svg",
        "aliases": ["update_datafile_coordinates", "update_coordinates", "datafile_coordinates"],
    },
    "update_point_geometry": {
        "label": "Update point geometry using sf_longitude and sf_latitude",
        "icon": "fix_map.svg",
        "aliases": [
            "update_point_geometry_using_sf_longitude_and_sf_latitude",
            "update_geometry_using_sf_longitude_and_sf_latitude",
            "update_coordinates_using_sf_longitude_and_sf_latitude",
        ],
    },
    "delete_selected_features": {
        "label": "Delete Selected Feature(s)",
        "icon": "fix_delete.svg",
        "aliases": ["delete_features", "delete_selected", "soft_delete"],
    },
    "update_values_by_expression": {
        "label": "Update Values by Expression",
        "icon": "fix_both.svg",
        "aliases": [
            "update_by_expression",
            "expression_update",
            "calculate_by_expression",
        ],
    },
    "add_justification": {
        "label": "Add Justification",
        "icon": "fix_justification.svg",
        "aliases": ["justify", "justify_features", "justify_cluster"],
    },
}


def normalize_fix_action_id(raw_id: str) -> Optional[str]:
    """Normalize a raw action identifier or alias into a canonical CBMS_MV_FIX_ACTIONS key."""
    if not raw_id:
        return None
    clean = str(raw_id).strip().lower()
    if clean in CBMS_MV_FIX_ACTIONS:
        return clean
    for canonical_id, meta in CBMS_MV_FIX_ACTIONS.items():
        if clean == str(meta.get("label", "")).strip().lower():
            return canonical_id
        for alias in meta.get("aliases", []):
            if clean == str(alias).strip().lower():
                return canonical_id
    return None


def resolve_suggested_fixes(custom_suggested_fixes: Optional[List[str]] = None) -> List[str]:
    """
    Resolve and deduplicate a list of suggested fix action IDs (from SUGGESTED_FIX in scripts)
    into canonical action IDs while preserving script-defined priority order.
    """
    if not custom_suggested_fixes:
        return []
    resolved: List[str] = []
    for raw in custom_suggested_fixes:
        norm = normalize_fix_action_id(raw)
        if norm and norm not in resolved:
            resolved.append(norm)
    return resolved

# Canonical category metadata for 2027 CBMS Form 2 Map Validation checks
CBMS_MV_CATEGORIES: Dict[str, Dict[str, str]] = {
    "missing": {
        "label": "Missing / Blank",
        "desc": "NA or blank values that require field or questionnaire verification",
        "icon": "mIconWarning.svg",
    },
    "invalid": {
        "label": "Invalid Values",
        "desc": "Values not in allowable domain set or outside numeric bounds",
        "icon": "mIconCritical.svg",
    },
    "duplicate": {
        "label": "Duplicate Records",
        "desc": "Duplicate records, building coordinates, or unique identifiers",
        "icon": "mActionEditCopy.svg",
    },
    "for_recoding": {
        "label": "For Recoding",
        "desc": "Text responses in 'others, specify' matching recodable category codes",
        "icon": "mActionCalculateField.svg",
    },
    "for_checking": {
        "label": "For Checking",
        "desc": "Borderline cases for potential recoding or manual confirmation",
        "icon": "mActionFilter.svg",
    },
    "unexpected": {
        "label": "Unexpected / Skipping",
        "desc": "Routing logic skips and Priority D inconsistencies",
        "icon": "mActionHelpContents.svg",
    },
    "outlier": {
        "label": "Outliers",
        "desc": "Statistically extreme or unusual figures",
        "icon": "mActionHighlightFeature.svg",
    },
    "mismatch": {
        "label": "Mismatches",
        "desc": "Inconsistent cross-references between datasets or geometry layers",
        "icon": "mActionOptions.svg",
    },
    "other": {
        "label": "Other Checks",
        "desc": "General validation and integrity checks",
        "icon": "mActionOptions.svg",
    },
}


def get_rule_category(val_id: str) -> str:
    """
    Extract the error category key from a validation rule ID.
    Follows the suffix convention: mv_...__<check_type> (e.g., '__missing' -> 'missing'),
    with fallback for single-underscore suffixes (e.g., '_invalid' -> 'invalid').
    """
    if "__" in val_id:
        suffix = val_id.split("__")[-1].strip().lower()
        if suffix in CBMS_MV_CATEGORIES:
            return suffix
        return suffix
    clean_id = val_id.strip().lower()
    for cat_key in CBMS_MV_CATEGORIES:
        if clean_id.endswith(f"_{cat_key}"):
            return cat_key
    return "other"


def get_category_info(category_key: str) -> Dict[str, str]:
    """Return dictionary with label, desc, and native QGIS icon for a category key."""
    clean_k = str(category_key).strip().lower()
    if clean_k in CBMS_MV_CATEGORIES:
        return CBMS_MV_CATEGORIES[clean_k]
    return {
        "label": clean_k.replace("_", " ").title(),
        "desc": f"Validation checks for {clean_k.replace('_', ' ')}",
        "icon": "mActionOptions.svg",
    }


def resolve_target_columns(
    val_id: str,
    available_fields: List[str],
    custom_target_fields: Optional[List[str]] = None,
) -> List[str]:
    """
    Resolve matching column names from available_fields for a given val_id.
    Matches exact names, stripped sf_/df_/ref_ prefixes, or regex patterns.
    Preserves available_fields order.
    """
    targets = custom_target_fields or CBMS_MV_RULE_TARGET_FIELDS.get(val_id)
    if not targets:
        # Fallback: extract target field from rule ID: mv_2027_hp_<section>[_<code>]_<field>__<type>
        match = re.search(r"mv_\d+_[a-z0-9]+_[a-z0-9]+_(?:\d+_)?(?P<field>.+?)__[a-z0-9]+", val_id)
        if match:
            extracted = match.group("field")
            targets = [extracted]
        else:
            return []

    # Build normalized set of target tokens (both with and without prefixes)
    normalized_targets = set()
    for t in targets:
        t_clean = t.strip().lower()
        normalized_targets.add(t_clean)
        for prefix in ("sf_", "df_", "ref_", "dup_sf_", "dup_"):
            if t_clean.startswith(prefix):
                normalized_targets.add(t_clean[len(prefix):])

    matched = []
    for f in available_fields:
        f_lower = f.lower()
        if f_lower in normalized_targets:
            matched.append(f)
            continue
        for prefix in ("sf_", "df_", "ref_", "dup_sf_", "dup_"):
            if f_lower.startswith(prefix) and f_lower[len(prefix):] in normalized_targets:
                matched.append(f)
                break

    return matched


# Explicit 8-phase dependency order to minimize error loops:
#   Phase 1: Cleanup & Deduplication
#   Phase 2: Missing Links & Geometries
#   Phase 3: Atomic Geographic Codes
#   Phase 4: Composite Geocodes & BSN GEOID
#   Phase 5: Geometry Position & Placement
#   Phase 6: Sync GeoJSON Coordinates
#   Phase 7: Cross-Dataset Sync (GeoJSON <-> Form 2 CSV)
#   Phase 8: Reference Layer Final Audit
_WORKFLOW_RULE_ORDER: Dict[str, Tuple[int, str]] = {
    # Phase 1: Cleanup & Deduplication
    "mv_2027_hp_4c_1101_remarks__invalid": (10, "Phase 1: Cleanup & Deduplication"),
    "mv_2027_hp_4a_1101_map_uuid__duplicate": (20, "Phase 1: Cleanup & Deduplication"),
    "mv_2027_hp_4b_1101_longitude__duplicate": (30, "Phase 1: Cleanup & Deduplication"),
    # Phase 2: Missing Links & Geometries
    "mv_2027_hp_1a_1101_map_uuid__missing": (40, "Phase 2: Missing Links & Geometries"),
    "mv_2027_hp_4a_1101_map_uuid__missing": (50, "Phase 2: Missing Links & Geometries"),
    "mv_2027_hp_4b_1101_geom__missing": (60, "Phase 2: Missing Links & Geometries"),
    # Phase 3: Atomic Geographic Codes
    "mv_2027_hp_4c_1101_region_code_invalid": (70, "Phase 3: Atomic Geographic Codes"),
    "mv_2027_hp_4c_1101_province_code_invalid": (80, "Phase 3: Atomic Geographic Codes"),
    "mv_2027_hp_4c_1101_city_mun_code_invalid": (90, "Phase 3: Atomic Geographic Codes"),
    "mv_2027_hp_4c_1101_barangay_code_invalid": (100, "Phase 3: Atomic Geographic Codes"),
    "mv_2027_hp_4c_1101_ean_code_invalid": (110, "Phase 3: Atomic Geographic Codes"),
    "mv_2027_hp_4c_1101_bsn_code_invalid": (120, "Phase 3: Atomic Geographic Codes"),
    # Phase 4: Composite Geocodes & BSN GEOID
    "mv_2027_hp_4c_1101_geocode__missing": (130, "Phase 4: Composite Geocodes & BSN GEOID"),
    "mv_2027_hp_4b_1101_bsn_geoid__invalid": (140, "Phase 4: Composite Geocodes & BSN GEOID"),
    # Phase 5: Geometry Position & Placement
    "mv_2027_hp_4a_1101_longitude__invalid": (150, "Phase 5: Geometry Position & Placement"),
    "mv_2027_hp_4a_geom__invalid": (160, "Phase 5: Geometry Position & Placement"),
    "mv_2027_hp_4a_ea_geocode__invalid": (170, "Phase 5: Geometry Position & Placement"),
    "mv_2027_hp_4c_1101_geom_invalid": (180, "Phase 5: Geometry Position & Placement"),
    # Phase 6: Sync GeoJSON Coordinates
    "mv_2027_hp_4b_1101_longitude__missing": (190, "Phase 6: Sync GeoJSON Coordinates"),
    "mv_2027_hp_4b_1101_geom__invalid": (200, "Phase 6: Sync GeoJSON Coordinates"),
    "mv_2027_hp_4b_1101_longitude__invalid": (210, "Phase 6: Sync GeoJSON Coordinates"),
    # Phase 7: Cross-Dataset Sync (GeoJSON <-> Form 2 CSV)
    "mv_2027_hp_1a_1101_map_uuid__invalid": (220, "Phase 7: Cross-Dataset Sync"),
    "mv_2027_hp_1b_1101_longitude__invalid": (230, "Phase 7: Cross-Dataset Sync"),
    "mv_2027_hp_1b_1101_bsn_geoid__invalid": (232, "Phase 7: Cross-Dataset Sync"),
    "mv_2027_hp_1b_1101_o01_building_type__invalid": (234, "Phase 7: Cross-Dataset Sync"),
    "mv_2027_hp_1b_1101_o03_roof__invalid": (236, "Phase 7: Cross-Dataset Sync"),
    # Phase 8: Reference Layer Final Audit
    "mv_2027_hp_4a_map_uuid__invalid": (250, "Phase 8: Reference Layer Audit"),
    "mv_2027_hp_4a_bsn_geoid__invalid": (260, "Phase 8: Reference Layer Audit"),
}


def get_rule_workflow_info(
    val_id: str,
    flags: int = 0,
    status: str = "",
    custom_order: Optional[List[str]] = None,
) -> Tuple[int, str]:
    """
    Return (sort_rank, phase_label) for a map validation rule.
    Uses `custom_order` (user-defined list of rule IDs) when provided; otherwise
    follows the built-in 8-phase dependency resolution pipeline:
      Phase 1: Cleanup & Deduplication
      Phase 2: Missing Links & Geometries
      Phase 3: Atomic Geographic Codes
      Phase 4: Composite Geocodes & BSN GEOID
      Phase 5: Geometry Position & Placement
      Phase 6: Sync GeoJSON Coordinates
      Phase 7: Cross-Dataset Sync (GeoJSON <-> Form 2 CSV)
      Phase 8: Reference Layer Final Audit

    Strict Flagged-First sorting:
      1. All flagged rules appear at the top.
      2. Execution errors (if any) follow flagged rules.
      3. Clean checks (flags == 0) are placed at the bottom.
    """
    clean_id = str(val_id).strip().lower()

    custom_lookup: Dict[str, int] = {}
    if custom_order:
        for idx, cid in enumerate(custom_order):
            c_clean = str(cid).strip().lower()
            if c_clean and c_clean not in custom_lookup:
                custom_lookup[c_clean] = idx + 1

    if clean_id in custom_lookup:
        pos = custom_lookup[clean_id]
        order_idx = pos
        phase_label = f"Custom Order (#{pos})"
    else:
        custom_offset = len(custom_lookup) + 10 if custom_lookup else 0
        if clean_id in _WORKFLOW_RULE_ORDER:
            order_idx, phase_label = _WORKFLOW_RULE_ORDER[clean_id]
        elif "remarks" in clean_id or "duplicate" in clean_id or "deduplicate" in clean_id:
            order_idx, phase_label = 35, "Phase 1: Cleanup & Deduplication"
        elif "missing" in clean_id and ("map_uuid" in clean_id or "geom" in clean_id):
            order_idx, phase_label = 65, "Phase 2: Missing Links & Geometries"
        elif any(k in clean_id for k in ("region_code", "province_code", "city_mun_code", "barangay_code", "ean_code", "bsn_code")):
            order_idx, phase_label = 125, "Phase 3: Atomic Geographic Codes"
        elif any(k in clean_id for k in ("ea_geocode", "bsn_geoid", "geocode")):
            order_idx, phase_label = 145, "Phase 4: Composite Geocodes & BSN GEOID"
        elif "geom" in clean_id:
            order_idx, phase_label = 185, "Phase 5: Geometry Position & Placement"
        elif any(k in clean_id for k in ("longitude", "latitude", "coord")):
            order_idx, phase_label = 215, "Phase 6: Sync GeoJSON Coordinates"
        else:
            order_idx, phase_label = 290, "Phase 9: Other Checks"
        order_idx += custom_offset

    is_error = str(status).strip().lower().startswith(("error", "failed"))
    if flags > 0:
        clean_offset = 0
    elif is_error:
        clean_offset = 5_000_000
    else:
        clean_offset = 10_000_000

    flag_penalty = max(0, 9999 - min(int(flags), 9999))
    sort_rank = clean_offset + (order_idx * 10_000) + flag_penalty

    return sort_rank, phase_label
