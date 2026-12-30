"""Export the gateway's tool schemas as importable Microsoft and Salesforce contracts."""

import json
from urllib.parse import urlsplit

from fastapi.openapi.utils import get_openapi

from .tool_routes import microsoft, salesforce
from .connector_keys import Platform


def connector_spec(platform, url):
    endpoint = urlsplit(url)
    if (
        endpoint.scheme != "https" or not endpoint.hostname
        or endpoint.username or endpoint.password or endpoint.path not in ("", "/")
        or endpoint.query or endpoint.fragment
    ):
        raise ValueError("Use the gateway's HTTPS origin, for example https://agents.example.com.")

    router = microsoft if platform is Platform.MICROSOFT else salesforce
    spec = get_openapi(
        title=f"Relay {platform.title()} Tools", version="1.0.0",
        openapi_version="3.0.3", routes=router.routes,
    )
    schemas = spec["components"]["schemas"]
    for name in ("HTTPValidationError", "ValidationError"):
        schemas.pop(name, None)
    schemas["Error"] = {"type": "object", "properties": {"detail": {"type": "string"}}}
    for operations in spec["paths"].values():
        for operation in operations.values():
            operation["responses"].pop("422", None)
            statuses = {"401": "Connector key expired or invalid", "403": "Account verification required",
                        "503": "Commerce unavailable"}
            if operation["operationId"] == "PreviewRelayCart":
                statuses["409"] = "Cart is unavailable or ineligible"
            if operation["operationId"] == "InvestigateRelayOrder":
                statuses["404"] = "Order not found on verified account"
            for status, description in statuses.items():
                operation["responses"][status] = {
                    "description": description,
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
                }

    if platform is Platform.SALESFORCE:
        spec["servers"] = [{"url": f"https://{endpoint.netloc}"}]
        # Salesforce supplies the header through its Named Credential.
        spec["components"].pop("securitySchemes", None)
        for operations in spec["paths"].values():
            for operation in operations.values():
                operation.pop("security", None)
        return spec

    # Power Platform custom connectors import Swagger 2.0 rather than OpenAPI 3.
    for operations in spec["paths"].values():
        for operation in operations.values():
            operation["x-ms-summary"] = operation["summary"]
            if body := operation.pop("requestBody", None):
                operation["parameters"] = [{
                    "name": "body", "in": "body", "required": body["required"],
                    "schema": body["content"]["application/json"]["schema"],
                }]
            for response in operation["responses"].values():
                response["schema"] = response.pop("content")["application/json"]["schema"]
    swagger = {
        "swagger": "2.0",
        "info": spec["info"],
        "host": endpoint.netloc,
        "basePath": "/",
        "schemes": ["https"],
        "consumes": ["application/json"],
        "produces": ["application/json"],
        "securityDefinitions": spec["components"]["securitySchemes"],
        "paths": spec["paths"],
        "definitions": schemas,
    }
    return json.loads(json.dumps(swagger).replace("#/components/schemas/", "#/definitions/"))
