"""Public, data-free PWA assets. Mount independently on the Cloud gateway or desktop preview."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).with_name("web") / "mobile"
TYPES = {
    "": "text/html",
    "manifest.webmanifest": "application/manifest+json",
    "mobile.css": "text/css",
    "mobile.js": "application/javascript",
    "sw.js": "application/javascript",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
}
HEADERS = {
    "Cache-Control": "no-cache",
    "Content-Security-Policy": (
        "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'"
    ),
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
router = APIRouter(prefix="/mobile", include_in_schema=False)


@router.get("/")
async def index():
    return FileResponse(ROOT / "index.html", media_type=TYPES[""], headers=HEADERS)


@router.get("/{filename}")
async def asset(filename: str):
    if filename not in TYPES:
        raise HTTPException(404)
    return FileResponse(ROOT / filename, media_type=TYPES[filename], headers=HEADERS)
