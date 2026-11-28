import unittest
from io import BytesIO

import numpy as np
from PIL import Image

from lib.jma_radar_core import unpack_runlength
from lib.precipitation import quantize, tile_png


class PrecipitationTest(unittest.TestCase):
    def test_grib_singletons_and_final_run(self):
        # Code 0 is missing. Code 1 is dry. Code 2 selects the second value,
        # whether it occurs once or is followed by a base-253 repeat digit.
        encoded = np.array([2, 0, 1, 2, 5], dtype=np.uint8)
        levels = np.array([0, 0.4], dtype=np.float32)
        values = unpack_runlength(encoded, 6, 1, len(encoded), 253, 2, levels)
        np.testing.assert_allclose(values, [0.4, -999.9, 0, 0.4, 0.4, 0.4])
        single = encoded[:1]
        np.testing.assert_allclose(unpack_runlength(single, 1, 1, 1, 253, 2, levels), [0.4])

    def test_class_boundaries(self):
        values = np.array([np.nan, -999.9, 0, 0.4, 1, 5, 10, 20, 30, 50, 79.9, 80, 100])
        np.testing.assert_array_equal(quantize(values), [0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 7, 8, 8])

    def test_atlas_location_time_color_and_transparency(self):
        # The synthetic source covers only the eastern hemisphere, in south-to-north order.
        first = np.array([[2], [8]], dtype=np.uint8)
        second = np.array([[8], [0]], dtype=np.uint8)
        png = tile_png([first, second], 0, -90, 180, 90, 0, 0, 0)
        image = Image.open(BytesIO(png)).convert("RGBA")
        self.assertEqual(image.size, (512, 256))
        self.assertEqual(image.getpixel((32, 32)), (0, 0, 0, 0))
        self.assertEqual(image.getpixel((200, 32)), (180, 0, 104, 128))
        self.assertEqual(image.getpixel((200, 200)), (160, 210, 255, 128))
        self.assertEqual(image.getpixel((456, 32)), (0, 0, 0, 0))
        self.assertEqual(image.getpixel((456, 200)), (180, 0, 104, 128))
