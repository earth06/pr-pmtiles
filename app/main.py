from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent
ARCHIVE = APP_DIR.parent / "data" / "rain.pmtiles"
app = FastAPI(title="降水分布")


@app.api_route("/rain.pmtiles", methods=["GET", "HEAD"])
def rain_archive():
    if not ARCHIVE.is_file():
        raise HTTPException(404, "uv run python -m lib.precipitation で降水タイルを作成してください。")
    return FileResponse(ARCHIVE, media_type="application/octet-stream")


app.mount("/", StaticFiles(directory=APP_DIR / "static", html=True), name="viewer")
