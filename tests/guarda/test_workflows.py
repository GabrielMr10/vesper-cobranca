from pathlib import Path

import pytest

from ci.workflows import REGRAS, problemas

RAIZ = Path(__file__).resolve().parents[2]
PASTA = RAIZ / ".github" / "workflows"


def arquivos_de_workflow(pasta: Path) -> list[Path]:
    return sorted(p for p in pasta.iterdir() if p.suffix in (".yml", ".yaml"))


def test_ha_workflow_para_conferir():
    assert arquivos_de_workflow(PASTA), "nenhum workflow encontrado"


def test_as_duas_extensoes_sao_lidas(tmp_path):
    for nome in ("a.yml", "b.yaml", "c.txt"):
        (tmp_path / nome).write_text("x: 1\n", encoding="utf-8")
    assert [p.name for p in arquivos_de_workflow(tmp_path)] == ["a.yml", "b.yaml"]


@pytest.mark.parametrize("regra", sorted(REGRAS))
def test_workflows_do_repositorio(regra):
    achados = [
        achado
        for arquivo in arquivos_de_workflow(PASTA)
        for achado in problemas(regra, arquivo.name, arquivo.read_text(encoding="utf-8"))
    ]
    assert not achados, "\n".join(achados)
