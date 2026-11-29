"""Decoder for the JMA 1 km precipitation nowcast (Prr05lv, FH0005–0100)."""

from datetime import datetime, timedelta
from os import fstat
from struct import unpack_from

import numpy as np

if __package__:
    from .jma_radar_core import unpack_runlength
    from .jma_srf import JMA_SRF
else:
    from jma_radar_core import unpack_runlength
    from jma_srf import JMA_SRF


def _section(stream, number, min_length):
    """Read one length-prefixed GRIB2 section, checking its number and extent."""
    header = stream.read(5)
    if len(header) != 5 or header[4] != number:
        raise ValueError(f"Expected GRIB2 section {number}")
    length = int.from_bytes(header[:4], "big")
    if length < min_length:
        raise ValueError(f"Invalid length for GRIB2 section {number}: {length}")
    data = stream.read(length - 5)
    if len(data) != length - 5:
        raise ValueError(f"Truncated GRIB2 section {number}")
    return header + data


class JMA_NOWC(JMA_SRF):
    """Five-minute precipitation intensity forecasts on JMA's native grid."""

    title = "JMA 5-minute precipitation nowcast"
    rr_attrs = {"units": "mm/h", "long_name": "Precipitation intensity"}

    @classmethod
    def read_file(cls, filepath, interval="5min"):
        """Read the twelve five-minute forecasts in a JMA NOWC GRIB2 message.

        Args:
            filepath: Path to the Prr05lv FH0005-0100 GRIB2 file.

        Returns:
            A nowcast with UTC valid times and float32 intensities in mm/h,
            indexed by time, increasing latitude, and increasing longitude.

        Raises:
            ValueError: If the message is incomplete or uses an unsupported layout.
        """
        match interval:
            case "5min":
                N_STEP=12
            case "10min":
                N_STEP=6
            case _:
                raise ValueError("intervalには5minか10minを指定してください。")
        with open(filepath, "rb") as stream:
            header = stream.read(16)
            if header[:4] != b"GRIB" or header[6:8] != b"\x00\x02":
                raise ValueError("Expected a meteorological GRIB2 message")
            if int.from_bytes(header[8:], "big") != fstat(stream.fileno()).st_size:
                raise ValueError("GRIB2 message length does not match file size")
            identification = _section(stream, 1, 21)
            reference = datetime(*unpack_from(">H5B", identification, 12))

            grid = _section(stream, 3, 72)
            if grid[12:14] != b"\x00\x00" or grid[71] != 0 or int.from_bytes(grid[38:42], "big") != 0:
                raise ValueError("Expected a north-to-south regular latitude/longitude grid in microdegrees")
            nx, ny = unpack_from(">II", grid, 30)
            points = int.from_bytes(grid[6:10], "big")
            if points != nx * ny or not points:
                raise ValueError("Invalid NOWC grid dimensions")
            north, west = unpack_from(">II", grid, 46)
            south, east = unpack_from(">II", grid, 55)
            dx, dy = unpack_from(">II", grid, 63)

            values = np.empty((N_STEP, ny, nx), dtype=np.float32)
            times = []
            for frame in range(N_STEP):
                product = _section(stream, 4, 82)
                if unpack_from(">H4B", product, 7) != (50008, 1, 203, 2, 151):
                    raise ValueError("Expected JMA NOWC precipitation intensity (template 4.50008, parameter 203)")
                lead = int.from_bytes(product[18:22], "big")
                interval = int.from_bytes(product[49:53], "big")
                end = datetime(*unpack_from(">H5B", product, 34))
                if (product[17] != 0 or product[48] != 0 or interval != 5 or lead != frame * 5
                        or end != reference + timedelta(minutes=lead + interval)):
                    raise ValueError("Inconsistent NOWC five-minute forecast period")
                times.append(end)

                packing = _section(stream, 5, 17)
                count, template, bits, vmax, levels, scale = unpack_from(">IHBHHB", packing, 5)
                if (count != points or template != 200 or bits != 8 or vmax > min(levels, 254)
                        or len(packing) != 17 + 2 * levels):
                    raise ValueError("Invalid NOWC level table or packing template")
                table = np.frombuffer(packing, ">u2", offset=17).astype(np.float32)
                table /= 10.0 ** scale
                if _section(stream, 6, 6)[5:] != b"\xff":
                    raise ValueError("NOWC bitmap is not supported")
                codes = np.frombuffer(_section(stream, 7, 6), np.uint8, offset=5)
                field = unpack_runlength(codes, nx, ny, len(codes), 255 - vmax, vmax, table)
                values[frame] = field.reshape(ny, nx)[::-1]
            if stream.read(5) != b"7777":
                raise ValueError("Expected GRIB2 end marker after the twelve NOWC forecasts")

        return cls(values, nx, ny, reference, west / 1e6, east / 1e6, dx / 1e6,
                   south / 1e6, north / 1e6, dy / 1e6, table, valid_times=times)
