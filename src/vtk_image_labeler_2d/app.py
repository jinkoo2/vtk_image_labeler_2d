"""Image Labeler 2D entry point."""

import sys
from pathlib import Path


def main():
    pkg = str(Path(__file__).resolve().parent)
    if pkg not in sys.path:
        sys.path.insert(0, pkg)
    from vtkapp import main as run

    run()


if __name__ == "__main__":
    main()
