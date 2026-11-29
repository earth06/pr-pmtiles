import struct
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from lib.jma_nowc import JMA_NOWC


def section(number, length):
    data = bytearray(length)
    struct.pack_into(">IB", data, 0, length, number)
    return data


def nowcast_message(parameter=203):
    reference = datetime(2021, 8, 17, 23, 55)
    ident = section(1, 21)
    struct.pack_into(">H5B", ident, 12, *reference.timetuple()[:6])
    grid = section(3, 72)
    struct.pack_into(">I", grid, 6, 6)
    struct.pack_into(">II", grid, 30, 3, 2)
    struct.pack_into(">II", grid, 46, 35_008_333, 139_000_000)
    struct.pack_into(">IIII", grid, 55, 35_000_000, 139_025_000, 12_500, 8_333)
    body = ident + grid
    for frame in range(12):
        product = section(4, 82)
        end = reference + timedelta(minutes=5 * (frame + 1))
        struct.pack_into(">H4B", product, 7, 50008, 1, parameter, 2, 151)
        struct.pack_into(">I", product, 18, frame * 5)
        struct.pack_into(">H5B", product, 34, *end.timetuple()[:6])
        struct.pack_into(">I", product, 49, 5)
        packing = section(5, 21)
        struct.pack_into(">IHBHHBHH", packing, 5, 6, 200, 8, 2, 2, 2, 0, 125 + 100 * frame)
        bitmap = section(6, 6)
        bitmap[5] = 255
        data = section(7, 10)
        data[5:] = bytes([0, 1, 2, 2, 5])  # north row: missing, dry, wet; south row: three wet
        body.extend(product + packing + bitmap + data)
    body.extend(b"7777")
    return struct.pack(">4sHBBQ", b"GRIB", 65535, 0, 2, len(body) + 16) + body


class NowcastTest(unittest.TestCase):
    def test_coordinates_time_and_per_frame_level_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "forecast.bin"
            path.write_bytes(nowcast_message())
            forecast = JMA_NOWC.read_file(path)
        ds = forecast.to_xarray()
        self.assertEqual(ds.rr.dims, ("time", "lat", "lon"))
        self.assertEqual(ds.rr.attrs["units"], "mm/h")
        self.assertEqual(ds.rr.dtype, np.float32)
        self.assertEqual(forecast.time, datetime(2021, 8, 17, 23, 55))
        np.testing.assert_array_equal(ds.time, np.arange("2021-08-18T00:00", "2021-08-18T01:00",
                                                         dtype="datetime64[m]")[::5])
        np.testing.assert_allclose(ds.lon, [139, 139.0125, 139.025])
        np.testing.assert_allclose(ds.lat, [35, 35.008333])
        for frame in range(12):
            wet = 1.25 + frame
            np.testing.assert_array_equal(ds.rr[frame], [[wet, wet, wet], [np.nan, 0, wet]])

    def test_rejects_other_product_and_incomplete_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "forecast.bin"
            for msg in (nowcast_message(parameter=202), nowcast_message()[:-4]):
                path.write_bytes(msg)
                with self.assertRaises(ValueError):
                    JMA_NOWC.read_file(path)
