import tempfile
import unittest
from pathlib import Path

from PIL import ExifTags, Image, TiffImagePlugin

from app.crowdsource import extract_exif_metadata


class CrowdsourceExifTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.photo_path = Path(self.temp_dir.name) / "evidence.jpg"

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write_photo(self, include_gps=True, include_timestamp=True):
        exif = Image.Exif()
        if include_timestamp:
            exif[36867] = "2026:12:12 19:00:00"
        if include_gps:
            exif[34853] = {
                1: "S",
                2: (
                    TiffImagePlugin.IFDRational(6, 1),
                    TiffImagePlugin.IFDRational(55, 1),
                    TiffImagePlugin.IFDRational(0, 1),
                ),
                3: "E",
                4: (
                    TiffImagePlugin.IFDRational(107, 1),
                    TiffImagePlugin.IFDRational(37, 1),
                    TiffImagePlugin.IFDRational(0, 1),
                ),
            }
        Image.new("RGB", (16, 16)).save(self.photo_path, exif=exif)

    def test_reads_nested_gps_ifd_and_capture_timestamp(self):
        self._write_photo()

        metadata = extract_exif_metadata(self.photo_path)

        self.assertAlmostEqual(metadata["latitude"], -(6 + 55 / 60))
        self.assertAlmostEqual(metadata["longitude"], 107 + 37 / 60)
        self.assertEqual(metadata["timestamp"], "2026:12:12 19:00:00")

    def test_rejects_photo_without_gps_ifd(self):
        self._write_photo(include_gps=False)

        with self.assertRaisesRegex(ValueError, "GPS"):
            extract_exif_metadata(self.photo_path)

    def test_rejects_photo_without_capture_timestamp(self):
        self._write_photo(include_timestamp=False)

        with self.assertRaisesRegex(ValueError, "timestamp"):
            extract_exif_metadata(self.photo_path)


if __name__ == "__main__":
    unittest.main()
