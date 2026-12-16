"""Controller-side bindings for the spectral timing API."""
import json
from functools import partial
from types import SimpleNamespace

from runtime import PUBLIC_TIMEOUT, configure, observe, public_files
from wire import decode, encode


def call(name, *args, **kwargs):
    data = [name, [encode(x) for x in args], kwargs]
    return decode(json.loads(observe(json.dumps(data).encode())))


raw_coherence = partial(call, "raw_coherence")
estimate_intrinsic_coherence = partial(call, "estimate_intrinsic_coherence")
poisson_level = partial(call, "poisson_level")
error_on_averaged_cross_spectrum = partial(call, "error_on_averaged_cross_spectrum")


def Lightcurve(time, counts, dt):
    return time, counts, dt


class AveragedCrossspectrum:
    def __init__(self, first, second, **options):
        values = call("spectrum", first, second, **options)
        (self.nphots1, self.nphots2, self.n, self.dt, self.m, self.unnorm_power,
         power1, power2, self._coherence) = values
        self.pds1 = SimpleNamespace(unnorm_power=power1)
        self.pds2 = SimpleNamespace(unnorm_power=power2)

    def coherence(self):
        return self._coherence
