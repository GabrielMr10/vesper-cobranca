"""`autorizar-email` e `revogar-email` pelo comando: a entrada do e-mail e o que nunca aparece.

O e-mail é perguntado (nunca vem na linha de comando), lido sem eco e só num terminal. O leitor
injetável existe só como parâmetro de `main()`; o ponto de entrada real (`executar`) lê sempre do
terminal. Nenhum erro de uso repete o que foi digitado. Nenhum endereço na saída nem no log.
"""

import getpass
import io
import logging
import sys
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa

from tests.enderecos_externos import EMAIL, INJECAO, MARCADOR, OUTRO_EMAIL, RECUSADOS
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.integracao.test_cli_autorizacao import _executar_sem_dotenv, _Leitor, _Terminal
from tests.textos_externos import MALICIOSOS
from tests.fakes.ambiente import ambiente_de_teste, chave_falsa
from vesper_cobranca import cli
from vesper_cobranca.cli import CODIGO_OK, CODIGO_USO, PERGUNTA_EMAIL, main

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
DEPOIS = datetime(2026, 3, 11, 15, 0, tzinfo=timezone.utc)
NAO_AUTORIZADO = (False, None, None)
USO = "usage: vesper-cobranca [-h] comando ..."
SEM_TERMINAL = (
    "autorizar-email pergunta o e-mail e só roda num terminal interativo; o e-mail não é aceito "
    "por argumento nem por entrada redirecionada. Nada mudou"
)
CANCELADA = "Autorização cancelada. Nada mudou"
CLIENTE_SEM_EMAIL = (
    "Cliente cus_1 não tem e-mail aceito para envio no Asaas. Aceitos: letras sem acento, dígitos "
    "e . _ + - antes do @, e domínio sem acento. Corrija o e-mail no Asaas e rode "
    "`vesper-cobranca planejar` antes de autorizar. Nada mudou"
)
DIGITADO_INVALIDO = (
    "O e-mail digitado não está no formato aceito: letras sem acento, dígitos e . _ + - antes do "
    "@, e domínio sem acento. Nada mudou"
)
EMAIL_DIFERENTE = (
    "O e-mail digitado não é o e-mail do cliente cus_1 no Asaas (maiúsculas e minúsculas antes do "
    "@ contam). Se o Asaas estiver errado, corrija lá e rode `vesper-cobranca planejar` antes de "
    "autorizar. Nada mudou"
)
ENDERECOS = (EMAIL, OUTRO_EMAIL, "example.com")


def _cliente(banco, empresa_id, email: str | None = EMAIL) -> None:
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Ana', '11999990000', :email, :t)"
            ),
            {"e": empresa_id, "email": email, "t": AGORA},
        )


def _trocar_email(banco, email: str) -> None:
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET email = :e"), {"e": email})


def _autorizacao(banco) -> tuple:
    with banco.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text("SELECT autorizado_email, autorizado_email_endereco, autorizado_email_em FROM clientes")
            ).one()
        )


def _rodar(url_banco, *argv, leitor=None, instante=AGORA):
    saida = io.StringIO()
    codigo = main(
        list(argv),
        ambiente=ambiente_de_teste(url_banco),
        relogio=RelogioFixo(instante),
        transporte=FakeAsaas().transporte(),
        saida=saida,
        ler_email=leitor,
    )
    return codigo, saida.getvalue().splitlines()


def _sem_endereco(*textos: str) -> bool:
    return not any(valor in texto for texto in textos for valor in (*ENDERECOS, MARCADOR))


def test_cliente_sem_email_aceito_nao_pergunta(banco, vesper_id, url_banco, caplog):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id, email=RECUSADOS["apostrofo"])
    leitor = _Leitor(EMAIL)

    codigo, linhas = _rodar(url_banco, "autorizar-email", "cus_1", leitor=leitor)

    assert (codigo, linhas) == (CODIGO_USO, [CLIENTE_SEM_EMAIL])
    assert leitor.chamadas == 0
    assert _autorizacao(banco) == NAO_AUTORIZADO
    assert _sem_endereco(caplog.text)


def test_cliente_inexistente_nao_pergunta(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)
    leitor = _Leitor(EMAIL)

    assert _rodar(url_banco, "autorizar-email", "cus_nao_existe", leitor=leitor) == (
        CODIGO_USO,
        ["Cliente cus_nao_existe não encontrado no banco: rode `vesper-cobranca planejar` antes"],
    )
    assert leitor.chamadas == 0


def test_sem_terminal_recusa(banco, vesper_id, url_banco, monkeypatch, capsys):
    """`echo <e-mail> | vesper-cobranca autorizar-email cus_1` é recusado: nada de pipe."""
    _cliente(banco, vesper_id)
    monkeypatch.setattr(sys, "stdin", io.StringIO(EMAIL + "\n"))

    codigo, linhas = _rodar(url_banco, "autorizar-email", "cus_1")

    assert (codigo, linhas) == (CODIGO_USO, [SEM_TERMINAL])
    assert _autorizacao(banco) == NAO_AUTORIZADO
    capturado = capsys.readouterr()
    assert _sem_endereco("\n".join(linhas), capturado.out, capturado.err)


