from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
ARCHIVE = APP_DIR.parent / "data" / "rain.pmtiles"
WIND = ARCHIVE.parent / "wind.zarr"
app = FastAPI(title="降水分布と地上風")


@app.api_route("/rain.pmtiles", methods=["GET", "HEAD"])
def rain_archive():
    if not ARCHIVE.is_file():
        raise HTTPException(404, "uv run python -m lib.precipitation で降水タイルを作成してください。")
    return FileResponse(ARCHIVE, media_type="application/octet-stream")


@app.api_route("/wind.zarr/zarr.json", methods=["GET", "HEAD"])
def wind_metadata():
    path = WIND.resolve() / "zarr.json"
    if not path.is_file():
        raise HTTPException(404, "uv run python -m lib.wind で風データを作成してください。")
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


@app.api_route("/wind.zarr/c/{step}/0/0/0", methods=["GET", "HEAD"])
def wind_chunk(step: int, version: str | None = Query(None, pattern=r"^[a-f0-9]{64}$")):
    store = WIND.parent / f".{WIND.name}-versions" / version if version else WIND.resolve()
    path = store / "c" / str(step) / "0/0/0"
    if not path.is_file():
        raise HTTPException(404, "この時刻の風データがありません。")
    cache = "public, max-age=31536000, immutable" if version else "no-cache"
    return FileResponse(path, media_type="application/octet-stream", headers={"Cache-Control": cache})


app.mount("/", StaticFiles(directory=APP_DIR / "static", html=True), name="viewer")
