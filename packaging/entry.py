"""The entry point of the frozen app: the same as the ``sagebox`` command."""

import multiprocessing

from sagebox.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
