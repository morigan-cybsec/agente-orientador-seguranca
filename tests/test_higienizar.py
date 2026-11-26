import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("higienizar", Path("scripts/higienizar.py"))
h = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(h)


def test_remove_caminhos_windows_e_usuario():
    texto = (
        "rootdir: C:\\Users\\fulano\\code\\Studies\\orientador-academico\n"
        "python: C:\\Users\\fulano\\code\\Studies\\orientador-academico\\.venv\\Scripts\\python.exe\n"
        "cache em C:\\Users\\fulano\\AppData\\Local\\x\n"
        "usuário fulano rodou"
    )
    limpo = h.higienizar(
        texto,
        raiz=Path("C:\\Users\\fulano\\code\\Studies\\orientador-academico"),
        home=Path("C:\\Users\\fulano"),
        usuario="fulano",
    )
    assert "fulano" not in limpo
    assert "rootdir: <repo>" in limpo
    assert "<repo>\\.venv\\Scripts\\python.exe" in limpo
    assert "~\\AppData" in limpo
    assert "usuário <usuario> rodou" in limpo


def test_nao_troca_parte_de_palavra():
    assert h.higienizar("fulanada", raiz=Path("/x"), home=Path("/y"), usuario="fulano") == "fulanada"
