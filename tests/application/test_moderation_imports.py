"""CA8 de #370 (historia #428): ni LLM ni visión automática en la moderación de avisos."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
FORBIDDEN = ("deepseek", "rule_authoring", "cv2", "face_recognition", "mediapipe", "dlib")
TARGETS = (
    SRC / "application" / "moderate_notices.py",
    SRC / "adapters" / "notice_files",
    SRC / "adapters" / "image_redaction",
    SRC / "adapters" / "notice_store_r2",
)


def _modules(path: Path) -> list[str]:
    files = [path] if path.is_file() else sorted(path.rglob("*.py"))
    assert files, path
    found: list[str] = []
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.append(node.module)
    return found


def test_ningun_modulo_de_moderacion_importa_llm_ni_vision() -> None:
    for target in TARGETS:
        for module in _modules(target):
            parts = module.lower().split(".")
            assert not any(part in FORBIDDEN for part in parts), (target.name, module)


def test_el_recorrido_detecta_un_import_prohibido(tmp_path: Path) -> None:
    sample = tmp_path / "x.py"
    sample.write_text("import cv2\nfrom parcel_intel.adapters.deepseek import client\n")
    found = [part for m in _modules(sample) for part in m.lower().split(".")]
    assert "cv2" in found and "deepseek" in found
