import os
import subprocess
import sys
import unittest


class Adder(unittest.TestCase):
    def add(self, *numbers):
        return subprocess.run([sys.executable, os.environ["APP_ROOT"] + "/add.py", *numbers], capture_output=True, text=True).stdout.strip()

    def test_a01_two(self):
        self.assertEqual(self.add("1", "2"), "3")

    def test_b01_many(self):
        self.assertEqual(self.add("1", "2", "3"), "6")
