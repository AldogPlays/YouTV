"""Shared storage conditions for offline tests."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class MediaTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The runner can have less free space than the default 20 GiB reserve.
        # Tests for low space override this with their own disk usage readings.
        cls.enterClassContext(patch("shutil.disk_usage", return_value=SimpleNamespace(free=256 * 1024**3)))
