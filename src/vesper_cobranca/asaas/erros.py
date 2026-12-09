"""Falhas do Asaas, sempre com um motivo curto e sem dados sensíveis."""


class FalhaAsaas(Exception):
    """Motivos: timeout, erro_de_rede, http_<código>, json_malformado, resposta_invalida,
    paginacao_inconsistente, id_fora_do_formato."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


class CobrancaNaoEncontrada(FalhaAsaas):
    def __init__(self) -> None:
        super().__init__("http_404")


class IdForaDoFormato(FalhaAsaas):
    """O id não está no formato do Asaas: nenhuma requisição é feita com ele.

    A exceção não recebe o valor recusado, para ele não ser repetido em log nem em saída.
    """

    def __init__(self) -> None:
        super().__init__("id_fora_do_formato")