@pytest.mark.parametrize(
    "resposta, mensagem",
    [(EOFError(), CANCELADA), (KeyboardInterrupt(), CANCELADA), ("", DIGITADO_INVALIDO)],
    ids=["fim_da_entrada", "ctrl_c", "enter_sem_nada"],
)
def test_entrada_cancelada_ou_vazia_nao_muda_nada(banco, vesper_id, url_banco, resposta, mensagem):
    _cliente(banco, vesper_id)
    leitor = _Leitor(resposta)

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=leitor) == (CODIGO_USO, [mensagem])
    assert leitor.chamadas == 1
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_autoriza_e_mostra_a_data(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL)) == (
        CODIGO_OK,
        ["Cliente cus_1 autorizado para e-mail em 2026-03-10 12:00 (America/Sao_Paulo)"],
    )
    assert _autorizacao(banco) == (True, EMAIL, AGORA)


def test_mesmo_endereco_avisa_e_nao_muda(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)
    _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL))

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL), instante=DEPOIS) == (
        CODIGO_OK,
        [
            "Cliente cus_1 já estava autorizado com este e-mail desde 2026-03-10 12:00 "
            "(America/Sao_Paulo); nada mudou"
        ],
    )
    assert _autorizacao(banco) == (True, EMAIL, AGORA)


def test_outro_endereco_avisa_a_substituicao(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)
    _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL))
    _trocar_email(banco, OUTRO_EMAIL)

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(OUTRO_EMAIL), instante=DEPOIS) == (
        CODIGO_OK,
        [
            "Cliente cus_1 autorizado para e-mail em 2026-03-11 12:00 (America/Sao_Paulo). Atenção: a "
            "autorização anterior era de outro e-mail e foi substituída"
        ],
    )
    assert _autorizacao(banco) == (True, OUTRO_EMAIL, DEPOIS)


def test_email_diferente_mostra_a_dica_da_caixa(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id, email="Cliente@example.com")

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL)) == (
        CODIGO_USO,
        [EMAIL_DIFERENTE],
    )
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_email_mudou_enquanto_o_operador_digitava(banco, vesper_id, url_banco):
    """Uma sincronização troca o e-mail entre a pergunta e a resposta: vale o e-mail novo."""
    _cliente(banco, vesper_id)
    leitor = _Leitor(EMAIL, antes=lambda: _trocar_email(banco, OUTRO_EMAIL))

    assert _rodar(url_banco, "autorizar-email", "cus_1", leitor=leitor) == (CODIGO_USO, [EMAIL_DIFERENTE])
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_revogar_email_e_revogar_sem_autorizacao(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)
    _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(EMAIL))

    assert _rodar(url_banco, "revogar-email", "cus_1") == (
        CODIGO_OK,
        ["Autorização de e-mail do cliente cus_1 revogada"],
    )
    assert _autorizacao(banco) == NAO_AUTORIZADO
    assert _rodar(url_banco, "revogar-email", "cus_1") == (
        CODIGO_OK,
        ["Cliente cus_1 não estava autorizado para e-mail; nada mudou"],
    )


@pytest.mark.parametrize("caso", [*INJECAO, "lista_virgula", "apostrofo"])
def test_digitado_com_marcador_nao_aparece(banco, vesper_id, url_banco, capsys, caplog, caso):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)

    codigo, linhas = _rodar(url_banco, "autorizar-email", "cus_1", leitor=_Leitor(RECUSADOS[caso]))

    assert (codigo, linhas) == (CODIGO_USO, [DIGITADO_INVALIDO])
    capturado = capsys.readouterr()
    assert _sem_endereco("\n".join(linhas), capturado.out, capturado.err, caplog.text)
    assert _autorizacao(banco) == NAO_AUTORIZADO


_ARGUMENTOS_A_MAIS = "argumentos a mais"
_COMANDO_DESCONHECIDO = "comando desconhecido"
_FALTAM_ARGUMENTOS = "faltam argumentos"
_ID_FORA_DO_FORMATO = "id do cliente fora do formato do Asaas (cus_...)"
_POSICOES = [
    (["{n}"], _COMANDO_DESCONHECIDO),
    (["{n}", "autorizar-email", "cus_1"], _COMANDO_DESCONHECIDO),
    (["autorizar-email", "cus_1", "{n}"], _ARGUMENTOS_A_MAIS),
    (["revogar-email", "cus_1", "{n}"], _ARGUMENTOS_A_MAIS),
    (["autorizar-email", "{n}"], _ID_FORA_DO_FORMATO),
    (["revogar-email", "{n}"], _ID_FORA_DO_FORMATO),
    (["autorizar-email", "--", "{n}"], _ID_FORA_DO_FORMATO),
    (["autorizar-email", "{n}", "cus_1"], _ARGUMENTOS_A_MAIS),
]


