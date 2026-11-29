"""Convert an MSM surface wind forecast into a time-chunked Zarr v3 array."""

import argparse
import errno
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import xarray as xr
import zarr
from zarr.codecs import BytesCodec, GzipCodec

DATA = Path(__file__).resolve().parents[1] / "data"
FILL = -32768
SCALE = 0.01


def pack_wind(values):
    """Quantize wind components, reserving one integer for missing data.

    Args:
        values: Array of wind components in m/s, with NaN for missing data.

    Returns:
        Little-endian signed 16-bit array.
    """
    valid = ~np.isnan(values)
    rounded = np.rint(values[valid].astype(np.float64) / SCALE)
    if not np.all((rounded > FILL) & (rounded <= 32767)):
        raise ValueError("Wind component outside int16 packing range")
    packed = np.full(values.shape, FILL, dtype="<i2")
    packed[valid] = rounded
    return packed


def grid_axis(coord, units):
    """Read a regular coordinate axis.

    Args:
        coord: One-dimensional xarray coordinate.
        units: Expected angular units.

    Returns:
        First grid center and signed spacing, in degrees.
    """
    values = coord.values
    if coord.attrs.get("units") != units or coord.dims != (coord.name,) or values.size < 2:
        raise ValueError(f"Invalid coordinate: {coord.name}")
    steps = np.diff(values)
    if not np.isfinite(values).all() or steps[0] == 0 or not np.allclose(steps, steps[0]):
        raise ValueError(f"Expected regular grid: {coord.name}")
    return float(values[0]), float(steps[0])


def build_wind(source, output):
    """Write a complete wind store and atomically publish it via a symlink.

    Args:
        source: Path to the NetCDF containing u2m and v2m in m/s.
        output: Path of the public Zarr array.
    """
    output = Path(output)
    versions = output.parent / f".{output.name}-versions"
    versions.mkdir(parents=True, exist_ok=True)
    with xr.open_dataset(source, engine="netcdf4") as ds, TemporaryDirectory(dir=versions) as tmp:
        for key in ("u2m", "v2m"):
            if ds[key].dims != ("time", "lat", "lon") or ds[key].attrs.get("units") != "m/s":
                raise ValueError(f"Expected {key}(time, lat, lon) in m/s")
        west, dx = grid_axis(ds.lon, "degrees_east")
        north, dy = grid_axis(ds.lat, "degrees_north")
        times = ds.time.values
        if (not np.issubdtype(times.dtype, np.datetime64) or times.ndim != 1
                or not len(times) or np.isnat(times).any() or not (times[1:] > times[:-1]).all()):
            raise ValueError("Expected increasing UTC forecast times")
        attrs = {
            "times": [str(np.datetime_as_string(t, unit="s", timezone="UTC")) for t in times],
            "origin": [west, north], "spacing": [dx, dy], "components": ["u", "v"],
            "units": "m/s", "scale_factor": SCALE,
        }
        staged = Path(tmp) / "array"
        shape = (*ds.u2m.shape, 2)
        array = zarr.create_array(
            str(staged), zarr_format=3, shape=shape, chunks=(1, *shape[1:]),
            dtype="<i2", fill_value=FILL, attributes=attrs,
            dimension_names=("time", "lat", "lon", "component"),
            serializer=BytesCodec(endian="little"), compressors=[GzipCodec(level=1)],
            config={"write_empty_chunks": True},
        )
        digest = hashlib.sha256((staged / "zarr.json").read_bytes())
        for step in range(len(times)):
            field = np.stack([ds[key].isel(time=step).values for key in ("u2m", "v2m")], axis=-1)
            packed = pack_wind(field)
            array[step] = packed
            digest.update(packed)
        generation = digest.hexdigest()
        array.attrs["generation"] = generation
        destination = versions / generation
        try:
            staged.rename(destination)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY) or not destination.is_dir():
                raise
        # Old clients can finish fetching chunks from the generation they opened.
        link = Path(tmp) / "current"
        link.symlink_to(Path(versions.name) / generation, target_is_directory=True)
        link.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DATA / "msm_surf_201608220000Z.nc")
    parser.add_argument("--output", type=Path, default=DATA / "wind.zarr")
    args = parser.parse_args()
    build_wind(args.input, args.output)
    print(args.output)
