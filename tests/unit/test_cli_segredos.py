"""`vesper-cobranca segredos-do-banco`: imprime as seis linhas do painel só no sandbox exato.

Em qualquer outro caso o modo é JSON, e as senhas iriam ao log de produção: o comando recusa com
código 2 e sem nenhuma senha. Lê só `VESPER_AMBIENTE`, e antes de qualquer configuração.
"""

import io
import re

from tests.fakes.ambiente import AmbienteEspiao
from vesper_cobranca.cli import CODIGO_OK, CODIGO_USO, main
from vesper_cobranca.db.scram import SegredosDoBanco, linhas_para_o_painel

SEGREDOS = SegredosDoBanco("1" * 64, "2" * 64, "3" * 64, bytes([7]) * 16, bytes([9]) * 16)
_HEX_64 = re.compile(r"[0-9a-f]{64}")


def _rodar(ambiente) -> tuple[int, str]:
    saida = io.StringIO()
    codigo = main(["segredos-do-banco"], ambiente=ambiente, saida=saida, sortear=lambda: SEGREDOS)
    return codigo, saida.getvalue()


def test_segredos_do_banco_imprime_as_linhas_em_sandbox():
    codigo, saida = _rodar({"VESPER_AMBIENTE": "sandbox"})
    assert codigo == CODIGO_OK
    assert saida.splitlines() == linhas_para_o_painel(SEGREDOS)


def test_segredos_do_banco_recusa_em_json():
    for ambiente in ({"VESPER_AMBIENTE": "producao"}, {}, {"VESPER_AMBIENTE": "Sandbox"}):
        codigo, saida = _rodar(ambiente)
        assert codigo == CODIGO_USO
        assert not _HEX_64.search(saida)
        assert "segredos-do-banco recusado fora do sandbox" in saida


def test_segredos_do_banco_le_so_o_ambiente():
    ambiente = AmbienteEspiao(
        {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": "x", "ASAAS_API_KEY": "y", "ASAAS_BASE_URL": "z"}
    )
    assert _rodar(ambiente)[0] == CODIGO_OK
    assert ambiente.lidas == {"VESPER_AMBIENTE"}


def test_segredos_do_banco_nao_le_configuracao_invalida():
    # Roda antes de ler_configuracao: nem a URL do banco ausente nem a ASAAS_BASE_URL atrapalham.
    codigo, _ = _rodar({"VESPER_AMBIENTE": "sandbox", "ASAAS_BASE_URL": "qualquer"})
    assert codigo == CODIGO_OK
