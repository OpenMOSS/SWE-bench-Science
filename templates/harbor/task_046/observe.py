import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from wire import decode, encode

sys.path.insert(0, str(Path("source").resolve()))
with redirect_stdout(sys.stderr):
    import stingray
    from stingray import fourier
    name, values, kwargs = json.load(sys.stdin)
    args = [decode(x) for x in values]
    if name == "spectrum":
        curves = [stingray.Lightcurve(t, counts, dt=dt) for t, counts, dt in args]
        s = stingray.AveragedCrossspectrum(*curves, **kwargs)
        output = (s.nphots1, s.nphots2, s.n, s.dt, s.m, s.unnorm_power,
                  s.pds1.unnorm_power, s.pds2.unnorm_power, s.coherence())
    else:
        output = getattr(fourier, name)(*args, **kwargs)
print(json.dumps(encode(output)))
