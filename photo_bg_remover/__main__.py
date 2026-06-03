import os
import sys


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    from photo_bg_remover.app import main, smoke_test

    if "--smoke-test" in sys.argv:
        smoke_test()
    else:
        main()
