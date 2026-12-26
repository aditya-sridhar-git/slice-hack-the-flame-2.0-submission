import importlib.util
import sys

# httpcore tries to import sniffio for every lock it makes. When it is not installed, each try searches the whole
# Python path on disk, which cost a quarter of the server's time under load. None makes that import fail at once.
if "sniffio" not in sys.modules and importlib.util.find_spec("sniffio") is None:
    sys.modules["sniffio"] = None  # type: ignore[assignment]
