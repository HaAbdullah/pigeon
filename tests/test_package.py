import importlib

import pytest


@pytest.mark.parametrize("name", ["ingest", "index", "search", "api", "mcp_server"])
def test_subpackage_is_installed(name: str) -> None:
    importlib.import_module(f"pigeon.{name}")
