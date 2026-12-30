"""Serve the React bundle and standalone policy viewer."""

from pathlib import Path

from fastapi.responses import FileResponse

UI = Path(__file__).resolve().parents[2] / "ui"


def attach(api):
    @api.get("/")
    def page():
        return FileResponse(UI / ("index.html" if (UI / "relay.js").exists() else "policies.html"))

    @api.get("/policies")
    def policies():
        return FileResponse(UI / "policies.html")

    @api.get("/relay.js")
    def bundle():
        return FileResponse(UI / "relay.js", media_type="text/javascript")

    @api.get("/style.css")
    def styles():
        return FileResponse(UI / "style.css", media_type="text/css")
