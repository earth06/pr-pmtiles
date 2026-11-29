import gzip
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import xarray as xr

from lib.wind import FILL, build_wind, pack_wind


class WindTest(unittest.TestCase):
    def test_pack_wind_reserves_missing_and_rejects_overflow(self):
        data = np.array([np.nan, -1.234, 0, 327.67, -327.67])
        np.testing.assert_array_equal(pack_wind(data), [FILL, -123, 0, 32767, -32767])
        for invalid in [327.68, -327.68, np.inf]:
            with self.assertRaises(ValueError):
                pack_wind(np.array([invalid]))

    def test_chunk_order_utc_and_atomic_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "surface.nc"
            output = Path(tmp) / "wind.zarr"
            u = np.arange(8, dtype="float32").reshape(2, 2, 2)
            v = -u.copy()
            v[1, 0, 1] = np.nan
            dims = ("time", "lat", "lon")
            ds = xr.Dataset(
                {"u2m": (dims, u, {"units": "m/s"}), "v2m": (dims, v, {"units": "m/s"})},
                coords={
                    "time": np.array(["2016-08-22T02", "2016-08-22T03"], dtype="datetime64[h]"),
                    "lat": ("lat", [36.0, 35.0], {"units": "degrees_north"}),
                    "lon": ("lon", [139.0, 140.0], {"units": "degrees_east"}),
                },
            )
            ds.to_netcdf(source)
            build_wind(source, output)
            first = output.resolve()
            meta = json.loads((output / "zarr.json").read_text())
            self.assertEqual(meta["attributes"]["times"], ["2016-08-22T02:00:00Z", "2016-08-22T03:00:00Z"])
            self.assertEqual(meta["attributes"]["spacing"], [1, -1])
            chunk = Path("c/1/0/0/0")
            data = gzip.decompress((output / chunk).read_bytes())
            np.testing.assert_array_equal(np.frombuffer(data, "<i2"), [400, -400, 500, FILL, 600, -600, 700, -700])

            build_wind(source, output)
            self.assertEqual(output.resolve(), first)
            ds.u2m.values[1, 0, 0] = 400
            ds.to_netcdf(source)
            with self.assertRaises(ValueError):
                build_wind(source, output)
            self.assertEqual(output.resolve(), first)
            ds.u2m.values[1, 0, 0] = 9
            ds.to_netcdf(source)
            build_wind(source, output)
            self.assertNotEqual(output.resolve(), first)
            self.assertEqual(gzip.decompress((first / chunk).read_bytes()), data)
