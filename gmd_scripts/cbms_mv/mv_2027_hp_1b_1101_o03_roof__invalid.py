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


TARGET_FIELDS = ["df_o01_building_type", "df_o03_roof", "df_o05_outer_walls"]
SUGGESTED_FIX = []


class mv_2027_hp_1b_1101_o03_roof__invalid(QgsProcessingAlgorithm):

    INPUT_DATA = "INPUT_DATA"
    INPUT_LAYER = "INPUT_LAYER"
    # BASE_LAYER = "BASE_LAYER"  # Uncomment if this check requires a .gpkg base layer
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "mv_2027_hp_1b_1101_o03_roof__invalid"

    def displayName(self) -> str:
        return "mv_2027_hp_1b_1101_o03_roof__invalid"

    def group(self) -> str:
        return "2027 CBMS"

    def groupId(self) -> str:
        return "cbms_mv"

    def shortHelpString(self) -> str:
        return (
            "List of Datafiles with Matching bsn_geoid and Inconsistent Construction Materials\n \n"
            "Construction Materials (Building type, Roof, Outer Walls) of households within the same building should be consistent.\n"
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
                "mv_2027_hp_1b_1101_o03_roof__invalid",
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
                    "df_map_uuid" IS NOT NULL
                    AND trim(to_string("df_map_uuid")) != ''
                    AND count_distinct(
                        coalesce(trim(to_string("df_o01_building_type")), '') || '|' ||
                        coalesce(trim(to_string("df_o03_roof")), '') || '|' ||
                        coalesce(trim(to_string("df_o05_outer_walls")), ''),
                        group_by:="df_map_uuid"
                    ) > 1
                """,
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        final_output = gmdhelpers.select_mv(
            filtered_layer,
            ["df_map_uuid","df_region_code","df_province_code","df_city_mun_code","df_barangay_code","df_ean", "df_bsn_code",  "df_o01_building_type", "df_o03_roof", "df_o05_outer_walls"],
            context=context,
            feedback=feedback,
        )

        sorted_features = gmdhelpers.arrange(
            list(final_output.getFeatures()),
            "df_map_uuid",
            ascending=True,
        )

        return gmdhelpers.export_features_to_sink(
            self,
            parameters,
            self.OUTPUT,
            context,
            final_output.fields(),
            final_output.wkbType(),
            final_output.sourceCrs(),
            sorted_features,
            feedback,
        )

    def createInstance(self):
        return self.__class__()
