import os
import json
import processing
from typing import Any, Optional, Dict, List

from PyQt5.QtCore import QVariant
from qgis.core import (
    NULL,
    QgsField,
    QgsFields,
    QgsFeature,
    QgsFeatureSink,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFile,
    QgsVectorLayer,
    QgsGeometry,
    QgsWkbTypes,
    QgsCoordinateReferenceSystem,
)
from PyQt5.QtGui import QIcon
try:
    from .. import gmdhelpers
except (ImportError, ValueError):
    try:
        from gmd_scripts import gmdhelpers
    except ImportError:
        import gmdhelpers


TARGET_FIELDS = ["sf_longitude", "sf_latitude"]
SUGGESTED_FIX = ["copy_geometry_to_coordinates", "delete_selected_features"]

class mv_2027_hp_4a_1101_longitude__invalid(QgsProcessingAlgorithm):

    INPUT_DATA = "INPUT_DATA"
    INPUT_LAYER = "INPUT_LAYER"
    BASE_LAYER = "BASE_LAYER"
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "mv_2027_hp_4a_1101_longitude__invalid"

    def displayName(self) -> str:
        return "mv_2027_hp_4a_1101_longitude__invalid"

    def group(self) -> str:
        return "2027 CBMS"

    def groupId(self) -> str:
        return "cbms_mv"

    def shortHelpString(self) -> str:
        return (
            "List of geotagged points with coordinates outside the bounds of the Philippines\n \n"
            "The coordinates of the geotagged points must be within the upper and lower limits of the Philippines' boundaries.\n"
        )

    def initAlgorithm(self, config: Optional[Dict[str, Any]] = None):

        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_DATA,
                "INPUT_DATA (.csv file)",
                behavior=QgsProcessingParameterFile.File,
                extension="csv",
                optional=False,
            )
        )

        self.addParameter(
            QgsProcessingParameterFile(
                self.INPUT_LAYER,
                "INPUT_LAYER (.geojson file)",
                behavior=QgsProcessingParameterFile.File,
                extension="geojson",
                optional=False,
            )
        )

        self.addParameter(
            QgsProcessingParameterFile(
                self.BASE_LAYER,
                "BASE_LAYER (.gpkg file)",
                behavior=QgsProcessingParameterFile.File,
                extension="gpkg",
                optional=False,
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                "mv_2027_hp_4a_1101_longitude__invalid",
                QgsProcessing.TypeVectorAnyGeometry,
            )
        )

    def processAlgorithm(
        self,
        parameters: Dict[str, Any],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> Dict[str, Any]:

        geojson_data = gmdhelpers.load_cbms_geojson(self, parameters, self.INPUT_LAYER, context)
        json_data = gmdhelpers.load_cbms_csv(self, parameters, self.INPUT_DATA, context, feedback)
        ref_bldg_point = gmdhelpers.load_base_layer(self, parameters, self.BASE_LAYER, context)

        filter_expr = (
            '("sf_longitude" IS NOT NULL AND (to_real("sf_longitude") < 110.0 OR to_real("sf_longitude") > 129.18)) OR '
            '("sf_latitude" IS NOT NULL AND (to_real("sf_latitude") < 4.0 OR to_real("sf_latitude") > 22.4))'
        )

        extracted_layer = processing.run(
            "native:extractbyexpression",
            {
                "INPUT": geojson_data,
                "EXPRESSION": filter_expr,
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        joined_layer = processing.run(
            "native:joinattributestable",
            {
                "INPUT": extracted_layer,
                "FIELD": "sf_map_uuid",
                "INPUT_2": json_data,
                "FIELD_2": "df_map_uuid",
                "FIELDS_TO_COPY": ["df_map_uuid", "df_x_current", "df_y_current"],
                "METHOD": 1,
                "DISCARD_NONMATCHING": False,
                "PREFIX": "",
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]


        joined_ref_layer = processing.run(
            "native:joinattributestable",
            {
                "INPUT": joined_layer,
                "FIELD": "sf_map_uuid",
                "INPUT_2": ref_bldg_point,
                "FIELD_2": "ref_map_uuid",
                "FIELDS_TO_COPY": ["ref_map_uuid", "ref_longitude", "ref_latitude"],
                "METHOD": 1,
                "DISCARD_NONMATCHING": False,
                "PREFIX": "",
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]
        
        final_output = gmdhelpers.select_mv(
            joined_ref_layer,
            ["sf_longitude", "sf_latitude", "df_x_current", "df_y_current","ref_longitude", "ref_latitude"],
            context=context,
            feedback=feedback,
        )

        return gmdhelpers.export_features_to_sink(
            self,
            parameters,
            self.OUTPUT,
            context,
            final_output.fields(),
            final_output.wkbType(),
            final_output.sourceCrs(),
            final_output.getFeatures(),
            feedback,
        )

    def createInstance(self):
        return self.__class__()
