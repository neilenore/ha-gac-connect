from pathlib import Path

import custom_components
import pytest

# The test plugin ships its own custom_components package; add this repository's.
custom_components.__path__.append(str(Path(__file__).parent.parent / "custom_components"))


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield
