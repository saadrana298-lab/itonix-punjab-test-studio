import ast
from pathlib import Path

FORBIDDEN_MODULES = ("PIL.ImageMath", "PIL._imagingmath")
FORBIDDEN_NAMES = ("ImageMath", "_imagingmath")
SRC_DIR = Path(__file__).resolve().parent.parent / "src"


def find_forbidden_pillow_imports(source: str, filename: str = "<string>") -> list[str]:
    """Return descriptions of any forbidden PIL ImageMath imports in source."""
    tree = ast.parse(source, filename=filename)
    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == FORBIDDEN_MODULES[0] or alias.name.startswith(f"{FORBIDDEN_MODULES[0]}.") or alias.name == FORBIDDEN_MODULES[1] or alias.name.startswith(f"{FORBIDDEN_MODULES[1]}."):
                    violations.append(f"{filename}:{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module in FORBIDDEN_MODULES or node.module.startswith(tuple(f"{m}." for m in FORBIDDEN_MODULES)):
                violations.append(f"{filename}:{node.lineno}: from {node.module} import ...")
            elif node.module == "PIL":
                for alias in node.names:
                    if alias.name in FORBIDDEN_NAMES:
                        violations.append(f"{filename}:{node.lineno}: from PIL import {alias.name}")

    return violations


def test_src_has_no_forbidden_pillow_imports() -> None:
    violations: list[str] = []
    for path in sorted(SRC_DIR.rglob("*.py")):
        violations.extend(find_forbidden_pillow_imports(path.read_text(encoding="utf-8"), str(path)))
    assert not violations, "Forbidden Pillow imports found:\n" + "\n".join(violations)


def test_synthetic_detection_of_forbidden_pillow_imports() -> None:
    forbidden_samples = [
        "import PIL.ImageMath",
        "import PIL.ImageMath as im",
        "import PIL._imagingmath",
        "import PIL._imagingmath as im",
        "from PIL import ImageMath",
        "from PIL import ImageMath as im",
        "from PIL import _imagingmath",
        "from PIL import _imagingmath as im",
        "from PIL.ImageMath import eval",
        "from PIL._imagingmath import abs",
    ]
    for sample in forbidden_samples:
        assert find_forbidden_pillow_imports(sample), f"Expected violation for: {sample}"

    allowed_samples = [
        "import PIL.Image",
        "from PIL import Image, ImageDraw",
    ]
    for sample in allowed_samples:
        assert not find_forbidden_pillow_imports(sample), f"Unexpected violation for: {sample}"
