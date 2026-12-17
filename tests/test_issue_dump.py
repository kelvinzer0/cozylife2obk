import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import issue_dump  # noqa: E402


class IssueDumpTests(unittest.TestCase):
    def test_find_firmware_urls(self):
        body = """
        here is my dump:
        https://github.com/user-attachments/files/1234567/cozylife.bin
        and a zip https://github.com/user-attachments/files/1234568/dump.zip
        ignore https://example.com/evil.bin
        ignore https://github.com/user-attachments/files/1/picture.png
        """
        urls = issue_dump.find_firmware_urls(body)
        self.assertEqual(
            urls,
            [
                "https://github.com/user-attachments/files/1234567/cozylife.bin",
                "https://github.com/user-attachments/files/1234568/dump.zip",
            ],
        )

    def test_find_urls_strips_trailing_punctuation(self):
        body = "(https://github.com/user-attachments/files/1/dump.bin)."
        self.assertEqual(
            issue_dump.find_firmware_urls(body),
            ["https://github.com/user-attachments/files/1/dump.bin"],
        )

    def test_safe_extract_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = tmp / "dump.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("readme.txt", "hello")
                zf.writestr("firmware.bin", b"\x00\x01\x02" * 100)
            chosen = issue_dump.safe_extract_zip(archive, tmp / "out")
            self.assertEqual(chosen.name, "firmware.bin")
            self.assertEqual(chosen.stat().st_size, 300)

    def test_zip_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = tmp / "evil.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../evil.bin", b"x")
            with self.assertRaises(RuntimeError):
                issue_dump.safe_extract_zip(archive, tmp / "out")

    def test_zip_without_supported_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            archive = tmp / "empty.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("notes.txt", "nothing")
            with self.assertRaises(RuntimeError):
                issue_dump.safe_extract_zip(archive, tmp / "out")


if __name__ == "__main__":
    unittest.main()
