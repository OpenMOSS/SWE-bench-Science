"""Task 052 compiler bridge, embedded at image assembly only.

The offline FiPy snapshot still emits calls to weave.inline. The pinned
verification module already supplies numpy as np and pathlib.Path. Copy only
the function below into that module. It must only run inside the unprivileged
private worker. No solution or benchmark-specific numerical rule belongs here.
"""

from pathlib import Path

import numpy as np


def _inline_kernel_emulator(code, *args, **kwargs):
    """Run this FiPy snapshot's generated inline C++ against the actual arrays.

    The obsolete weave package is not installed in this evaluation image. The
    scalar/strided-array calling convention below only replaces its invocation.
    Neither the mathematical operation nor the scale is inferred from names.
    Candidate kernels run inside the unprivileged, offline private worker.
    """
    import ctypes
    import re
    import subprocess
    import tempfile

    names, = args
    fields = kwargs["local_dict"]
    if not isinstance(code, str) or set(fields) != set(names) or len(set(names)) != len(names):
        raise ValueError("Inconsistent FiPy inline arguments")
    if len(names) > 96 or len(code) > 2**20:
        raise ValueError("Unsupported FiPy kernel size")
    support = kwargs.get("support_code", "")
    if not isinstance(support, str) or len(support) > 2**20:
        raise ValueError("Unsupported FiPy support code")

    class DType(ctypes.Structure):
        _fields_ = [("elsize", ctypes.c_int64)]

    class ArrayView(ctypes.Structure):
        _fields_ = [
            ("nd", ctypes.c_int64),
            ("strides", ctypes.POINTER(ctypes.c_int64)),
            ("descr", ctypes.POINTER(DType)),
        ]

    decl, signature, values, storage = [], [], [], []
    scalar_types = {
        "f8": "double", "f4": "float", "i8": "int64_t", "i4": "int32_t",
        "i2": "int16_t", "i1": "int8_t", "u1": "uint8_t", "u2": "uint16_t",
        "u4": "uint32_t", "u8": "uint64_t",
    }
    for name in names:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("Invalid kernel argument name")
        original = fields[name]
        a = np.asarray(original)
        if a.ndim == 0 and a.dtype.kind in "iuf":
            if a.dtype.kind == "f":
                decl.append("double " + name)
                signature.append(ctypes.c_double)
                values.append(float(a))
            else:
                decl.append("int64_t " + name)
                signature.append(ctypes.c_int64)
                values.append(int(a))
            continue
        if not (a.dtype.isnative and a.flags.aligned and a.ndim > 0):
            raise ValueError("Unsupported kernel array layout")
        if name == "val" and not (a.flags.writeable and np.shares_memory(a, original)):
            raise ValueError("Expected writable result storage")
        key = a.dtype.kind + str(a.itemsize)
        if key not in scalar_types:
            raise ValueError("Unsupported kernel dtype")
        decl.extend([scalar_types[key] + " *" + name, "PyArrayObject *" + name + "_array"])
        strides = (ctypes.c_int64 * a.ndim)(*a.strides)
        dtype = DType(a.itemsize)
        view = ArrayView(a.ndim, strides, ctypes.pointer(dtype))
        storage.extend([a, strides, dtype, view])
        signature.extend([ctypes.c_void_p, ctypes.POINTER(ArrayView)])
        values.extend([a.ctypes.data, ctypes.pointer(view)])

    # FiPy's arrayIndex reads only rank, byte strides, and element size.
    # Feed it views of the real arrays, keeping NumPy's private ABI out of C++.
    unit = (
        "#include <cstdint>\n#include <cmath>\n#include <cstddef>\n"
        "struct DType { int64_t elsize; };\n"
        "struct PyArrayObject { int64_t nd; int64_t *strides; DType *descr; };\n"
        "using std::fmod;\n" + support + '\nextern "C" void apply_inline('
        + ", ".join(decl) + ") {\n" + code + "\n}\n"
    )
    with tempfile.TemporaryDirectory(prefix="fipy-") as tmp:
        src, library = Path(tmp) / "compute.cc", Path(tmp) / "compute.so"
        src.write_text(unit, encoding="utf-8")
        build = subprocess.run(
            ["/usr/bin/g++", "-std=c++17", "-fPIC", "-shared", "-O3", str(src), "-o", str(library)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=25,
        )
        if build.returncode:
            raise RuntimeError("The inline C++ kernel did not compile")
        entry = ctypes.CDLL(str(library)).apply_inline
        entry.restype = None
        entry.argtypes = signature
        entry(*values)
