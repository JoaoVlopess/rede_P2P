import networkx

import p2p
import p2p.algorithms


def test_package_importable():
    assert p2p.__version__ == "0.1.0"


def test_networkx_available():
    assert networkx.Graph().number_of_nodes() == 0
