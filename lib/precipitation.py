"""Build a time-atlas PMTiles archive from JMA analysis and 1–6 h forecast GRIB2."""

import argparse
from datetime import UTC, datetime
from io import BytesIO
from math import asinh, floor, pi, radians, tan
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

from .custom_colormap import JMA_RAIN_COLORS, get_jmalevels
from .jma_srf import JMA_SRF
from .jma_srfanal import JMA_SRFANAL

TILE_SIZE = 256
# A 256-pixel XYZ tile at z7 has a ground resolution of 1.00 km/px at 35°N.
MAX_ZOOM = 7
DATA = Path(__file__).resolve().parents[1] / "data"
SAMPLE = "Z__C_RJTD_20160822020000_SRF_GPV_Ggis1km_Prr60lv_"
LEVELS = get_jmalevels()
PALETTE = bytes(channel for rgb in ((0, 0, 0), *JMA_RAIN_COLORS) for channel in rgb)


def quantize(rain):
    """Index 0 is dry or missing. Positive values use palette entries 1–8."""
    classes = (rain > 0).astype(np.uint8)
    for threshold in LEVELS[1:]:
        classes += rain >= threshold
    return classes


def tile_ids(bounds):
    west, south, east, north = bounds
    for zoom in range(MAX_ZOOM + 1):
        count = 2**zoom
        x0, x1 = (floor((lon + 180) / 360 * count) for lon in (west, east))
        y0, y1 = (floor((1 - asinh(tan(radians(lat))) / pi) / 2 * count)
                  for lat in (north, south))
        yield from sorted((zxy_to_tileid(zoom, x, y), zoom, x, y)
                          for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))


def tile_png(frames, west, south, dx, dy, zoom, x, y):
    # Sample at Web Mercator pixel centers. Source rows run south to north.
    pixels = np.arange(TILE_SIZE) + 0.5
    world = TILE_SIZE * 2**zoom
    lon = (x * TILE_SIZE + pixels) / world * 360 - 180
    lat = np.degrees(np.arctan(np.sinh(pi * (1 - 2 * (y * TILE_SIZE + pixels) / world))))
    col = np.floor((lon - west) / dx).astype(int)
    row = np.floor((lat - south) / dy).astype(int)
    height, width = frames[0].shape
    valid_x = (col >= 0) & (col < width)
    valid_y = (row >= 0) & (row < height)
    src = np.ix_(row[valid_y], col[valid_x])
    dest = np.ix_(valid_y, valid_x)
    atlas = np.zeros((TILE_SIZE, len(frames), TILE_SIZE), dtype=np.uint8)
    for index, frame in enumerate(frames):
        atlas[:, index, :][dest] = frame[src]
    image = Image.fromarray(atlas.reshape(TILE_SIZE, -1))
    image.putpalette(PALETTE)
    buffer = BytesIO()
    image.save(buffer, format="PNG", bits=4, transparency=bytes([0] + [128] * len(LEVELS)))
    return buffer.getvalue()


def build_archive(analysis_path, forecast_path, output):
    analysis = JMA_SRFANAL.read_file(analysis_path)
    forecast = JMA_SRF.read_file(forecast_path)
    if not (np.array_equal(analysis.lat, forecast.lat) and np.array_equal(analysis.lon, forecast.lon)):
        raise ValueError("Analysis and forecast must use the same grid")
    base = datetime.fromisoformat(analysis.time)
    if base != forecast.time:
        raise ValueError("Analysis and forecast must have the same reference time")

    times = [base, *forecast.datetime]
    frames = [quantize(analysis.values), *(quantize(field) for field in forecast.values)]
    dx = (analysis.lon[-1] - analysis.lon[0]) / (analysis.nx - 1)
    dy = (analysis.lat[-1] - analysis.lat[0]) / (analysis.ny - 1)
    west, east = analysis.lon[0] - dx / 2, analysis.lon[-1] + dx / 2
    south, north = analysis.lat[0] - dy / 2, analysis.lat[-1] + dy / 2
    del analysis, forecast

    header = {
        "tile_type": TileType.PNG, "tile_compression": Compression.NONE,
        "min_lon_e7": round(west * 1e7), "min_lat_e7": round(south * 1e7),
        "max_lon_e7": round(east * 1e7), "max_lat_e7": round(north * 1e7),
    }
    metadata = {
        "tile_size": TILE_SIZE,
        "times": [t.replace(tzinfo=UTC).isoformat() for t in times],
        "levels": LEVELS, "colors": JMA_RAIN_COLORS,
    }
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "rain.pmtiles"
        with staged.open("wb") as stream:
            writer = Writer(stream)
            for tile_id, zoom, x, y in tile_ids((west, south, east, north)):
                writer.write_tile(tile_id, tile_png(frames, west, south, dx, dy, zoom, x, y))
            writer.finalize(header, metadata)
        staged.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=DATA / f"{SAMPLE}ANAL_grib2.bin")
    parser.add_argument("--forecast", type=Path, default=DATA / f"{SAMPLE}FH01-06_grib2.bin")
    parser.add_argument("--output", type=Path, default=DATA / "rain.pmtiles")
    args = parser.parse_args()
    build_archive(args.analysis, args.forecast, args.output)
    print(f"{args.output} ({args.output.stat().st_size:,} bytes)")
