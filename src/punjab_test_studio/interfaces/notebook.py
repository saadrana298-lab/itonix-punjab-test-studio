"""Jupyter helpers: notebook detection and rich paper display."""

from ..core import key_text, paper_text


def _in_notebook():
    try:
        from IPython import get_ipython
        ip = get_ipython()
        return ip is not None and "IPKernelApp" in ip.config
    except Exception:
        return False


def display_paper(paper, show_key=False):
    """Jupyter mein paper ko saaf display karta hai. Jupyter na ho
    to simple print kar deta hai."""
    text = key_text(paper) if show_key else paper_text(paper)
    try:
        from IPython.display import HTML, display
        esc = (text.replace("&", "&amp;").replace("<", "&lt;")
               .replace(">", "&gt;"))
        display(HTML("<pre style='white-space:pre-wrap;"
                     "font-family:monospace;border:1px solid #ccc;"
                     "padding:12px'>" + esc + "</pre>"))
    except Exception:
        print(text)
    return paper
