import math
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
from .. import gmdhelpers


TARGET_FIELDS = ["sf_longitude", "sf_latitude", "CLUSTER_ID", "CLUSTER_SIZE", "sf_remarks"]
SUGGESTED_FIX = ["move_point_on_canvas", "copy_geometry_to_coordinates", "add_justification"]


class mv_2027_hp_4c_1101_geom_invalid(QgsProcessingAlgorithm):

    INPUT_DATA = "INPUT_DATA"
    INPUT_LAYER = "INPUT_LAYER"
    BASE_LAYER = "BASE_LAYER"
    OUTPUT = "OUTPUT"

    def name(self) -> str:
        return "mv_2027_hp_4c_1101_geom_invalid"

    def displayName(self) -> str:
        return "mv_2027_hp_4c_1101_geom_invalid"

    def group(self) -> str:
        return "2027 CBMS"

    def groupId(self) -> str:
        return "cbms_mv"

    def shortHelpString(self) -> str:
        return (
            "List of geotagged points clustered within 5 meters (at least 3 points)\n \n"
            "Geotagged building points should not form clusters of 3 or more points within 5 meters of each other.\n"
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
                "mv_2027_hp_4c_1101_geom_invalid",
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

        # Compensate for Web Mercator (EPSG:3857) latitude scale factor: k = 1 / cos(lat)
        # Uses the layer's center latitude (fallback: 12.8797° N, geographic center of the Philippines)
        extent = geojson_data.extent()
        if extent and not extent.isEmpty() and -85.0 < extent.center().y() < 85.0:
            center_lat = extent.center().y()
        else:
            center_lat = 12.8797
        eps_3857 = 5.0 / math.cos(math.radians(center_lat))

        if feedback:
            feedback.pushInfo(
                f"Using EPSG:3857 DBSCAN threshold EPS = {eps_3857:.3f} m "
                f"(5.0 m ground distance compensated for lat {center_lat:.4f}°)."
            )

        reprojected_layer = processing.run(
            "native:reprojectlayer",
            {
                "INPUT": geojson_data,
                "TARGET_CRS": QgsCoordinateReferenceSystem("EPSG:3857"),
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        clustered_layer = processing.run(
            "native:dbscanclustering",
            {
                "INPUT": reprojected_layer,
                "MIN_SIZE": 3,
                "EPS": eps_3857,
                "DBSCAN*": False,
                "FIELD_NAME": "CLUSTER_ID",
                "SIZE_FIELD_NAME": "CLUSTER_SIZE",
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        filtered_layer = processing.run(
            "native:extractbyexpression",
            {
                "INPUT": clustered_layer,
                "EXPRESSION": '"CLUSTER_ID" IS NOT NULL',
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        filtered_layer = gmdhelpers.exclude_justified(
            filtered_layer,
            self.name(),
            context=context,
            feedback=feedback,
        )

        final_output_reprojected = processing.run(
            "native:reprojectlayer",
            {
                "INPUT": filtered_layer,
                "TARGET_CRS": geojson_data.sourceCrs(),
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
        )["OUTPUT"]

        final_output = gmdhelpers.select_mv(
            final_output_reprojected,
            ["CLUSTER_ID", "CLUSTER_SIZE"],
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
