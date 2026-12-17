"""Validate a setup interpreter without downloading or importing dependencies."""
import json
import struct
import sys


def validated_executable():
    if not (3, 12) <= sys.version_info[:2] <= (3, 13):
        raise ValueError("Python 3.12–3.13 is required; Python 3.12 is recommended.")
    if struct.calcsize("P") != 8:
        raise ValueError("64-bit Python is required for the Windows dependencies.")
    return sys.executable


def main():
    try:
        print(json.dumps(validated_executable(), ensure_ascii=True))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
