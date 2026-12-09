import pytest

from ci.yaml_seguro import usos_inseguros

INSEGUROS = [
    ("load", "import yaml\nyaml.load(x)\n", ["linha 2: yaml.load"]),
    ("load_com_loader", "import yaml\nyaml.load(x, Loader=yaml.SafeLoader)\n", ["linha 2: yaml.SafeLoader", "linha 2: yaml.load"]),
    ("apelido", "import yaml as y\ny.unsafe_load(x)\n", ["linha 2: yaml.unsafe_load"]),
    ("full_load", "import yaml\nyaml.full_load(x)\n", ["linha 2: yaml.full_load"]),
    ("load_all", "import yaml\nyaml.load_all(x)\n", ["linha 2: yaml.load_all"]),
    ("safe_load_all", "import yaml\nyaml.safe_load_all(x)\n", ["linha 2: yaml.safe_load_all"]),
    ("sem_chamar", "import yaml\nf = yaml.load\n", ["linha 2: yaml.load"]),
    ("from_load", "from yaml import load\n", ["linha 1: yaml.load"]),
    ("from_loader", "from yaml import safe_load, Loader\n", ["linha 1: yaml.Loader"]),
    ("from_estrela", "from yaml import *\n", ["linha 1: yaml.*"]),
]
SEGUROS = [
    ("safe_load", "import yaml\nyaml.safe_load(x)\n"),
    ("yaml_error", "import yaml\ntry:\n    pass\nexcept yaml.YAMLError:\n    pass\n"),
    ("from_safe_load", "from yaml import safe_load\n"),
    ("so_em_texto", "# yaml.load(x)\nx = 'yaml.load'\n"),
    ("outro_objeto", "carga = object()\ncarga.load(1)\n"),
]


@pytest.mark.parametrize(("codigo", "esperado"), [(c, e) for _, c, e in INSEGUROS], ids=[i for i, _, _ in INSEGUROS])
def test_uso_inseguro_e_apontado(codigo, esperado):
    assert usos_inseguros(codigo) == esperado


@pytest.mark.parametrize("codigo", [c for _, c in SEGUROS], ids=[i for i, _ in SEGUROS])
def test_uso_seguro_passa(codigo):
    assert usos_inseguros(codigo) == []
