"""O teste de sandbox grava no banco de TESTE: reaproveita as fixtures de banco da integração."""

from tests.integracao.conftest import banco, engine, vesper_id  # noqa: F401 (fixtures)
