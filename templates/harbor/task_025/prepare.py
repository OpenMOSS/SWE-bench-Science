import sys
sys.path.insert(0, "/tests")
from suite import prepare


def bind(code):
    start = code.index("TASK_DIR = Path(")
    end = code.index("\n", start)
    code = code[:start] + "from runtime import task as TASK_DIR\nfrom adapter import octave_run" + code[end:]
    start = code.index("    completed = subprocess.run(")
    end = code.index("    assert completed.returncode", start)
    return (code[:start] +
            "    completed = octave_run(expression, GENERATED_DIR, output_path)\n" +
            code[end:])


prepare(bind)
