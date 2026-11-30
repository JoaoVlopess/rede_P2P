from pathlib import Path

import pytest

from p2p.network import Network

CONFIGS = Path(__file__).resolve().parent.parent / "configs"


@pytest.fixture
def demo_network():
    return Network.from_file(CONFIGS / "demo_6.json")
