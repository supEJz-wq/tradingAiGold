from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def mount_frontend(app: FastAPI, dist_dir: Path) -> bool:
    """Serve the built React frontend from FastAPI for the personal release.

    Returns ``True`` when a production build was found and mounted, ``False``
    when ``frontend/dist`` has not been built yet (development mode).
    """
    dist_dir = dist_dir.resolve()
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        return False

    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (dist_dir / full_path).resolve()
        if full_path and candidate.is_file() and dist_dir in candidate.parents:
            return FileResponse(candidate)
        # Client-side routing: unknown non-API paths render the SPA shell.
        return FileResponse(index_file)

    return True
