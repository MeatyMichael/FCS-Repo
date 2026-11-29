"""
Shared setup for all tests (pytest reads this file by itself).

AI notice: Code created with Claude (Anthropic).
Every test runs in a new, empty folder. So the app makes a fresh
electricity_prices.db with the sample fleet there, the prices are made up, and
your real electricity_prices.db is never changed by a test.
"""

import pytest


@pytest.fixture(autouse=True)
def empty_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
