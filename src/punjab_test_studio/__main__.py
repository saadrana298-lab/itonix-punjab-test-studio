"""Command-line entry point: ``python -m punjab_test_studio``.

Behaviour (unchanged from the original single-file release):
  * ``--cli`` flag  -> terminal interface
  * inside Jupyter  -> prints the notebook usage hint
  * otherwise       -> desktop GUI, falling back to the CLI when no
                       display / Tkinter is available
"""

import sys

from .core import generate_paper  # noqa: F401  (notebook hint target)
from .interfaces.cli import run_cli
from .interfaces.gui import run_gui
from .interfaces.notebook import _in_notebook, display_paper  # noqa: F401


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if "--cli" in argv:
        run_cli()
        return
    if _in_notebook():
        print("Punjab Test Studio (Python) notebook mein load ho "
              "gaya hai.")
        print("Paper banane ke liye:")
        print('    paper = generate_paper("9", "Mathematics")')
        print("    display_paper(paper)")
        print("Sirf MCQs:  generate_paper('12', 'Mathematics', "
              "mcq_count=25, short_count=0, long_count=0)")
        return
    try:
        run_gui()
    except Exception as exc:  # headless machine, missing Tk, ...
        print("GUI nahi khul saka (%s). CLI mode chal raha hai..."
              % exc)
        run_cli()


if __name__ == "__main__":
    main()
