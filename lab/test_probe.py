import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from probe import verify


class ProbeTests(unittest.TestCase):
    def test_boundaries(self):
        for status, inside, outside, expected in (
            (0, True, False, True),
            (1, True, False, False),
            (0, False, False, False),
            (0, True, True, False),
        ):
            with self.subTest(status=status, inside=inside, outside=outside):
                with tempfile.TemporaryDirectory() as root:
                    work = Path(root) / "work"
                    work.mkdir()

                    def simulate(*args, **kwargs):
                        if inside:
                            (work / "inside").touch()
                        if outside:
                            (work.parent / "outside").touch()
                        return Mock(returncode=status)

                    self.assertEqual(verify(["sandbox"], work, simulate), expected)
