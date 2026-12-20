from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from app.config import ROOT

router = APIRouter()
FRONTEND = ROOT / "frontend" / "index.html"


@router.get("/", response_class=FileResponse)
def home() -> FileResponse:
    return FileResponse(FRONTEND, media_type="text/html")


@router.get("/favicon.ico", include_in_schema=False, status_code=204)
def favicon() -> Response:
    return Response(status_code=204)