@pytest.mark.parametrize("endereco", [EMAIL, "Cliente@Example.COM", MARCADOR + "@example.com"])
@pytest.mark.parametrize("posicao, tipo", _POSICOES, ids=[" ".join(p) for p, _ in _POSICOES])
def test_email_em_qualquer_posicao_nao_aparece(
    banco, vesper_id, url_banco, capsys, caplog, endereco, posicao, tipo
):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)
    leitor = _Leitor(EMAIL)

    codigo, linhas = _rodar(url_banco, *[p.format(n=endereco) for p in posicao], leitor=leitor)

    assert (codigo, linhas) == (CODIGO_USO, [f"Uso inválido: {tipo}", USO])
    capturado = capsys.readouterr()
    textos = ("\n".join(linhas), capturado.out, capturado.err, caplog.text)
    assert not any(endereco.lower() in texto.lower() for texto in textos)
    assert leitor.chamadas == 0
    assert _autorizacao(banco) == NAO_AUTORIZADO


@pytest.mark.parametrize("argv", [["autorizar-email"], ["revogar-email"]])
def test_faltam_argumentos(banco, vesper_id, url_banco, argv):
    _cliente(banco, vesper_id)

    assert _rodar(url_banco, *argv, leitor=_Leitor(EMAIL)) == (
        CODIGO_USO,
        [f"Uso inválido: {_FALTAM_ARGUMENTOS}", USO],
    )


@pytest.mark.parametrize("comando", ["autorizar-email", "revogar-email"])
@pytest.mark.parametrize("cru", [cru for cru, _, _ in MALICIOSOS.values()], ids=list(MALICIOSOS))
def test_id_com_caractere_barrado_e_erro_de_uso_sem_eco(banco, vesper_id, url_banco, comando, cru):
    _cliente(banco, vesper_id)
    leitor = _Leitor(EMAIL)

    codigo, linhas = _rodar(url_banco, comando, "cus_1" + cru, leitor=leitor)

    assert (codigo, linhas) == (CODIGO_USO, [f"Uso inválido: {_ID_FORA_DO_FORMATO}", USO])
    assert leitor.chamadas == 0


def test_leitor_do_terminal_usa_getpass(monkeypatch):
    perguntas: list[str] = []
    monkeypatch.setattr(sys, "stdin", _Terminal())
    monkeypatch.setattr(getpass, "getpass", lambda prompt: perguntas.append(prompt) or "digitado")

    assert cli._ler_email_do_terminal() == "digitado"
    assert perguntas == [PERGUNTA_EMAIL]
    assert PERGUNTA_EMAIL == "E-mail que o cliente autorizou (não aparece na tela): "


def test_executar_le_o_email_pelo_terminal(banco, vesper_id, url_banco, monkeypatch, capsys):
    _cliente(banco, vesper_id)
    _executar_sem_dotenv(monkeypatch)
    monkeypatch.setenv("VESPER_DATABASE_URL", url_banco)
    monkeypatch.setenv("VESPER_AMBIENTE", "sandbox")
    monkeypatch.setenv("ASAAS_API_KEY", chave_falsa("sandbox"))
    monkeypatch.delenv("ASAAS_BASE_URL", raising=False)
    # Nenhuma variável troca o leitor: estas são ignoradas.
    monkeypatch.setenv("VESPER_EMAIL", EMAIL)
    monkeypatch.setenv("EMAIL", EMAIL)
    monkeypatch.setattr(sys, "argv", ["vesper-cobranca", "autorizar-email", "cus_1"])

    # Sem terminal: recusa, mesmo com o e-mail na entrada redirecionada.
    monkeypatch.setattr(sys, "stdin", io.StringIO(EMAIL + "\n"))
    with pytest.raises(SystemExit) as fim:
        cli.executar()
    assert fim.value.code == CODIGO_USO
    assert capsys.readouterr().out.splitlines() == [SEM_TERMINAL]
    assert _autorizacao(banco) == NAO_AUTORIZADO

    # Com terminal: pergunta pelo getpass (sem eco) e autoriza o e-mail digitado.
    perguntas: list[str] = []
    monkeypatch.setattr(sys, "stdin", _Terminal())
    monkeypatch.setattr(getpass, "getpass", lambda prompt: perguntas.append(prompt) or EMAIL)
    with pytest.raises(SystemExit) as fim:
        cli.executar()
    assert fim.value.code == CODIGO_OK
    assert perguntas == [PERGUNTA_EMAIL]
    assert _autorizacao(banco)[:2] == (True, EMAIL)
    assert _sem_endereco(capsys.readouterr().out)
