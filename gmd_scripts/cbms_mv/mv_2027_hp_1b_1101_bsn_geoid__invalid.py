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
    QgsProviderRegistry,
    QgsDistanceArea,
    QgsPointXY,
)
from PyQt5.QtGui import QIcon
from .. import gmdhelpers


# TODO: Update TARGET_FIELDS and SUGGESTED_FIX as needed
TARGET_FIELDS = ["bsn_code", "o01_building_type"]
SUGGESTED_FIX = []


class mv_2027_hp_1b_1101_bsn_geoid__invalid(QgsProcessingAlgorithm):

    INPUT_DATA = "INPUT_DATA"
    INPUT_LAYER = "INPUT_LAYER"
    # BASE_LAYER = "BASE_LAYER"  # Uncomment if this check requires a .gpkg base layer
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "mv_2027_hp_1b_1101_bsn_geoid__invalid"

    def displayName(self) -> str:
        return "mv_2027_hp_1b_1101_bsn_geoid__invalid"

    def group(self) -> str:
        return "2027 CBMS"

    def groupId(self) -> str:
        return "cbms_mv"

    def shortHelpString(self) -> str:
        return (
            "List of Geotagged Points with \"None\" Building Type and Invalid BSN Series\n \n"
            "Building Type - None should be for homeless households only. Expected BSN is 60000-series.\n \n"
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

        # Uncomment if BASE_LAYER is needed:
        # self.addParameter(
        #     QgsProcessingParameterFile(
        #         self.BASE_LAYER,
        #         "BASE_LAYER (.gpkg file)",
        #         behavior=QgsProcessingParameterFile.File,
        #         extension="gpkg",
        #         optional=False,
        #     )
        # )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                "mv_2027_hp_1b_1101_bsn_geoid__invalid",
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
        # ref_bldg_point = gmdhelpers.load_base_layer(self, parameters, self.BASE_LAYER, context)

        filtered_layer = processing.run(
            "native:extractbyexpression",
            {
                "INPUT": json_data,
                "EXPRESSION": """
                    try(to_int("df_o01_building_type")) = 8 AND (
                        "df_bsn_code" IS NULL
                        OR trim(to_string("df_bsn_code")) = ''
                        OR try(to_int("df_bsn_code")) IS NULL
                        OR try(to_int("df_bsn_code")) < 60000
                        OR try(to_int("df_bsn_code")) > 69999
                    )
                """,
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        # TODO: Specify additional output columns in the list below if needed
        final_output = gmdhelpers.select_mv(
            filtered_layer,
            ["df_map_uuid", "df_bsn_code", "df_o01_building_type"],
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
