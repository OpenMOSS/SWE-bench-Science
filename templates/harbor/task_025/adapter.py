"""Evaluate both Octave drivers in workers. Keep the comparison in pytest."""
import shlex
from types import SimpleNamespace

import runtime
from runtime import configure, public_files

PUBLIC_TIMEOUT = 240


def octave_run(expression, generated, output):
    # Only the generated drivers and candidate sources go into this worker.
    # Each invocation must produce a fresh output, including repeated cases.
    output.unlink(missing_ok=True)
    relative = expression.replace(str(generated), generated.name)
    relative = relative.replace(str(runtime.task / "source"), "source")
    command = "exec octave --no-gui --quiet --eval " + shlex.quote(relative)
    name = generated.name + "/" + output.name
    result = runtime.run(command, files=[runtime.task / "source", generated],
                         outputs=[name], timeout_sec=180)
    if result.returncode == 0 and name in result.files:
        output.write_bytes(result.files[name])
    return SimpleNamespace(returncode=result.returncode, stdout=result.stderr[-2048:])
