import sys

try:
    import sniffio  # noqa: F401
except ImportError:
    # The HTTP library looks for this optional module several times per request, and Python searches the disk again
    # each time, which holds up every other request. An entry of None says at once that it is missing.
    sys.modules["sniffio"] = None
