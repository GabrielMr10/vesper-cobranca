from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
SEMANAL = {"interval": "weekly"}
ESPERADO = {
    ("github-actions", "/"): (None, {"github-actions": {"patterns": ["*"]}}),
    ("uv", "/"): (None, {"uv": {"patterns": ["*"]}}),
    ("docker", "/provas/mutmut"): (
        [{"dependency-name": "python", "update-types": ["version-update:semver-major", "version-update:semver-minor"]}],
        {"docker": {"patterns": ["*"]}},
    ),
    ("docker", "/docker/producao"): (
        [{"dependency-name": "python", "update-types": ["version-update:semver-major", "version-update:semver-minor"]}],
        {"docker-producao": {"patterns": ["*"]}},
    ),
    ("docker-compose", "/"): (
        [{"dependency-name": "postgres", "update-types": ["version-update:semver-major"]}],
        {"docker-compose": {"patterns": ["*"]}},
    ),
}


def test_dependabot_semanal_e_agrupado():
    dados = yaml.safe_load((RAIZ / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert dados["version"] == 2
    entradas = {(e["package-ecosystem"], e["directory"]): e for e in dados["updates"]}
    assert len(entradas) == len(dados["updates"]) == 5
    assert sorted(entradas) == sorted(ESPERADO)
    for chave, (ignore, grupos) in ESPERADO.items():
        entrada = entradas[chave]
        assert entrada["schedule"] == SEMANAL, chave
        assert entrada["groups"] == grupos, chave
        assert entrada.get("ignore") == ignore, chave
        assert set(entrada) <= {"package-ecosystem", "directory", "schedule", "groups", "ignore"}, chave
