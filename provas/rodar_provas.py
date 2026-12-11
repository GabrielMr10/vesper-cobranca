"""P1 — prova por mutação manual (vermelho → verde).

Para cada mutante em provas/mutantes/<nome>.patch:
  1. exige árvore limpa (nada modificado fora de provas/saidas);
  2. `git apply --check` e `git apply` do patch (o bug entra no código);
  3. roda cada teste-alvo separadamente: TEM de falhar (vermelho), e SÓ por falha de asserção na
     execução do teste (fase `call`, AssertionError ou pytest.fail) cuja mensagem traz um dos
     `sintomas` declarados para o mutante (o texto que mostra o bug: o envio a mais, a reserva
     perdedora com UniqueViolation, o código 0 no lugar do 2). Saída 0 (passou), 5 (nenhum teste
     coletado), outra que não 1, qualquer falha que não seja asserção (erro de coleta, de fixture,
     de banco, exceção inesperada) e asserção sem o sintoma (um erro de ambiente que o teste
     embrulhou em `assert erros == {}`, a CLI que saiu com 1) NÃO contam como prova. As falhas são
     registradas pelo plugin provas/coletor_de_falhas.py;
  4. roda os `verdes_com_mutante`, se houver: TÊM de passar mesmo com o bug;
  5. `git apply -R` (sempre, em `finally`), e roda os testes de novo: TÊM de passar (verde).
Cada execução de teste roda com bytecode novo: PYTHONPYCACHEPREFIX numa pasta nova e vazia, apagada
no fim, e PYTHONDONTWRITEBYTECODE=1. Sem isso, o Python reaproveitaria o .pyc de uma fonte com o
mesmo tamanho e a mesma hora de modificação (em segundos): um mutante como o 254 → 255, aplicado ou
desfeito no mesmo segundo da versão anterior, faria o teste rodar o código da outra versão.
Saídas completas em provas/saidas/<nome>-vermelho.txt e <nome>-verde.txt; resumo em
provas/saidas/resumo.txt. Cada caractere barrado (exceto tab e quebra de linha) é gravado como
escape (`\\u001b`): a guarda do repositório recusa caractere invisível literal em arquivo
versionado. Termina com código ≠ 0 se qualquer expectativa falhar.

Uso: uv run python provas/rodar_provas.py [nome ...]
"""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from vesper_cobranca.saneamento import barrado, escape

RAIZ = Path(__file__).resolve().parents[1]
MUTANTES_DIR = RAIZ / "provas" / "mutantes"
SAIDAS_DIR = RAIZ / "provas" / "saidas"

PLANEJAMENTO = "tests/integracao/test_planejamento.py"
CONCORRENCIA = "tests/integracao/test_concorrencia.py::test_duas_execucoes_simultaneas_nao_duplicam"
ENVIO = "tests/integracao/test_envio.py"
JANELA = "tests/unit/test_janela.py::test_dentro_da_janela"
JANELA_NA_CLI = "tests/integracao/test_cli_envio.py::test_janela_de_ponta_a_ponta"
CLI_ENVIO = "tests/integracao/test_cli_envio.py"
PORTAO_NUMERO = "tests/unit/test_portoes.py::test_portao_numero_autorizado"
CLI = "tests/integracao/test_cli.py"
LOG = "tests/integracao/test_log_saneado.py"
GUARDA = "tests/guarda/test_texto_versionado.py"
API_ASAAS = "tests/unit/test_api_asaas.py"
IDS_ASAAS = "tests/unit/test_ids_asaas.py"
MODELOS_ASAAS = "tests/unit/test_modelos_asaas.py"
SINCRONIZACAO = "tests/integracao/test_sincronizacao.py"
# Segurança, PR dos ids: os três testes que provam uma camada de cada vez.
IDS_ZERO_REQUISICOES = f"{API_ASAAS}::test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao[barra]"
IDS_CODIFICACAO = f"{API_ASAAS}::test_codificacao_segura_o_id_mesmo_sem_a_validacao[barra]"
IDS_FORA_DO_BANCO = f"{SINCRONIZACAO}::test_id_fora_do_formato_nao_entra_no_banco[barra-cobranca]"
# Os dois testes do "sem eco" na reconsulta: a linha do `enviar` e a decisão da checagem.
IDS_ENVIAR_SEM_O_ID = f"{CLI_ENVIO}::test_id_fora_do_formato_no_banco_nao_consulta_nem_envia[barra]"
IDS_DECISAO_SEM_O_ID = "tests/unit/test_checagem.py::test_id_fora_do_formato_nao_planeja_e_nao_repete_o_id"
CONCORRENCIA_ENVIO = (
    "tests/integracao/test_concorrencia_envio.py::test_duas_execucoes_simultaneas_enviam_uma_vez_cada"
)
WORKFLOWS = "tests/guarda/test_workflows.py::test_workflows_do_repositorio"
HISTORICO_INTEIRO = "tests/guarda/test_workflows.py::test_o_job_que_varre_segredos_baixa_o_historico_inteiro"
IMAGENS_FIXADAS = "tests/guarda/test_imagens_fixadas.py"
CADEIA_CONFERIDA = "tests/guarda/test_cadeia_conferida.py::test_tudo_o_que_esta_fixado_esta_na_conferencia"
YAML_SEGURO = "tests/guarda/test_yaml_seguro.py::test_nenhum_carregamento_inseguro_de_yaml"
EXCECOES_DA_AUDITORIA = "tests/ci/test_excecoes.py"
AUDITORIA = "tests/ci/test_auditar.py"
GITLEAKS = "tests/ci/test_gitleaks.py"
REGRA_DO_ASAAS = "tests/guarda/test_regra_do_asaas.py::test_regra_pega_a_chave"
REGRAS_DE_WORKFLOW = "tests/ci/test_regras_de_workflow.py::test_workflow_ruim_e_apontado"
COMANDOS_DOS_JOBS = "tests/guarda/test_workflows.py::test_os_jobs_rodam_os_comandos_combinados"
# PR do e-mail falso.
ENDERECO = "tests/unit/test_endereco.py"
MIGRACAO_0004 = "tests/integracao/test_migracao_0004.py"
AUTORIZACAO_EMAIL = "tests/integracao/test_autorizacao_email.py"
CLI_AUTORIZACAO_EMAIL = "tests/integracao/test_cli_autorizacao_email.py"
ENVIO_EMAIL = "tests/integracao/test_envio_email.py"
PORTOES_EMAIL = "tests/unit/test_portoes_email.py"
MODELOS_EMAIL = "tests/unit/test_modelos_email.py"
MENSAGEM_EMAIL = "tests/unit/test_mensagem_email.py"
EMAIL_ENVIADO = "Left contains one more item: MensagemEmail()"  # o enviador falso foi chamado
# PR do bytecode velho.
RODAR_PROVAS = "tests/unit/test_rodar_provas.py"
# Produção, parte 1.
CONFIG = "tests/unit/test_config.py"
LOG_JSON = "tests/integracao/test_log_json.py"
PLANEJAR_EM_JSON = f"{LOG_JSON}::test_planejar_em_json_sem_dado_pessoal"
SANEAMENTO = "tests/unit/test_saneamento.py"
MODO = "tests/unit/test_modo_de_saida.py"
ENVIAR_EM_PRODUCAO = f"{CLI_ENVIO}::test_enviar_em_producao_recusa_sem_reservar"
ENVIAR_EM_JSON = f"{LOG_JSON}::test_enviar_recusado_em_json"
PAPEIS = "tests/integracao/test_papeis.py"
NAO_CONSEGUE = f"{PAPEIS}::test_o_sistema_nao_consegue"
MIGRAR = "tests/integracao/test_migrar.py"
NAO_NEGOU = "assert 'nenhum erro' == 'InsufficientPrivilege'"  # o Postgres deixou o sistema fazer
AGENDADOR = "tests/unit/test_agendador.py"
AGENDAR = "tests/integracao/test_agendar.py"
PROCESSO = "tests/integracao/test_processo.py"
DIARIO = "tests/integracao/test_diario.py"
LIMITES = "tests/integracao/test_limites.py"
FILHO_PRESO = f"{PROCESSO}::test_filho_preso_e_morto_no_limite_com_124_e_a_sessao_dele_cai"
GUARDA_DE_PRODUCAO = "tests/guarda/test_producao.py"
NAO_LEVANTOU = "DID NOT RAISE ConfiguracaoInvalida"  # a configuração torta foi aceita



def _para_arquivo(texto: str) -> str:
    """Escape de cada caractere barrado, menos tab e quebra de linha; a barra invertida fica."""
    return "".join(escape(c) if c not in "\t\n" and barrado(c) else c for c in texto)


@dataclass(frozen=True)
class Mutante:
    bug: str
    vermelhos: tuple[str, ...]
    # Cada falha dos vermelhos tem de trazer na mensagem pelo menos um destes textos.
    sintomas: tuple[str, ...]
    verdes_com_mutante: tuple[str, ...] = ()


