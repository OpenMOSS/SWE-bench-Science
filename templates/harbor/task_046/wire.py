"""Numeric values only. Preserve array/scalar, real/complex and tuple semantics."""
import numpy as np


def encode(x):
    if isinstance(x, tuple):
        return {"tuple": [encode(v) for v in x]}
    value = np.asarray(x)
    if value.dtype.kind not in "iufc" or value.ndim > 1:
        raise ValueError("Expected numeric scalar or vector")
    obj = {"real": value.real.tolist()}
    if np.iscomplexobj(value):
        obj["imag"] = value.imag.tolist()
    return obj


def decode(obj):
    if "tuple" in obj:
        return tuple(decode(v) for v in obj["tuple"])
    value = np.asarray(obj["real"])
    if value.dtype.kind not in "iuf" or value.ndim > 1:
        raise ValueError("Invalid numeric observation")
    if "imag" in obj:
        imag = np.asarray(obj["imag"])
        if imag.dtype.kind not in "iuf" or value.shape != imag.shape:
            raise ValueError("Invalid complex observation")
        value = value.astype(complex)
        value.imag = imag
    return value[()] if value.ndim == 0 else value
