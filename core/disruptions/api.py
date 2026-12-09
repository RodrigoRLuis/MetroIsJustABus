"""HTTP handler for GET /api/v1/disruptions, which is public (FR-INF-08, FR-INF-09): validate the
query, call the service, map results and errors. Bodies follow contracts/openapi/core-v1.yaml."""

from typing import Any

from flask import Blueprint, current_app, jsonify

from core.database import connect
from core.disruptions.repository import DisruptionRepository
from core.disruptions.service import DisruptionService
from core.trips.api import RequestInvalid, database_url, optional, parse_uuid
from platform_common.runtime import error_response

blueprint = Blueprint("disruptions", __name__)


def service(connection: Any) -> DisruptionService:
    return DisruptionService(DisruptionRepository(connection), current_app.extensions["core.clock"])


@blueprint.get("/api/v1/disruptions")
def list_disruptions() -> Any:
    line_id = optional("line_id", parse_uuid)
    stop_id = optional("stop_id", parse_uuid)
    with connect(database_url()) as connection:
        items = service(connection).list_open(line_id, stop_id)
    return jsonify({"items": items})


@blueprint.errorhandler(RequestInvalid)
def request_invalid(error: RequestInvalid) -> Any:
    return error_response("VALIDATION_ERROR", str(error), 400)
