import sys
sys.path.insert(0, "/tests")
from suite import prepare


def bind(code):
    start = code.index("TASK_DIR = Path(")
    end = code.index("\n", code.index("from dpti.hti_liq import"))
    return code[:start] + "from adapter import _gen_lammps_input_ideal" + code[end:]


prepare(bind)
