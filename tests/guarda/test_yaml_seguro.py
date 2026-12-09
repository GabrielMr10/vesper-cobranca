from pathlib import Path

from ci.yaml_seguro import usos_inseguros
from tests.guarda.test_texto_versionado import versionados

RAIZ = Path(__file__).resolve().parents[2]


def test_nenhum_carregamento_inseguro_de_yaml():
    achados = [
        f"{caminho}: {uso}"
        for caminho in versionados(RAIZ)
        if caminho.endswith(".py")
        for uso in usos_inseguros((RAIZ / caminho).read_text(encoding="utf-8"))
    ]
    assert not achados, "\n".join(achados)
