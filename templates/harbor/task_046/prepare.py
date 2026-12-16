import sys
sys.path.insert(0, "/tests")
from suite import prepare


def bind(code):
    return code.replace("from stingray import ", "from adapter import ").replace(
        "from stingray.fourier import ", "from adapter import ")


prepare(bind)