MUTANTES: dict[str, Mutante] = {
    "ca1-sem-checagem": Mutante(
        "planejar usa a decisão do banco e não chama decidir_com_checagem",
        (f"{PLANEJAMENTO}::test_pagou_entre_sincronizacao_e_checagem_nao_entra_na_lista",),
        ("At index 0 diff: 'pay_1' != 'pay_2'",),  # quem pagou entrou na lista
    ),
    "ca1-regra-cobra-paga": Mutante(
        "a regra usa `status != CANCELADA` no lugar de COBRAVEIS",
        (
            "tests/unit/test_regra.py::test_paga_cancelada_bloqueada_nao_geram_etapa",
            f"{PLANEJAMENTO}::test_pagou_antes_da_sincronizacao_nao_e_consultado",
        ),
        # a regra gerou lembrete para paga/bloqueada; a cobrança paga foi consultada
        ("first extra item: LembreteDoDia(", "Left contains one more item: 'pay_1'"),
        # A checagem tem barreira própria para paga: mesmo com a regra quebrada, não planeja.
        verdes_com_mutante=("tests/unit/test_checagem.py::test_paga_na_checagem_nao_planeja",),
    ),
    "ca3-desconhecido-em-aberto": Mutante(
        "mapear_status devolve EM_ABERTO para status desconhecido ou ausente",
        ("tests/unit/test_status.py::test_desconhecido_ou_ausente_bloqueia_com_alerta",),
        ("Drill down into differing attribute interno",),  # EM_ABERTO no lugar de BLOQUEADA
    ),
    "ca4-sem-restricao-unica": Mutante(
        "sem a UNIQUE (migração + modelo) e INSERT simples no lugar do ON CONFLICT",
        (f"{PLANEJAMENTO}::test_rodar_duas_vezes_nao_duplica",),
        ("Left contains 4 more items",),  # lembretes duplicados
    ),
    "ca4-consulta-depois-insere": Mutante(
        "SELECT-se-existe + INSERT no lugar do ON CONFLICT (restrição mantida)",
        (CONCORRENCIA,),
        # com a UNIQUE mantida não duplica: a execução que perde a corrida quebra na restrição
        ("UniqueViolation",),
        verdes_com_mutante=(f"{PLANEJAMENTO}::test_rodar_duas_vezes_nao_duplica",),
    ),
    "ca4-consulta-depois-insere-sem-restricao": Mutante(
        "SELECT-se-existe + INSERT, e sem a UNIQUE",
        (CONCORRENCIA,),
        ("Left contains",),  # a consulta de duplicados devolve linhas
    ),
    "ca5-data-em-utc": Mutante(
        "hoje_em_sao_paulo usa a data em UTC",
        (
            "tests/unit/test_relogio.py::test_hoje_em_sao_paulo_na_fronteira_do_fuso",
            "tests/integracao/test_cli.py::test_fronteira_do_fuso_de_ponta_a_ponta",
        ),
        ("datetime.date(2026, 3, 11) = hoje_em_sao_paulo(", "assert [] == [('pay_1'"),  # o dia seguinte
    ),
    # ---- Incremento 2: envio ------------------------------------------------------------
    "envio-ca1-sem-autorizacao": Mutante(
        # Incremento 2.1: sem o número na conta, o portão do número barraria o não autorizado.
        "o envio não confere a autorização (flag, opt-out e número), nem no portão nem na reserva "
        "(não autorizado recebe)",
        (f"{ENVIO}::test_cliente_nao_autorizado_nao_recebe",),
        ("Left contains one more item: MensagemWhatsApp(",),  # o enviador foi chamado
        # Os portões em si continuam certos: o bug está em não chamá-los.
        verdes_com_mutante=("tests/unit/test_portoes.py::test_portao_autorizacao", PORTAO_NUMERO),
    ),
    "envio-ca2-janela-ate-20h-inclusive": Mutante(
        "a janela usa `hora <= FIM` (20:00 entra)",
        (JANELA, JANELA_NA_CLI),
        ("where True = dentro_da_janela(", "assert 0 == 2"),  # 20:00 dentro; a CLI enviou (0, não 2)
    ),
    "envio-ca2-janela-em-utc": Mutante(
        "a janela compara a hora do instante sem converter para São Paulo",
        (JANELA, JANELA_NA_CLI),
        # a janela errou o lado; a CLI trocou 0 e 2 (nunca 1, que seria falha de outra coisa)
        ("= dentro_da_janela(", "assert 0 == 2", "assert 2 == 0"),
    ),
    "envio-ca3-sem-consulta": Mutante(
        "o envio não consulta o Asaas: decide com os dados do banco (sem link da fatura)",
        (f"{ENVIO}::test_pagou_depois_do_planejar_nao_recebe",),
        ("('pay_1', 'link_invalido', 'ausente')",),  # sem consulta, sem link: não viu o pagamento
    ),
    "envio-ca3-consulta-ignorada": Mutante(
        "o envio consulta o Asaas mas não aplica portao_checagem (quem pagou recebe)",
        (f"{ENVIO}::test_pagou_depois_do_planejar_nao_recebe",),
        ("Left contains one more item: MensagemWhatsApp(",),  # quem pagou recebeu
    ),
    "envio-ca4-reserva-consulta-depois-insere": Mutante(
        "a reserva faz SELECT em envios e depois INSERT simples (UNIQUE mantida)",
        (CONCORRENCIA_ENVIO,),
        # com a UNIQUE mantida não envia duas vezes: a execução que perde a corrida quebra
        ("UniqueViolation",),
        # Em sequência a reexecução vê o envio anterior: só a concorrência pega o bug.
        verdes_com_mutante=(f"{ENVIO}::test_reexecucao_nao_reenvia",),
    ),
    "envio-ca4-sem-unique": Mutante(
        "sem uq_envios_lembrete (migração e modelo) e INSERT sem ON CONFLICT",
        (CONCORRENCIA_ENVIO,),
        ("': 2} != {'https://sandbox.asaas.com/i/pay_",),  # 2 chamadas ao enviador por lembrete
        verdes_com_mutante=(f"{ENVIO}::test_reexecucao_nao_reenvia",),
    ),
    # ---- Incremento 2.1: a autorização vale só para o número que autorizou --------------------
    "numero-a-portao-so-flag": Mutante(
        "o portão confere só a flag e o opt-out, sem o número autorizado",
        (
            f"{ENVIO}::test_telefone_mudou_depois_da_autorizacao_nao_envia",
            f"{CLI_ENVIO}::test_telefone_mudou_no_asaas_sai_com_1_ate_reautorizar",
        ),
        # A reserva ainda barra, mas como bloqueio legítimo: motivo errado e a CLI sai com 0, não 1
        # (ninguém fica sabendo que precisa reautorizar).
        ("'autorizacao_mudou_antes_da_reserva'", "assert 0 == 1"),
        verdes_com_mutante=(PORTAO_NUMERO,),
    ),
    "numero-b-reserva-sem-numero": Mutante(
        "a reserva não confere se o número autorizado ainda é o destino",
        (f"{ENVIO}::test_numero_autorizado_muda_e_o_telefone_volta_durante_a_execucao_nao_envia",),
        ("Left contains one more item: '+5511999990000'",),  # saiu para um número que já não é o autorizado
        # O portão e a conferência do telefone pegam os outros casos: só a corrida com volta pega este.
        verdes_com_mutante=(
            f"{ENVIO}::test_telefone_mudou_depois_da_autorizacao_nao_envia",
            f"{ENVIO}::test_telefone_muda_durante_a_execucao_nao_envia",
            f"{ENVIO}::test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia",
        ),
    ),
    "numero-c-sem-conferencia-do-numero": Mutante(
        "nem o portão nem a reserva conferem o número autorizado",
        (f"{ENVIO}::test_telefone_mudou_depois_da_autorizacao_nao_envia",),
        ("Left contains one more item: '+5511988887777'",),  # a mensagem foi para o número novo
        verdes_com_mutante=(PORTAO_NUMERO,),
    ),
    "numero-d-reserva-sem-telefone": Mutante(
        "a reserva não confere se o telefone ainda é o texto lido no início",
        (f"{ENVIO}::test_telefone_muda_durante_a_execucao_nao_envia",),
        ("Left contains one more item: '+5511999990000'",),  # saiu para o telefone antigo
        # A reautorização com outro número a conferência do número ainda pega.
        verdes_com_mutante=(f"{ENVIO}::test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia",),
    ),
    # ---- Segurança, PR A: texto vindo de fora nunca chega cru ao terminal, ao log ou ao WhatsApp ----
    "texto-a-saida-sem-saneamento": Mutante(
        "a saída do terminal sem saneamento nas duas camadas (_texto só junta espaços, _escrever escreve cru)",
        (f"{CLI}::test_nome_externo_sai_marcado[achado]",),
        ("\\x1b[2J",),  # o ESC cru do nome chegou à saída
        # O módulo continua certo: só o teste de ponta a ponta pega a saída que não o usa.
        verdes_com_mutante=("tests/unit/test_saneamento.py::test_para_terminal",),
    ),
    "texto-b-parametro-sem-categorias": Mutante(
        "validar_parametro sem a checagem das categorias barradas",
        (f"{ENVIO}::test_nome_com_caractere_proibido_nao_envia_nem_reserva[achado]",),
        ("Left contains one more item: MensagemWhatsApp(",),  # a mensagem saiu com o ESC no nome
        # As checagens de antes (quebra de linha, tab, espaços) continuam.
        verdes_com_mutante=(f"{ENVIO}::test_nome_com_quebra_de_linha_nao_envia",),
    ),
    "texto-c-sem-limite-do-corpo": Mutante(
        "_processar sem o portão do corpo montado (1024 unidades UTF-16)",
        (f"{ENVIO}::test_corpo_acima_do_limite_nao_envia_nem_reserva[acima]",),
        ("Left contains one more item: MensagemWhatsApp(",),  # o corpo de 1025 unidades saiu
        # O portão continua certo: só o teste do envio pega a orquestração que não o chama.
        verdes_com_mutante=("tests/unit/test_portoes.py::test_portao_corpo",),
    ),
    "texto-d-log-sem-saneamento": Mutante(
        "FormatoDeLogSaneado formata o registro original, sem juntar espaços nem escapar a linha",
        (f"{LOG}::test_linhas_de_log_saem_escapadas[achado]",),
        # O ESC de verdade (não o texto "\\x1b"): o diff de strings do pytest mostra a linha de log
        # como ela é, e o ESC cru do id chegou a ela.
        ("\x1b[2J",),
        # O terminal tem as próprias camadas: continua marcado.
        verdes_com_mutante=(f"{CLI}::test_nome_externo_sai_marcado[achado]",),
    ),
    "texto-e-guarda-desligada": Mutante(
        "a guarda do repositório nunca acha caractere barrado (conteúdo e nome)",
        (f"{GUARDA}::test_guarda_aponta_arquivo_linha_e_codigo",),
        ("Right contains one more item: 'a.md:2:5: U+202E'",),  # o U+202E literal passou
        # Sem o repositório de teste em tmp_path, a guarda desligada passaria despercebida.
        verdes_com_mutante=(f"{GUARDA}::test_repositorio_sem_caractere_invisivel_literal",),
    ),
    # Segurança, PR dos ids. O id ruim dos alvos é `pay_Mq7Zx9Kd/x` (o marcador e uma barra).
    "ids-a-sincronizacao-sem-validacao": Mutante(
        "cliente_de_json e cobranca_de_json sem a conferência do formato do id e do customer",
        (IDS_FORA_DO_BANCO,),
        ("Left contains one more item: 'pay_Mq7Zx9Kd/x'",),  # o id fora do formato entrou no banco
        # A reconsulta tem a validação própria: continua sem fazer requisição.
        verdes_com_mutante=(IDS_ZERO_REQUISICOES,),
    ),
    "ids-b-reconsulta-sem-validacao": Mutante(
        "obter_cobranca sem a conferência do id antes de montar a URL",
        (IDS_ZERO_REQUISICOES,),
        # a requisição saiu (codificada, porque a segunda camada continua)
        ("Left contains one more item: b'/v3/payments/pay_Mq7Zx9Kd%2Fx'",),
        # As outras duas camadas continuam de pé: a codificação e a validação da sincronização.
        verdes_com_mutante=(IDS_CODIFICACAO, IDS_FORA_DO_BANCO),
    ),
    "ids-c-sem-codificacao": Mutante(
        'obter_cobranca monta f"payments/{asaas_id}", sem segmento_de_caminho',
        (IDS_CODIFICACAO,),
        # com a validação desligada pelo teste, o caminho cru chegou ao transporte
        ("At index 0 diff: b'/v3/payments/pay_Mq7Zx9Kd/x' != b'/v3/payments/pay_Mq7Zx9Kd%2Fx'",),
        # A validação continua: com ela ligada, nenhuma requisição sai.
        verdes_com_mutante=(IDS_ZERO_REQUISICOES,),
    ),
    "ids-d-match-com-cifrao": Mutante(
        "os dois padrões com `$` no fim e `match` no lugar de `fullmatch`",
        (f"{IDS_ASAAS}::test_cuidados_da_regex[cifrao]",),
        ("id_de_cobranca_valido(('pay_' + '1\\n'))",),  # o id com quebra de linha no fim foi aceito
        verdes_com_mutante=(f"{IDS_ASAAS}::test_cuidados_da_regex[w_acento]",),
    ),
    "ids-e-w-no-lugar-da-classe": Mutante(
        r"`\w` no lugar de `[A-Za-z0-9_]` nos dois padrões",
        (f"{IDS_ASAAS}::test_cuidados_da_regex[w_acento]",),
        ("id_de_cobranca_valido(('pay_' + 'é'))",),  # a letra acentuada foi aceita
        verdes_com_mutante=(f"{IDS_ASAAS}::test_cuidados_da_regex[cifrao]",),
    ),
    "ids-f-limite-65": Mutante(
        "`{1,65}` no lugar de `{1,64}` nos dois padrões",
        (f"{IDS_ASAAS}::test_limite[sessenta_e_cinco]",),
        ("id_de_cobranca_valido(('pay_' + '" + "a" * 65 + "'))",),  # 65 caracteres foram aceitos
        verdes_com_mutante=(f"{IDS_ASAAS}::test_limite[sessenta_e_quatro]",),
    ),
    "ids-g-ignorecase": Mutante(
        "re.IGNORECASE nos dois padrões",
        (f"{IDS_ASAAS}::test_prefixo_e_sensivel_a_maiusculas[prefixo_maiusculo]",),
        ("id_de_cobranca_valido('PAY_1')",),  # o prefixo maiúsculo foi aceito
        verdes_com_mutante=(f"{IDS_ASAAS}::test_cuidados_da_regex[w_acento]",),
    ),
    "ids-h-rejeitado-com-id-bruto": Mutante(
        "_listar põe o id bruto do registro no Rejeitado, esteja ou não no formato",
        (f"{API_ASAAS}::test_id_fora_do_formato_vira_rejeitado_sem_o_id[barra-cobranca]",),
        (
            "At index 0 diff: Rejeitado(asaas_id='pay_Mq7Zx9Kd/x', motivo='id fora do formato') "
            "!= Rejeitado(asaas_id=None, motivo='id fora do formato')",
        ),
        # O modelo continua rejeitando o registro; o que voltou foi o eco do id.
        verdes_com_mutante=(f"{MODELOS_ASAAS}::test_cobranca_com_id_fora_do_formato_e_rejeitada[barra]",),
    ),
    "ids-i-eco-na-reconsulta": Mutante(
        "enviar_lembretes usa sempre o id do lembrete, também quando a reconsulta o recusou",
        (IDS_ENVIAR_SEM_O_ID,),
        # a linha do lembrete saiu com o id recusado no lugar do `-`
        ("| pay_Mq7Zx9Kd/x | D0 | id_fora_do_formato | -' != '",),
        # A recusa continua (nenhuma requisição sai), e a decisão da checagem continua sem o id.
        verdes_com_mutante=(IDS_ZERO_REQUISICOES, IDS_DECISAO_SEM_O_ID),
    ),
    # Revisão final: o `ids-i` do plano juntava este bug ao de cima, e o alvo dele só provava o
    # de cima (só com este, a linha do `enviar` continua com o `-`). Cada bug ficou com o seu
    # mutante.
    "ids-j-eco-na-decisao": Mutante(
        "a checagem passa o id recusado a _nao_planejar: a Decisao e o log da checagem o repetem",
        (IDS_DECISAO_SEM_O_ID,),
        ("asaas_id: 'pay_Mq7Zx9Kd/x' != None",),  # a decisão voltou com o id recusado
        # A orquestração segura o eco sozinha: a linha do `enviar` continua com o `-`. E nenhuma
        # requisição sai.
        verdes_com_mutante=(IDS_ENVIAR_SEM_O_ID, IDS_ZERO_REQUISICOES),
    ),
    # --- Segurança do CI e das dependências: cada trava da guarda tem o seu mutante.
    "ci-a-action-por-tag": Mutante(
        "no job testes, o checkout volta a ser fixado por tag (actions/checkout@v7)",
        (f"{WORKFLOWS}[uses_por_sha]",),
        ("ci.yml: uses fora do padrão (SHA de 40 caracteres e a tag no comentário): actions/checkout@v7",),
        verdes_com_mutante=(f"{WORKFLOWS}[permissions]",),  # a regra do token não olha a referência
    ),
    "ci-b-sem-permissions": Mutante(
        "o bloco permissions sai do topo do workflow: o token volta ao padrão do repositório",
        (f"{WORKFLOWS}[permissions]",),
        ("ci.yml: permissions ausente no topo",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-c-pull-request-target": Mutante(
        "o workflow passa a rodar também em pull_request_target",
        (f"{WORKFLOWS}[gatilhos]",),
        ("ci.yml: gatilho não permitido: pull_request_target",),
        verdes_com_mutante=(f"{WORKFLOWS}[permissions]",),
    ),
    "ci-d-github-event-no-run": Mutante(
        "um passo interpola github.event.pull_request.title dentro de run: (injeção de script)",
        (f"{WORKFLOWS}[run_sem_expressao]",),
        ("ci.yml: expressão ${{ }} dentro de run (job testes, passo 3)",),
        verdes_com_mutante=(f"{WORKFLOWS}[gatilhos]",),
    ),
    "ci-e-job-com-escrita": Mutante(
        "o job testes pede contents: write",
        (f"{WORKFLOWS}[permissions]",),
        ("ci.yml: job testes com permissão de escrita (contents: write)",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-f-checkout-com-credencial": Mutante(
        "o checkout do job testes perde o persist-credentials: false e deixa o token no disco",
        (f"{WORKFLOWS}[checkout_sem_credencial]",),
        ("ci.yml: checkout sem persist-credentials: false (job testes, passo 1)",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-g-uv-sem-versao": Mutante(
        "o setup-uv do job testes perde a versão do uv e passa a instalar a mais nova",
        (f"{WORKFLOWS}[uv_fixado]",),
        ("ci.yml: setup-uv sem versão exata do uv (job testes, passo 2)",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-h-postgres-do-ci-sem-digest": Mutante(
        "a imagem do Postgres do CI volta a ser só a tag",
        (f"{WORKFLOWS}[imagens_por_digest]",),
        ("ci.yml: imagem sem tag e digest: postgres:17.12",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-i-compose-sem-digest": Mutante(
        "a imagem do Postgres do docker-compose.yml volta a ser só a tag",
        (f"{IMAGENS_FIXADAS}::test_compose_so_tem_imagem_por_digest",),
        ("docker-compose.yml: imagem sem tag e digest: postgres:17.12",),
        verdes_com_mutante=(f"{IMAGENS_FIXADAS}::test_dockerfile_so_tem_imagem_por_digest",),
    ),
    "ci-j-dockerfile-sem-digest": Mutante(
        "o FROM do Dockerfile do mutmut volta a ser só a tag",
        (f"{IMAGENS_FIXADAS}::test_dockerfile_so_tem_imagem_por_digest",),
        ("provas/mutmut/Dockerfile: imagem sem tag e digest: python:3.13.18-slim",),
        verdes_com_mutante=(f"{IMAGENS_FIXADAS}::test_compose_so_tem_imagem_por_digest",),
    ),
    "ci-k-uv-do-dockerfile-sem-digest": Mutante(
        "a imagem do uv no COPY --from= do Dockerfile volta a ser só a tag",
        (f"{IMAGENS_FIXADAS}::test_dockerfile_so_tem_imagem_por_digest",),
        ("provas/mutmut/Dockerfile: imagem sem tag e digest: ghcr.io/astral-sh/uv:0.13.13",),
        # A versão do uv continua a mesma do CI: só o digest saiu.
        verdes_com_mutante=(f"{IMAGENS_FIXADAS}::test_uv_do_ci_e_do_dockerfile_sao_a_mesma_versao",),
    ),
    "ci-l-sha-nao-conferido": Mutante(
        "o SHA do checkout do job testes muda sem a conferência ser rodada de novo",
        (CADEIA_CONFERIDA,),
        ("sem conferência: action actions/checkout v7.0.1 3d3c42e5aac5ba805825da76410c181273ba90b2",),
        # O SHA trocado continua com 40 caracteres: só a guarda cruzada vê que ninguém o conferiu.
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-m-action-fora-da-lista": Mutante(
        "entra um passo com uma action de outro dono, fixada por SHA e com a tag no comentário",
        (f"{WORKFLOWS}[actions_permitidas]",),
        ("ci.yml: action fora da lista permitida: outro-dono/outra-action",),
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),  # o formato está certo: só a lista barra
    ),
    "ci-n-yaml-load": Mutante(
        "ci/workflows.py troca yaml.safe_load por yaml.load com o Loader passado à mão",
        (YAML_SEGURO,),
        ("ci/workflows.py: linha 50: yaml.load",),
        # Com o SafeLoader o comportamento não muda: só a guarda do YAML seguro fica vermelha.
        verdes_com_mutante=(f"{WORKFLOWS}[uses_por_sha]",),
    ),
    "ci-o-excecao-vencida-aceita": Mutante(
        "a comparação da validade é invertida: exceção vencida deixa de reprovar",
        (f"{EXCECOES_DA_AUDITORIA}::test_excecao_vencida_reprova",),
        ("Right contains one more item: 'exceção vencida: PYSEC-2019-179 (flask), validade 2026-12-31'",),
        verdes_com_mutante=(f"{EXCECOES_DA_AUDITORIA}::test_excecao_boa_e_lida",),
    ),
    "ci-p-excecao-sem-justificativa": Mutante(
        "justificativa sai dos campos obrigatórios: exceção sem justificativa é aceita",
        (f"{EXCECOES_DA_AUDITORIA}::test_excecao_sem_justificativa_e_recusada",),
        ("assert None == 'exceção 1: campo faltando: justificativa'",),  # leu sem recusar
        verdes_com_mutante=(f"{EXCECOES_DA_AUDITORIA}::test_excecao_vencida_reprova",),
    ),
    "ci-q-achado-ignorado": Mutante(
        "a auditoria deixa de pôr no resultado as vulnerabilidades sem exceção",
        (f"{AUDITORIA}::test_vulnerabilidade_sem_excecao_reprova",),
        # código 0 e "auditoria aprovada" no lugar do código 1 com a vulnerabilidade
        ("assert (0, ['auditor...ções em uso']) == (1, ['vulnera...a reprovada'])",),
        verdes_com_mutante=(f"{AUDITORIA}::test_lock_limpo_aprova",),
    ),
    "ci-r-gitleaks-sem-sha256": Mutante(
        "conferir_sha256 devolve sem comparar: qualquer arquivo baixado é instalado",
        (f"{GITLEAKS}::test_arquivo_com_outro_sha256_e_recusado",),
        ("assert None == 'HashDiferente: SHA-256 diferente do versionado'",),  # instalou sem recusar
        verdes_com_mutante=(f"{GITLEAKS}::test_sha256_certo_passa",),
    ),
    "ci-s-varredura-sem-redact": Mutante(
        "o comando da varredura perde o --redact: um achado sairia em claro no log do CI",
        (f"{GITLEAKS}::test_comando_da_varredura",),
        ("At index 4 diff: '--no-banner' != '--redact'",),
        verdes_com_mutante=(f"{GITLEAKS}::test_endereco_e_o_release_oficial",),
    ),
    "ci-t-regra-do-asaas-so-producao": Mutante(
        "a regra do Asaas no .gitleaks.toml passa a pegar só a chave de produção",
        (f"{REGRA_DO_ASAAS}[sandbox]",),
        ("a regra não pegou a chave de sandbox",),
        verdes_com_mutante=(f"{REGRA_DO_ASAAS}[producao]",),
    ),
    "ci-u-historico-raso": Mutante(
        "o checkout do job segredos perde o fetch-depth: 0: a varredura só veria o último commit",
        (HISTORICO_INTEIRO,),
        ("checkout do job segredos sem fetch-depth: 0",),
        verdes_com_mutante=(f"{WORKFLOWS}[checkout_sem_credencial]",),
    ),
    # O vazamento de verdade veio do aviso do docker compose, que imprime a chave sem o `$`.
    "ci-v-regra-do-asaas-exige-cifrao": Mutante(
        "a regra do Asaas volta a exigir o $ do começo da chave",
        (f"{REGRA_DO_ASAAS}[sandbox_sem_cifrao]",),
        ("a regra não pegou a chave de sandbox_sem_cifrao",),
        verdes_com_mutante=(f"{REGRA_DO_ASAAS}[sandbox]",),  # com o $, a chave continua sendo pega
    ),
    # --- Revisão final: cada trava acrescentada na passada de correção tem o seu mutante.
    "ci-w-uses-so-pela-contagem": Mutante(
        "a regra uses_por_sha volta a só contar: um uses escondido e uma linha-isca dão a mesma contagem",
        (f"{REGRAS_DE_WORKFLOW}[uses_por_sha-escondido_com_isca_no_env]",),
        ("AssertionError: []",),  # a regra não achou nada no workflow com o uses escondido
        # Com contagens diferentes, só contar ainda pega.
        verdes_com_mutante=(f"{REGRAS_DE_WORKFLOW}[uses_por_sha-em_linha]",),
    ),
    "ci-x-auditoria-que-nao-reprova": Mutante(
        "o passo da auditoria ganha um || true: o job fica verde com vulnerabilidade",
        (COMANDOS_DOS_JOBS,),
        ("os comandos dos jobs mudaram: confira se alguma trava foi desligada",),
        verdes_com_mutante=(f"{WORKFLOWS}[run_sem_expressao]",),  # o comando não tem ${{ }}
    ),
    "ci-y-relatorio-incompleto-aceito": Mutante(
        "a auditoria deixa de conferir se o relatório traz todos os pacotes pedidos",
        (f"{AUDITORIA}::test_relatorio_incompleto_reprova",),
        ("assert (0, ['auditor...ções em uso']) == (1, ['auditor...traz: flask'])",),
        verdes_com_mutante=(f"{AUDITORIA}::test_pacote_pulado_reprova",),
    ),
    "ci-z-regra-do-asaas-so-minusculas": Mutante(
        "a classe do corpo na regra do Asaas fica só com minúsculas, dígitos e _: a chave em base64 escapa",
        (f"{REGRA_DO_ASAAS}[sandbox]",),
        ("a regra não pegou a chave de sandbox",),
        # O limite de 16 caracteres é medido com um corpo só de minúsculas: continua certo.
        verdes_com_mutante=("tests/guarda/test_regra_do_asaas.py::test_o_corpo_precisa_de_16_caracteres[sem_cifrao]",),
    ),
    "ci-aa-varredura-que-nao-reprova": Mutante(
        "o passo da varredura ganha continue-on-error: true: um segredo achado não reprova o CI",
        (f"{WORKFLOWS}[sem_desligamento]",),
        ("ci.yml: passo com continue-on-error (job segredos, passo 4)",),
        verdes_com_mutante=(HISTORICO_INTEIRO,),  # o checkout continua com o histórico inteiro
    ),
    # PR feat/ci-frozen-e-gitleaks.
    "ci-ab-testes-sem-frozen": Mutante(
        "o job testes volta a rodar uv run pytest sem --frozen: o uv pode resolver as dependências de novo no CI",
        (COMANDOS_DOS_JOBS,),
        ("os comandos dos jobs mudaram: confira se alguma trava foi desligada",),
        verdes_com_mutante=(f"{WORKFLOWS}[run_sem_expressao]",),  # o comando não tem ${{ }}
    ),
    "ci-ac-chave-sem-cifrao-nao-conferida": Mutante(
        "a prova da regra volta a procurar a chave inteira: a forma com $ impressa sem ele passa (M8)",
        (f"{GITLEAKS}::test_chave_com_cifrao_impressa_sem_ele_reprova[sandbox-saida-sem_cifrao]",),
        ("assert (0, ['regra a...da redigida']) == (1, ['a saída...ve em claro'])",),
        verdes_com_mutante=(f"{GITLEAKS}::test_chave_em_claro_reprova",),  # a chave inteira ainda é pega
    ),
    "ci-ad-varredura-sem-merges": Mutante(
        "a varredura perde o --diff-merges=first-parent: o que entra só num commit de merge não é varrido (M19)",
        (f"{GITLEAKS}::test_comando_da_varredura",),
        ("At index 6 diff: '--log-opts=--all' != '--log-opts=--all --diff-merges=first-parent'",),
        verdes_com_mutante=(f"{GITLEAKS}::test_na_prova_uma_chave_so_entra_pelo_commit_de_merge",),
    ),
    "ci-ae-varredura-aprova-erro-do-git": Mutante(
        "o varrer volta a confiar só no código e no relatório: com o git recusando a opção, 0 commits varridos passam",
        (f"{GITLEAKS}::test_varrer_reprova_quando_o_git_recusa_a_opcao",),
        ("assert (0, 'varredur...enhum achado') == (1, 'varredur... o histórico')",),
        verdes_com_mutante=(f"{GITLEAKS}::test_achado_sai_mesmo_com_erro_na_saida",),  # o achado ainda reprova
    ),
    # PR do e-mail falso: a regra do endereço. O sintoma traz o id do caso, nunca o valor.
    "email-a-match-com-cifrao": Mutante(
        "`match` com `$` no fim no lugar de `fullmatch` na regra do endereço",
        (f"{ENDERECO}::test_endereco_recusado[lf]",),
        ("endereço aceito no caso lf",),  # o LF no fim passou pelo `$`
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_recusado[cr]",),
    ),
    "email-b-w-na-parte-local": Mutante(
        r"`\w` no lugar de `[A-Za-z0-9_]` na parte local",
        (f"{ENDERECO}::test_endereco_recusado[local_com_acento]",),
        ("endereço aceito no caso local_com_acento",),
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[sublinhado_hifen_digito]",),
    ),
    "email-c-ignorecase": Mutante(
        "re.IGNORECASE no padrão do endereço",
        (f"{ENDERECO}::test_endereco_recusado[kelvin]",),
        ("endereço aceito no caso kelvin",),  # o sinal de kelvin casou com o k
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[maiusculas]",),
    ),
    "email-d-local-65": Mutante(
        "limite da parte local em 65 no lugar de 64",
        (f"{ENDERECO}::test_endereco_recusado[local_65]",),
        ("endereço aceito no caso local_65",),
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[local_64]",),
    ),
    "email-e-total-255": Mutante(
        "limite do endereço em 255 no lugar de 254",
        (f"{ENDERECO}::test_endereco_recusado[total_255]",),
        ("endereço aceito no caso total_255",),
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[total_254]",),
    ),
    "email-f-aceita-punycode": Mutante(
        "a regra deixa de recusar rótulo de domínio em punycode (xn--)",
        (f"{ENDERECO}::test_endereco_recusado[punycode]",),
        ("endereço aceito no caso punycode",),
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[rotulo_63]",),
    ),
    "email-g-dominio-sem-minusculas": Mutante(
        "o domínio sai como veio, sem ir para minúsculas",
        (f"{ENDERECO}::test_dominio_vai_para_minusculas",),
        ("assert 'Ana@Example.COM' == 'Ana@example.com'",),
        verdes_com_mutante=(f"{ENDERECO}::test_parte_local_nao_muda",),
    ),
    "email-h-ponto-solto": Mutante(
        "o ponto entra na classe da parte local: ponto duplo, no começo e no fim passam",
        (f"{ENDERECO}::test_endereco_recusado[ponto_duplo]",),
        ("endereço aceito no caso ponto_duplo",),
        verdes_com_mutante=(f"{ENDERECO}::test_endereco_aceito[ponto]",),
    ),
    # A migração 0004: o banco recusa sozinho o que o Python recusa.
    "email-i-sem-check-de-formato": Mutante(
        "o CHECK do formato do endereço autorizado vira `true`",
        (f"{MIGRACAO_0004}::test_endereco_fora_do_formato_e_recusado[dominio_maiusculo]",),
        ("DID NOT RAISE IntegrityError",),
        verdes_com_mutante=(f"{MIGRACAO_0004}::test_estado_incoerente_e_recusado[flag_sem_endereco]",),
    ),
    "email-j-check-de-coerencia-frouxo": Mutante(
        "o CHECK de coerência deixa de exigir o endereço quando a flag é verdadeira",
        (f"{MIGRACAO_0004}::test_estado_incoerente_e_recusado[flag_sem_endereco]",),
        ("DID NOT RAISE IntegrityError",),
        verdes_com_mutante=(f"{MIGRACAO_0004}::test_endereco_fora_do_formato_e_recusado[dominio_maiusculo]",),
    ),
    # A autorização de e-mail.
    "email-k-autoriza-sem-comparar": Mutante(
        "autorizar_email não compara o digitado com o e-mail do banco",
        (f"{AUTORIZACAO_EMAIL}::test_email_diferente_e_recusado",),
        ("DID NOT RAISE EmailRecusado",),
        verdes_com_mutante=(f"{AUTORIZACAO_EMAIL}::test_mesmo_endereco_mantem_a_data",),
    ),
    "email-l-reautorizacao-mantem-o-antigo": Mutante(
        "reautorizar com outro endereço mantém o endereço e a data antigos",
        (f"{AUTORIZACAO_EMAIL}::test_reautorizar_com_outro_endereco_e_consentimento_novo",),
        (
            "situacao: <SituacaoEmail.MESMO_ENDERECO: 'mesmo_endereco'> "
            "!= <SituacaoEmail.OUTRO_ENDERECO: 'outro_endereco'>",
        ),
        verdes_com_mutante=(f"{AUTORIZACAO_EMAIL}::test_mesmo_endereco_mantem_a_data",),
    ),
    "email-m-sem-releitura": Mutante(
        "autorizar_email compara com o e-mail lido antes da pergunta, sem reler sob trava",
        (f"{CLI_AUTORIZACAO_EMAIL}::test_email_mudou_enquanto_o_operador_digitava",),
        ("assert (0, ['Cliente.../Sao_Paulo)']) == (2, ['O e-mai... Nada mudou'])",),  # autorizou o antigo
        verdes_com_mutante=(f"{AUTORIZACAO_EMAIL}::test_email_diferente_e_recusado",),
    ),
    # O envio de e-mail: os portões e a reserva.
    "email-n-sem-autorizacao": Mutante(
        "o envio de e-mail não confere a autorização (flag, opt-out e endereço), nem no portão nem "
        "na reserva (não autorizado recebe)",
        (f"{ENVIO_EMAIL}::test_nao_autorizado_nao_recebe",),
        (EMAIL_ENVIADO,),
        # Os portões em si continuam certos: o bug está em não chamá-los.
        verdes_com_mutante=(
            f"{PORTOES_EMAIL}::test_portao_autorizacao_email",
            f"{PORTOES_EMAIL}::test_portao_endereco_autorizado",
        ),
    ),
    "email-o-optout-ignorado": Mutante(
        "o opt-out de e-mail é ignorado no portão e na reserva",
        (f"{ENVIO_EMAIL}::test_optout_email_nao_recebe_mesmo_autorizado",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(f"{PORTOES_EMAIL}::test_portao_autorizacao_email",),
    ),
    "email-p-sem-conferencia-do-endereco": Mutante(
        "o envio não compara o e-mail de hoje com o endereço autorizado, nem no portão nem na reserva",
        (f"{ENVIO_EMAIL}::test_email_mudou_depois_da_autorizacao_nao_envia",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(f"{PORTOES_EMAIL}::test_portao_endereco_autorizado",),
    ),
    "email-q-reserva-sem-endereco-autorizado": Mutante(
        "a reserva não confere o endereço autorizado, só o portão",
        (f"{ENVIO_EMAIL}::test_endereco_autorizado_muda_e_o_email_volta_durante_a_execucao_nao_envia",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(
            f"{PORTOES_EMAIL}::test_portao_endereco_autorizado",
            f"{ENVIO_EMAIL}::test_email_mudou_depois_da_autorizacao_nao_envia",
            f"{ENVIO_EMAIL}::test_email_muda_durante_a_execucao_nao_envia",
        ),
    ),
    "email-r-reserva-sem-email-lido": Mutante(
        "a reserva não confere que o e-mail do cliente ainda é o lido na seleção",
        (f"{ENVIO_EMAIL}::test_email_muda_durante_a_execucao_nao_envia",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(
            f"{PORTOES_EMAIL}::test_portao_endereco_autorizado",
            f"{ENVIO_EMAIL}::test_email_mudou_depois_da_autorizacao_nao_envia",
            f"{ENVIO_EMAIL}::test_reautorizado_com_outro_endereco_durante_a_execucao_nao_envia",
        ),
    ),
    "email-s-reconsulta-ignorada": Mutante(
        "o envio de e-mail consulta o Asaas e ignora a decisão (paga recebe)",
        (f"{ENVIO_EMAIL}::test_pagou_depois_do_planejar_nao_recebe",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(f"{PORTOES_EMAIL}::test_portao_checagem_email",),
    ),
    "email-t-checagem-do-whatsapp": Mutante(
        "o portão da checagem do e-mail procura o lembrete do canal WhatsApp",
        (f"{ENVIO_EMAIL}::test_autorizado_recebe_a_mensagem_exata",),
        ("motivo='etapa_mudou', detalhe='vencimento=2026-03-10'",),  # o lembrete certo foi barrado
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_pagou_depois_do_planejar_nao_recebe",),
    ),
    "email-u-sem-janela-no-comeco": Mutante(
        "o envio de e-mail não confere a janela no começo",
        (f"{ENVIO_EMAIL}::test_fora_da_janela_no_inicio_nao_consulta_nem_envia[20:00]",),
        ("DID NOT RAISE ForaDaJanela",),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_janela_que_fecha_no_meio",),
    ),
    "email-v-sem-janela-antes-da-reserva": Mutante(
        "o envio de e-mail não confere a janela de novo antes de cada reserva",
        (f"{ENVIO_EMAIL}::test_janela_que_fecha_no_meio",),
        ("assert ['pay_1', 'pay_2'] == ['pay_1']",),  # o segundo saiu depois das 20h
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_fora_da_janela_no_inicio_nao_consulta_nem_envia[20:00]",),
    ),
    "email-w-reserva-sem-status": Mutante(
        "a reserva do e-mail não confere que o lembrete ainda está planejado",
        (f"{ENVIO_EMAIL}::test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_reexecucao_nao_reenvia",),
    ),
    "email-x-reserva-sem-on-conflict": Mutante(
        "a reserva do e-mail sem ON CONFLICT DO NOTHING: a corrida vira erro",
        (f"{ENVIO_EMAIL}::test_reservado_por_outra_execucao_entre_selecao_e_reserva",),
        ("a corrida virou erro: IntegrityError",),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_reexecucao_nao_reenvia",),
    ),
    "email-y-sem-envio-anterior": Mutante(
        "o envio de e-mail não olha o envio anterior: o pendente deixado por uma queda é tentado de novo",
        (f"{ENVIO_EMAIL}::test_pendente_deixado_por_queda_nao_e_reenviado",),
        (
            "At index 0 diff: ('pay_1', 'reservado_por_outra_execucao', None) "
            "!= ('pay_1', 'pendente_sem_confirmacao', None)",
        ),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_reservado_por_outra_execucao_entre_selecao_e_reserva",),
    ),
    "email-z-lembrete-de-outro-dia": Mutante(
        "a seleção do e-mail pega lembretes planejados de outros dias",
        (f"{ENVIO_EMAIL}::test_lembrete_de_dia_anterior_nao_e_enviado",),
        ("first extra item: NaoEnviado(lembrete_id=3, cobranca_asaas_id='pay_ontem'",),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_autorizado_recebe_a_mensagem_exata",),
    ),
    # O remetente, o link e o nome.
    "email-aa-remetente-depois-da-reserva": Mutante(
        "a falta de remetente é conferida depois da reserva: o lembrete fica pendente e não sai mais",
        (f"{ENVIO_EMAIL}::test_sem_remetente_nada_reserva_e_depois_envia",),
        ("Left contains one more item: ('pay_1', 1, 'email', 'email_vencimento_hoje', 'pendente', None",),
        verdes_com_mutante=(f"{PORTOES_EMAIL}::test_portao_remetente_nao_configurado",),
    ),
    "email-ab-remetente-sem-validacao": Mutante(
        "portao_remetente devolve o remetente sem passar pela regra do endereço",
        (f"{ENVIO_EMAIL}::test_remetente_invalido_nao_envia[lista_virgula]",),
        # A segunda conferência, na montagem, ainda barra; o motivo é que fica errado.
        ("At index 0 diff: ('pay_1', 'mensagem_invalida', 'remetente') != ('pay_1', 'remetente_invalido', None)",),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_sem_remetente_nada_reserva_e_depois_envia",),
    ),
    "email-ac-link-sem-validacao": Mutante(
        "o envio de e-mail não passa o link pelo portão do domínio",
        (f"{ENVIO_EMAIL}::test_link_ausente_ou_fora_do_dominio_nao_envia[outro_host]",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=("tests/unit/test_portoes.py::test_portao_link",),
    ),
    "email-ad-nome-sem-validacao": Mutante(
        "escolher_nome não chama a validação do WhatsApp (o caractere de controle vai ao corpo)",
        (f"{ENVIO_EMAIL}::test_nome_com_caractere_proibido_nao_envia_nem_reserva[rlo]",),
        (EMAIL_ENVIADO,),
        verdes_com_mutante=(f"{ENVIO}::test_nome_com_caractere_proibido_nao_envia_nem_reserva[rlo]",),
    ),
    "email-ae-nome-com-cara-de-link": Mutante(
        "escolher_nome deixa de trocar o nome com cara de link pela saudação genérica",
        (f"{MODELOS_EMAIL}::test_nome_que_parece_link_vira_generico[https]",),
        ("nome com cara de link na saudação, caso https",),
        verdes_com_mutante=(f"{MODELOS_EMAIL}::test_limite_do_nome",),
    ),
    "email-af-nome-sem-limite": Mutante(
        "escolher_nome sem o limite de 100 caracteres",
        (f"{MODELOS_EMAIL}::test_limite_do_nome",),
        ("= escolher_nome(('a' * 101))",),
        verdes_com_mutante=(f"{MODELOS_EMAIL}::test_nome_que_parece_link_vira_generico[https]",),
    ),
    "email-ag-nome-no-assunto": Mutante(
        "o nome do cliente entra no assunto",
        (f"{ENVIO_EMAIL}::test_autorizado_recebe_a_mensagem_exata",),
        ("+ Cliente Teste: Sua fatura da Vesper de R$ 100,00 vence hoje, 10/03/2026",),
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_cabecalhos_exatos",),
    ),
    # A montagem da mensagem.
    "email-ah-nome-no-to": Mutante(
        "o To leva um nome de exibição junto do endereço",
        (f"{MENSAGEM_EMAIL}::test_to_e_o_endereco_sem_nome",),
        ("At index 0 diff: 'Cliente' != ''",),
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_date_vem_do_relogio",),
    ),
    "email-ai-message-id-com-make-msgid": Mutante(
        "o Message-ID volta a ser make_msgid() sem domínio (consulta o nome da máquina)",
        (f"{MENSAGEM_EMAIL}::test_montagem_nao_consulta_nome_de_maquina",),
        ("a montagem chamou socket.getfqdn",),
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_corpo_e_texto_puro",),
    ),
    "email-aj-message-id-fixo": Mutante(
        "o Message-ID usa um número fixo no lugar do aleatório",
        (f"{MENSAGEM_EMAIL}::test_dois_envios_tem_message_id_diferentes",),
        (
            "assert '<00000000000000000000000000000000@vesper.example>' "
            "!= '<00000000000000000000000000000000@vesper.example>'",
        ),
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_message_id_no_formato",),
    ),
    "email-ak-date-sem-o-relogio": Mutante(
        "o Date vem do relógio da máquina, não do relógio injetado",
        (f"{MENSAGEM_EMAIL}::test_date_vem_do_relogio",),
        ("- Tue, 10 Mar 2026 12:00:00 -0300", "- Wed, 01 Jul 2026 20:30:00 -0300"),  # um por caso
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_message_id_no_formato",),
    ),
    "email-al-html": Mutante(
        "o corpo sai como text/html",
        (f"{MENSAGEM_EMAIL}::test_corpo_e_texto_puro",),
        ("assert 'text/html' == 'text/plain'",),
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_message_id_no_formato",),
    ),
    # O log e a proteção de cada canal no enviar.
    "email-am-endereco-no-log": Mutante(
        "o envio de e-mail registra o endereço do cliente no log",
        (f"{ENVIO_EMAIL}::test_relatorio_e_log_sem_email",),
        ("'cliente@example.com' is contained here:",),
        verdes_com_mutante=(f"{ENVIO_EMAIL}::test_email_mudou_depois_da_autorizacao_nao_envia",),
    ),
    "email-an-canais-sem-protecao": Mutante(
        "o enviar perde a proteção de cada canal: o erro de um derruba a execução inteira",
        (
            f"{CLI_ENVIO}::test_erro_inesperado_no_whatsapp_nao_impede_o_email",
            f"{CLI_ENVIO}::test_erro_inesperado_no_email_mantem_o_whatsapp",
        ),
        (
            "a saída não tem uma seção do e-mail",  # o erro do WhatsApp impediu o e-mail
            "At index 14 diff: 'Erro inesperado (RuntimeError): execução interrompida",  # o catch-all geral
        ),
        verdes_com_mutante=(f"{CLI_ENVIO}::test_falha_do_whatsapp_nao_impede_o_email",),
    ),
    "email-ao-montagem-sem-segunda-conferencia": Mutante(
        "montar_mensagem sem a segunda conferência do remetente e do destino",
        (f"{MENSAGEM_EMAIL}::test_montagem_recusa_endereco_nao_normalizado[destino-lista_virgula]",),
        ("DID NOT RAISE MensagemRecusada",),  # a biblioteca email aceita a lista no To
        verdes_com_mutante=(f"{MENSAGEM_EMAIL}::test_montagem_recusa_assunto_fora_do_ascii[acento]",),
    ),
    # PR do bytecode velho: o próprio executor. Tirar só o PYTHONDONTWRITEBYTECODE sobrevive (o
    # prefixo novo já basta); quem corrige é o prefixo, e o mutante tira os dois.
    "p1-bytecode-velho": Mutante(
        "a P1 roda os testes com o cache de bytecode de sempre (sem prefixo novo e gravando .pyc)",
        (f"{RODAR_PROVAS}::test_cada_execucao_roda_o_codigo_novo_mesmo_com_pyc_de_mesmo_tamanho_e_hora",),
        ("assert 254 == 255",),  # o pytest de dentro rodou o .pyc do código velho
    ),
    # ---- Produção, parte 1: o ambiente explícito ----------------------------------------------
    "prod-ambiente-com-padrao": Mutante(
        "VESPER_AMBIENTE ausente vira sandbox (valor padrão)",
        (f"{CONFIG}::test_ambiente_ausente_falha", f"{CLI}::test_ambiente_ausente_sai_com_2"),
        # aceitou sem ambiente; no cli, seguiu até o banco que não existe e saiu com 1
        (NAO_LEVANTOU, "assert 1 == 2"),
    ),
    "prod-ambiente-com-strip": Mutante(
        "VESPER_AMBIENTE com strip e lower: conserta espaço e maiúsculas em vez de recusar",
        (
            f"{CONFIG}::test_ambiente_torto_falha[inicial-maiuscula]",
            f"{CONFIG}::test_ambiente_torto_falha[espaco-antes]",
        ),
        # 'Sandbox' virou sandbox e foi aceito; ' producao' virou producao e caiu na chave errada
        (NAO_LEVANTOU, "assert 'VESPER_AMBIENTE inv"),
    ),
    "prod-url-sobrescrevivel": Mutante(
        "ASAAS_BASE_URL igual à URL do ambiente é aceita (a variável continua valendo)",
        (
            f"{CONFIG}::test_asaas_base_url_definida_e_recusada[sandbox]",
            f"{CONFIG}::test_asaas_base_url_e_recusada_tambem_em_producao",
        ),
        (NAO_LEVANTOU,),
        # Uma URL diferente da do ambiente continua recusada: só o teste da igual pega o bug.
        verdes_com_mutante=(f"{CONFIG}::test_asaas_base_url_definida_e_recusada[producao]",),
    ),
    "prod-chave-sem-conferencia": Mutante(
        "a chave não é conferida contra o prefixo do ambiente",
        (
            f"{CONFIG}::test_chave_do_outro_ambiente_e_recusada[producao-com-sandbox]",
            f"{CLI}::test_configuracao_invalida_nao_abre_rede_nem_banco[chave-de-sandbox-em-producao]",
        ),
        # a chave de sandbox passou em produção; no cli, seguiu até o banco que não existe
        (NAO_LEVANTOU, "assert 1 == 2"),
    ),
    "prod-chave-antiga-aceita": Mutante(
        "a chave no formato antigo (sem prod_ nem hmlg_) é aceita",
        (
            f"{CONFIG}::test_chave_no_formato_antigo_e_recusada[sandbox]",
            f"{CONFIG}::test_chave_no_formato_antigo_e_recusada[producao]",
        ),
        (NAO_LEVANTOU,),
    ),
    "prod-chave-ecoada": Mutante(
        "a recusa da chave do outro ambiente mostra os 8 últimos caracteres da chave",
        (f"{CONFIG}::test_nenhuma_recusa_traz_a_chave[outro-ambiente-p]",),
        ("a chave apareceu na mensagem",),
        # A recusa continua certa: só o teste do eco pega o vazamento.
        verdes_com_mutante=(f"{CONFIG}::test_chave_do_outro_ambiente_e_recusada[producao-com-sandbox]",),
    ),
    # ---- Produção, parte 1: saída e log em JSON -----------------------------------------------
    "prod-log-texto-em-producao": Mutante(
        "em JSON o log vai ao stdout, mas com o formatador de texto",
        (PLANEJAR_EM_JSON,),
        ("JSON no stdout",),  # 'linha que não é JSON no stdout'
    ),
    "prod-log-no-stderr-em-producao": Mutante(
        "configurar_log ignora o modo: o log de produção sai em texto no stderr",
        (PLANEJAR_EM_JSON,),
        ("o log saiu no stderr",),
    ),
    "prod-relatorio-com-nome": Mutante(
        "o evento lembrete_do_dia leva o nome do cliente",
        (PLANEJAR_EM_JSON,),
        ("dado pessoal no stdout",),
    ),
    "prod-json-com-traceback": Mutante(
        "o formatador JSON leva o traceback quando o registro tem exc_info",
        (f"{SANEAMENTO}::test_log_json_sem_traceback",),
        ("Extra items in the left set",),  # a chave 'traceback' a mais
        verdes_com_mutante=(f"{SANEAMENTO}::test_log_json_uma_linha_por_registro",),
    ),
    "prod-texto-com-ambiente-invalido": Mutante(
        "modo_de_saida só dá JSON com producao: ausente e torto saem em texto",
        (
            f"{MODO}::test_json_em_qualquer_outro_caso[ausente]",
            f"{MODO}::test_json_em_qualquer_outro_caso[espaco-antes]",
            f"{MODO}::test_json_em_qualquer_outro_caso[maiusculas]",
        ),
        ("assert <Modo.TEXTO: 'texto'> is <Modo.JSON: 'json'>",),
        # producao continua JSON e sandbox continua texto: só os casos tortos pegam o bug.
        verdes_com_mutante=(
            f"{MODO}::test_json_em_qualquer_outro_caso[producao]",
            f"{MODO}::test_texto_com_sandbox_exato",
        ),
    ),
    # ---- Produção, parte 1: o enviar travado ---------------------------------------------------
    "prod-enviar-roda": Mutante(
        "sem a trava: o enviar roda em produção com os enviadores falsos",
        (ENVIAR_EM_PRODUCAO, ENVIAR_EM_JSON),
        # com a tabela de hosts completada, o WhatsApp reserva e envia; sem ela, o KeyError dá 1
        ("linhas em envios", "assert 1 == 2"),
    ),
    "prod-enviar-recusa-tarde": Mutante(
        "a trava fica depois do canal WhatsApp, quando a reserva e o envio já aconteceram",
        (ENVIAR_EM_PRODUCAO, ENVIAR_EM_JSON),
        ("linhas em envios", "assert 1 == 2"),
    ),
    # ---- Produção, parte 1: os papéis do banco e o migrar --------------------------------------
    "prod-papel-com-delete": Mutante(
        "a lista do sistema ganha DELETE e TRUNCATE em envios",
        (f"{NAO_CONSEGUE}[delete]", f"{NAO_CONSEGUE}[truncate]", f"{MIGRAR}::test_migrar_aplica_e_concede"),
        (NAO_NEGOU, "assert not True"),
        # A lista exata compara com PERMISSOES, que o mutante mudou junto: ela não pega este bug.
        verdes_com_mutante=(f"{PAPEIS}::test_o_sistema_tem_exatamente_a_lista",),
    ),
    "prod-papel-sem-update-envios": Mutante(
        "a lista do sistema perde o UPDATE em envios",
        (
            f"{CLI_ENVIO}::test_saida_lista_enviados_e_nao_enviados_sem_telefone",
            f"{MIGRAR}::test_migrar_aplica_e_concede",
        ),
        # o enviar do cli, como o papel de teste, cai no ProgrammingError ao concluir o envio
        ("assert 1 == 0", "_pode("),
    ),
    "prod-temp-nao-revogado": Mutante(
        "o papeis.psql não tira do PUBLIC o CONNECT e o TEMPORARY do banco",
        (f"{NAO_CONSEGUE}[create-temp-table]",),
        (NAO_NEGOU,),
    ),
    "prod-create-no-public": Mutante(
        "o papeis.psql dá CREATE no esquema public ao sistema",
        (f"{NAO_CONSEGUE}[create-table]", f"{NAO_CONSEGUE}[create-function]"),
        (NAO_NEGOU,),
    ),
    "prod-privilegio-padrao-amplo": Mutante(
        "o papeis.psql dá ao sistema USAGE e SELECT padrão em tudo o que o dono criar",
        (f"{NAO_CONSEGUE}[esquema-outro]",),
        (NAO_NEGOU,),
        # O REVOKE ALL do aplicar_permissoes tira o SELECT padrão em alembic_version: só o
        # esquema criado pelo dono fora do public mostra o bug.
        verdes_com_mutante=(f"{NAO_CONSEGUE}[alembic-version]",),
    ),
    "prod-connect-em-outro-banco": Mutante(
        "o papeis.psql não tira do PUBLIC o CONNECT em postgres e template1",
        (f"{PAPEIS}::test_o_sistema_nao_conecta_ao_banco_postgres",),
        ("assert 'nenhum erro' == 'OperationalError'",),
    ),
    "prod-migrar-como-superusuario": Mutante(
        "o migrar aceita rodar como superusuário",
        (f"{MIGRAR}::test_migrar_recusa_superusuario",),
        ("assert 0 == 2",),
    ),
    "prod-migrar-sem-apontar-o-init": Mutante(
        "o migrar com o login recusado diz só que o banco está indisponível, sem apontar o init "
        "do Postgres (achado da revisão final)",
        (f"{MIGRAR}::test_migrar_com_login_recusado_aponta_o_init_do_postgres",),
        ("assert 'login recusado' in",),
    ),
    # ---- Produção, parte 1: o agendador --------------------------------------------------------
    "prod-agenda-fora-da-hora": Mutante(
        "o agendador roda antes das 08:05 (o >= vira <)",
        (f"{AGENDADOR}::test_sobe_antes_das_0805_espera",),
        ("assert [('reservar'",),
    ),
    "prod-agenda-sem-reserva": Mutante(
        "o agendador chama o planejar mesmo quando a reserva do dia não deu",
        (
            f"{AGENDAR}::test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar",
            f"{AGENDADOR}::test_dia_ja_terminado_nao_chama_e_emite_ja_rodou",
        ),
        # no cli, o segundo agendar roda o planejar e cai no término que não acha a linha aberta
        ("assert 1 == 0", "assert [('reservar'"),
    ),
    "prod-agenda-reserva-consulta-depois-insere": Mutante(
        "a reserva consulta e depois insere (com a linha única mantida)",
        (f"{AGENDAR}::test_reserva_presa_por_outro_agendar_espera_e_nao_chama[commit]",),
        # a consulta não vê a linha ainda não confirmada; o INSERT espera e cai na linha única
        # (o SQLAlchemy embrulha o UniqueViolation do psycopg em IntegrityError)
        ("tipo=IntegrityError",),
        verdes_com_mutante=(
            f"{AGENDAR}::test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar",
            f"{AGENDAR}::test_reserva_presa_por_outro_agendar_espera_e_nao_chama[rollback]",
        ),
    ),
    "prod-agenda-sem-linha-unica": Mutante(
        "a linha do dia perde a restrição única (migração e modelo), e a reserva consulta e insere",
        (
            "tests/integracao/test_migracao_0005.py::test_linha_unica_recusa_o_segundo_do_mesmo_dia",
            f"{AGENDAR}::test_reserva_presa_por_outro_agendar_espera_e_nao_chama[commit]",
        ),
        # sem a linha única, o agendar não espera a reserva do outro e roda junto com ele
        # parte 2a: a espera virou tests/integracao/travas.py, com a mensagem nova
        ("DID NOT RAISE", "ninguém chegou a esperar a trava da linha do dia"),
        verdes_com_mutante=(f"{AGENDAR}::test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar",),
    ),
    "prod-agenda-retoma-sem-termino": Mutante(
        "a reserva retoma a rodada sem término (ON CONFLICT DO UPDATE ... WHERE terminada_em IS NULL)",
        (f"{AGENDAR}::test_reinicio_depois_de_rodada_sem_termino_nao_chama",),
        ("assert 1 == 0",),
        # a rodada terminada continua sem retomar: só a sem término mostra o bug
        verdes_com_mutante=(f"{AGENDAR}::test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar",),
    ),
    # ---- Produção, parte 1: a imagem do sistema --------------------------------------------
    "prod-imagem-sem-digest": Mutante(
        "a etapa final usa o Python só pela tag",
        (f"{GUARDA_DE_PRODUCAO}::test_dockerfile_de_producao[digest]",),
        ("Dockerfile: imagem sem tag e digest: python:3.13.18-slim",),
    ),
    "prod-imagem-root": Mutante(
        "a última etapa roda como root",
        (f"{GUARDA_DE_PRODUCAO}::test_dockerfile_de_producao[usuario]",),
        ("Dockerfile: a última etapa roda como root (USER root)",),
    ),
    "prod-imagem-add-url": Mutante(
        "a construção baixa um arquivo por ADD de URL",
        (f"{GUARDA_DE_PRODUCAO}::test_dockerfile_de_producao[add_de_url]",),
        ("Dockerfile: ADD de URL (https://)",),
    ),
    "prod-imagem-arg-segredo": Mutante(
        "a etapa final declara ARG ASAAS_API_KEY, sem valor",
        (f"{GUARDA_DE_PRODUCAO}::test_dockerfile_de_producao[segredo]",),
        ("Dockerfile: ARG com nome de segredo: ASAAS_API_KEY",),
    ),
    "prod-imagem-expose": Mutante(
        "a imagem declara EXPOSE 8000",
        (f"{GUARDA_DE_PRODUCAO}::test_dockerfile_de_producao[expose]",),
        ("Dockerfile: EXPOSE não é permitido (8000)",),
    ),
    "prod-ignore-aberto": Mutante(
        "o ignore perde o * do começo e deixa entrar o contexto inteiro",
        (f"{GUARDA_DE_PRODUCAO}::test_ignore_de_producao",),
        ("Dockerfile.dockerignore: a primeira regra não é *",),
    ),
    # ---- Produção, parte 1: o compose ---------------------------------------------------------
    "prod-compose-porta": Mutante(
        "o postgres publica a porta 5432",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[proibidas]",),
        ("compose.producao.yml: postgres: chave proibida: ports",),
    ),
    "prod-compose-postgres-na-saida": Mutante(
        "o postgres entra na rede de saída",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[redes]",),
        ("compose.producao.yml: postgres: redes diferentes de interna",),
    ),
    "prod-compose-rede-aberta": Mutante(
        "a rede interna perde o internal: true",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[redes]",),
        ("compose.producao.yml: a rede interna não é internal: true",),
    ),
    "prod-compose-chave-nas-migracoes": Mutante(
        "as migrações recebem a chave do Asaas",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[segredos_por_servico]",),
        ("compose.producao.yml: migracoes: variáveis diferentes das esperadas (a mais: ['ASAAS_API_KEY']",),
    ),
    "prod-compose-url-do-dono-no-sistema": Mutante(
        "o sistema recebe a URL do dono",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[segredos_por_servico]",),
        ("compose.producao.yml: sistema: variáveis diferentes das esperadas (a mais: []; a menos: []; outro valor: ['VESPER_DATABASE_URL'])",),
    ),
    "prod-compose-env-file": Mutante(
        "o sistema lê um env_file",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[proibidas]",),
        ("compose.producao.yml: sistema: chave proibida: env_file",),
    ),
    "prod-compose-sem-digest": Mutante(
        "o postgres só pela tag",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[digest]",),
        ("compose.producao.yml: postgres: imagem sem tag e digest: postgres:17.12",),
    ),
    "prod-compose-sem-esperar-migracoes": Mutante(
        "o sistema sobe sem esperar as migrações terminarem",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[dependencias]",),
        ("compose.producao.yml: sistema: depends_on diferente de",),
    ),
    "prod-compose-sistema-gravavel": Mutante(
        "o sistema perde o read_only",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: sistema: read_only não é true",),
    ),
    "prod-compose-migracoes-gravavel": Mutante(
        "as migrações com read_only: false",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: migracoes: read_only não é true",),
    ),
    "prod-compose-sistema-com-capacidades": Mutante(
        "o sistema perde o cap_drop",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: sistema: cap_drop não é [ALL]",),
    ),
    "prod-compose-migracoes-cap-parcial": Mutante(
        "as migrações com cap_drop [NET_RAW] no lugar de [ALL]",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: migracoes: cap_drop não é [ALL]",),
    ),
    "prod-compose-sistema-sem-nnp": Mutante(
        "o sistema perde o no-new-privileges",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: sistema: security_opt não é [no-new-privileges:true]",),
    ),
    "prod-compose-postgres-sem-nnp": Mutante(
        "o postgres perde o no-new-privileges",
        (f"{GUARDA_DE_PRODUCAO}::test_compose_de_producao[endurecimento]",),
        ("compose.producao.yml: postgres: security_opt não é [no-new-privileges:true]",),
    ),
    # ---- Produção, parte 1: o CI --------------------------------------------------------------
    "prod-ci-frozen": Mutante(
        "o job testes volta a uv sync --frozen: um uv.lock fora do pyproject.toml passa",
        (COMANDOS_DOS_JOBS,),
        ("os comandos dos jobs mudaram: confira se alguma trava foi desligada",),
    ),
    "prod-ci-imagem-sem-conferencia": Mutante(
        "o job imagem constrói e não confere a imagem",
        (COMANDOS_DOS_JOBS,),
        ("os comandos dos jobs mudaram: confira se alguma trava foi desligada",),
    ),
    # ---- Produção, parte 2a: tempo máximo do planejar (M5) --------------------------------------
    "prod-filho-sem-limite": Mutante(
        "o filho do planejar roda sem tempo máximo: um planejar preso prende o agendador",
        (FILHO_PRESO,),
        ("assert 0 == 124",),  # o filho dormiu os 30 s inteiros e saiu com 0
    ),
    "prod-filho-sem-encerrar-sessoes": Mutante(
        "o filho morto pelo tempo máximo deixa a sessão dele presa no banco",
        (FILHO_PRESO,),
        ("assert 1 == 0",),  # a sessão da rodada seguiu no pg_sleep
    ),
    "prod-filho-encerra-sessoes-de-outros": Mutante(
        "o encerramento derruba todas as sessões do papel, não só as da rodada",
        (FILHO_PRESO,),
        ("assert False is True",),  # a testemunha, do mesmo papel, caiu
    ),
    "prod-tempo-maximo-menor": Mutante(
        "o tempo máximo do planejar deixa de ser 3 vezes o pior caso (180 s)",
        (f"{AGENDADOR}::test_tempo_maximo_e_3_vezes_o_pior_caso_de_50_clientes_e_50_cobrancas",),
        ("assert 180 == 4740",),
        # a ligação no cli usa a constante, qualquer que seja o valor
        verdes_com_mutante=(f"{AGENDAR}::test_agendar_sem_planejar_injetado_usa_o_filho_com_o_tempo_maximo",),
    ),
    # ---- Produção, parte 2a: falha parcial com 3, sem nova tentativa (VÃO 15) -------------------
    "prod-planejar-parcial-com-1": Mutante(
        "o planejar concluído com falhas parciais sai com 1: o agendador lhe dá nova tentativa",
        (
            f"{CLI}::test_status_desconhecido_sai_com_3",
            f"{CLI}::test_falha_do_asaas_na_checagem_sai_com_3_e_registra_motivo[timeout]",
            f"{CLI}::test_registro_sujo_nao_derruba_a_execucao_nem_vaza_contato",
        ),
        ("assert 1 == 3",),
    ),
    "prod-agenda-repete-124": Mutante(
        "nova_tentativa_em aceita também o 124: o tempo esgotado é repetido",
        (
            f"{AGENDADOR}::test_nova_tentativa_em_so_para_codigo_1[124]",
            f"{AGENDADOR}::test_codigo_diferente_de_1_nao_repete[124]",
        ),
        ("tzinfo=datetime.timezone.utc) == None", "('retomar', datetime.date(2026, 3, 10)) not in"),
    ),
    "prod-agenda-repete-parcial": Mutante(
        "nova_tentativa_em aceita também o 3: a falha parcial é repetida",
        (
            f"{AGENDADOR}::test_nova_tentativa_em_so_para_codigo_1[3]",
            f"{AGENDADOR}::test_codigo_diferente_de_1_nao_repete[3]",
        ),
        ("tzinfo=datetime.timezone.utc) == None", "('retomar', datetime.date(2026, 3, 10)) not in"),
    ),
    "prod-agenda-repete-sem-espaco": Mutante(
        "nova_tentativa_em não soma os 30 minutos: a nova tentativa sai na hora",
        (
            f"{AGENDADOR}::test_nova_tentativa_em_so_para_codigo_1[1]",
            f"{AGENDADOR}::test_falha_1_tenta_de_novo_30_minutos_depois_do_fim",
        ),
        (
            "datetime.datetime(2026, 3, 10, 11, 10, tzinfo=datetime.timezone.utc) == ",
            "Right contains one more item: datetime.datetime(2026, 3, 10, 8, 35",
        ),
    ),
    "prod-agenda-repete-sem-limite": Mutante(
        "nova_tentativa_em ignora o máximo de 4 tentativas",
        (
            f"{AGENDADOR}::test_nova_tentativa_em_para_na_tentativa_4",
            f"{AGENDADOR}::test_quatro_falhas_param_na_quarta",
        ),
        ("tzinfo=datetime.timezone.utc) is None", "motivo=limite') in ["),
        # o banco recusa a tentativa 5: o laço não roda uma quinta, mas anuncia uma que não vem
    ),
    "prod-agenda-retoma-sem-condicao": Mutante(
        "o retomar toma a linha sem conferir código, tentativa e espaço: dois agendadores repetem",
        (
            f"{DIARIO}::test_retomar_recusa[sem-termino]",
            f"{DIARIO}::test_retomar_recusa[codigo-0]",
            f"{DIARIO}::test_retomar_recusa[codigo-3]",
            f"{DIARIO}::test_retomar_recusa[fim-ha-29min59s]",
            f"{DIARIO}::test_dois_retomar_ao_mesmo_tempo_so_um_toma",
        ),
        ("assert 2 is None", "== [2, None]"),
        # o caso tentativa-4 fica de fora: com o mutante, o CHECK da 0006 recusa a tentativa 5
        # (IntegrityError), a outra camada da mesma regra
    ),
    "prod-agenda-repete-outro-dia": Mutante(
        "nova_tentativa_em sem a conferência do dia: a nova tentativa cai no dia seguinte",
        (
            f"{AGENDADOR}::test_nova_tentativa_em_nao_passa_do_dia",
            f"{AGENDADOR}::test_falha_as_2340_nao_tenta_no_dia_seguinte",
        ),
        ("datetime.datetime(2026, 3, 11, 3, 0, tzinfo=datetime.timezone.utc) is None", "motivo=fim_do_dia') in ["),
    ),
    "prod-agenda-falha-em-info": Mutante(
        "o término sai sempre em INFO, com qualquer código",
        tuple(
            f"{AGENDADOR}::test_termino_diferente_de_0_sai_em_warning[{codigo}]" for codigo in (1, 3, 124, -9)
        ),
        ("(30, 'planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo=",),
        verdes_com_mutante=(f"{AGENDADOR}::test_termino_0_sai_em_info",),
    ),
    "prod-banco-sem-lock-timeout": Mutante(
        "sai o lock_timeout dos limites: a consulta presa num lock espera sem fim",
        (f"{LIMITES}::test_consulta_do_sistema_presa_num_lock_e_cortada",),
        # a rede de segurança do teste solta a trava aos 20 s, e a consulta passa sem erro
        ("assert 'nenhum erro' == 'LockNotAvailable'",),
    ),
    "prod-migrar-sem-limites": Mutante(
        "o migrar não chama aplicar_limites",
        (f"{LIMITES}::test_o_sistema_abre_a_sessao_com_os_tres_limites",),
        ("timeout': '0'} == {",),
    ),
    "prod-hba-sem-reject": Mutante(
        "o 02-rede.sh perde o sed: o superusuário entra pela rede interna",
        ("tests/guarda/test_producao.py::test_02_rede_poe_o_reject_do_superusuario_antes_da_regra_da_imagem",),
        ("!= '    sed -i",),
    ),
    "prod-postgres-sem-terse": Mutante(
        "o postgres perde o command com log_error_verbosity=terse: o DETAIL volta ao log",
        ("tests/guarda/test_producao.py::test_compose_de_producao[dependencias]",),
        ("postgres: command diferente de ['postgres', '-c', 'log_error_verbosity=terse']",),
    ),
    "prod-postgres-sem-start-period": Mutante(
        "o healthcheck do postgres perde o start_period",
        ("tests/guarda/test_producao.py::test_compose_de_producao[saude]",),
        ("postgres: healthcheck diferente de",),
    ),
}


def _git(*argumentos: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *argumentos], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8"
    )


def _arvore_limpa() -> bool:
    estado = _git("status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)provas/saidas")
    return estado.returncode == 0 and estado.stdout.strip() == ""


def _tem_sintoma(falha: Mapping[str, object], sintomas: Sequence[str]) -> bool:
    mensagem = falha.get("mensagem")
    return isinstance(mensagem, str) and any(sintoma in mensagem for sintoma in sintomas)


def classificar_vermelho(
    codigo: int, falhas: Sequence[Mapping[str, object]], sintomas: Sequence[str]
) -> str | None:
    """None se o vermelho é válido (só falhas de asserção na fase call, cada uma com um dos
    sintomas esperados do mutante); senão, o problema."""
    if not sintomas:
        return "mutante sem sintoma esperado declarado"
    if codigo != 1:
        return f"código {codigo} (vermelho exige 1: testes executados e reprovados)"
    if not falhas:
        return "código 1 sem nenhuma falha registrada pelo coletor"
    for falha in falhas:
        if falha.get("fase") != "call" or not falha.get("assercao"):
            return (
                f"falha que não é de asserção na execução do teste: {falha.get('nodeid')} "
                f"(fase {falha.get('fase')}, {falha.get('tipo')})"
            )
        if not _tem_sintoma(falha, sintomas):
            return f"asserção sem o sintoma esperado {list(sintomas)}: {falha.get('nodeid')}"
    return None


def _pytest(alvo: str, sintomas: Sequence[str] = ()) -> tuple[int, str, list[dict[str, object]]]:
    comando = [
        sys.executable, "-m", "pytest", alvo, "-q", "-p", "no:cacheprovider", "--tb=short",
        "-p", "provas.coletor_de_falhas",
    ]  # fmt: skip
    with tempfile.TemporaryDirectory() as pasta:
        arquivo_de_falhas = Path(pasta) / "falhas.jsonl"
        # Bytecode novo a cada execução: o Python aceita o .pyc de uma fonte com o mesmo tamanho e
        # a mesma hora de modificação (em segundos), e duas versões de mesmo tamanho gravadas no
        # mesmo segundo (o mutante e a restauração, nos dois sentidos) fariam o teste rodar o código
        # da outra. Quem corrige é o prefixo novo. O PYTHONDONTWRITEBYTECODE mantém a pasta vazia
        # (sem ele, cada execução gravaria centenas de .pyc só para apagar no fim) e protege se um
        # dia o prefixo for compartilhado. A pasta é apagada no fim.
        cache_de_bytecode = Path(pasta) / "pycache"
        cache_de_bytecode.mkdir()
        rodada = subprocess.run(
            comando,
            cwd=RAIZ,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={
                **os.environ,
                "PROVA_FALHAS": str(arquivo_de_falhas),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPYCACHEPREFIX": str(cache_de_bytecode),
            },
        )
        falhas: list[dict[str, object]] = (
            [json.loads(linha) for linha in arquivo_de_falhas.read_text(encoding="utf-8").splitlines()]
            if arquivo_de_falhas.exists()
            else []
        )
    assercoes = sum(
        1 for f in falhas if f.get("fase") == "call" and f.get("assercao") and _tem_sintoma(f, sintomas)
    )
    texto = (
        f"$ pytest {alvo}\n(código de saída {rodada.returncode})\n"
        + (
            f"falhas de asserção com o sintoma esperado {list(sintomas)}: {assercoes} "
            f"(de {len(falhas)} falhas)\n"
            if rodada.returncode and sintomas
            else ""
        )
        + f"{rodada.stdout}{rodada.stderr}\n"
    )
    return rodada.returncode, texto, falhas


def provar(nome: str, mutante: Mutante) -> list[str]:
    """Devolve a lista de problemas (vazia = prova válida)."""
    patch = MUTANTES_DIR / f"{nome}.patch"
    problemas: list[str] = []
    if not _arvore_limpa():
        return [f"{nome}: árvore suja antes de aplicar o mutante"]
    checagem = _git("apply", "--check", str(patch))
    if checagem.returncode != 0:
        return [f"{nome}: patch não aplica: {checagem.stderr.strip()}"]

    vermelho = [f"MUTANTE {nome}: {mutante.bug}\n\n== Com o mutante: estes testes TÊM de FALHAR ==\n"]
    _git("apply", str(patch))
    try:
        for alvo in mutante.vermelhos:
            codigo, texto, falhas = _pytest(alvo, mutante.sintomas)
            vermelho.append(texto)
            problema = classificar_vermelho(codigo, falhas, mutante.sintomas)
            if problema is not None:
                problemas.append(f"{nome}: {alvo} deveria FALHAR por asserção com o mutante: {problema}")
        if mutante.verdes_com_mutante:
            vermelho.append("== Com o mutante: estes testes continuam PASSANDO (o bug escapa deles) ==\n")
        for alvo in mutante.verdes_com_mutante:
            codigo, texto, _ = _pytest(alvo)
            vermelho.append(texto)
            if codigo != 0:
                problemas.append(f"{nome}: {alvo} deveria PASSAR com o mutante (código {codigo})")
    finally:
        desfeito = _git("apply", "-R", str(patch))
        if desfeito.returncode != 0 or not _arvore_limpa():
            raise SystemExit(f"{nome}: FALHA AO DESFAZER O MUTANTE — confira `git status` antes de seguir")
    (SAIDAS_DIR / f"{nome}-vermelho.txt").write_text(_para_arquivo("".join(vermelho)), encoding="utf-8", newline="\n")

    verde = [f"MUTANTE {nome} DESFEITO: os mesmos testes TÊM de PASSAR ==\n"]
    for alvo in (*mutante.vermelhos, *mutante.verdes_com_mutante):
        codigo, texto, _ = _pytest(alvo)
        verde.append(texto)
        if codigo != 0:
            problemas.append(f"{nome}: {alvo} deveria PASSAR sem o mutante (código {codigo})")
    (SAIDAS_DIR / f"{nome}-verde.txt").write_text(_para_arquivo("".join(verde)), encoding="utf-8", newline="\n")
    return problemas


def main(nomes: list[str]) -> int:
    desconhecidos = [nome for nome in nomes if nome not in MUTANTES]
    if desconhecidos:
        print(f"mutantes desconhecidos: {desconhecidos}; conhecidos: {sorted(MUTANTES)}")
        return 2
    SAIDAS_DIR.mkdir(parents=True, exist_ok=True)
    resumo: list[str] = []
    todos_os_problemas: list[str] = []
    for nome in nomes or list(MUTANTES):
        problemas = provar(nome, MUTANTES[nome])
        todos_os_problemas += problemas
        linha = f"{nome}: {'OK (vermelho com o mutante, verde sem ele)' if not problemas else 'FALHOU'}"
        resumo.append(linha)
        print(linha, flush=True)
        for problema in problemas:
            print(f"  - {problema}", flush=True)
    texto = "\n".join([*resumo, "", *(f"- {p}" for p in todos_os_problemas)]).rstrip() + "\n"
    if not nomes:
        (SAIDAS_DIR / "resumo.txt").write_text(_para_arquivo(texto), encoding="utf-8", newline="\n")
    return 1 if todos_os_problemas else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
