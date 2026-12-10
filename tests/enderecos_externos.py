r"""Endereços de e-mail para os testes: os recusados, com o marcador, e os aceitos.

Os recusados levam o marcador único (`MARCADOR`), para os testes conferirem que o valor nunca é
repetido em saída, log, exceção ou banco. Este arquivo não importa o código do projeto.

Só domínios reservados (`example.com`, `example.org`, `vesper.example`). Todo caractere invisível,
e todo caractere parecido com outro (`\u0430`, `\u212a`, `\u017f`, `\uff41`), é escrito como
escape; a guarda em ``tests/guarda`` confere os invisíveis.
"""

from tests.ids_externos import MARCADOR

EMAIL = "cliente@example.com"  # o e-mail do cliente falso (tests/fakes/respostas/cliente.json)
OUTRO_EMAIL = "outro@example.com"
REMETENTE = "cobranca@vesper.example"

M = MARCADOR

# Os casos de limite, medidos pelo teste `test_tamanhos_dos_casos_de_limite`.
LOCAL_64 = M + "a" * 56
DOMINIO_189 = "b" * 63 + "." + "c" * 63 + "." + "d" * 57 + ".com"
DOMINIO_190 = "b" * 63 + "." + "c" * 63 + "." + "d" * 58 + ".com"

# id do caso → valor recusado (todos com o marcador)
RECUSADOS: dict[str, str] = {
    "cr": M + "@example.com\r",
    "lf": M + "@example.com\n",
    "crlf_bcc": M + "@example.com\r\nBcc: outro@example.com",
    "bcc_sozinho": "Bcc: " + M + "@example.com",
    "nul": M + "\x00@example.com",
    "espaco": M + " @example.com",
    "tab": M + "\t@example.com",
    "aspas": '"' + M + '"@example.com',
    "apostrofo": M + "'x@example.com",
    "comentario": M + "(x)@example.com",
    "dois_arrobas": M + "@x@example.com",
    "lista_virgula": M + "@example.com, outro@example.com",
    "lista_ponto_e_virgula": M + "@example.com;outro@example.com",
    "nome_de_exibicao": "Ana <" + M + "@example.com>",
    "angulos": "<" + M + "@example.com>",
    "ponto_no_fim": M + "@example.com.",
    "ponto_no_fim_da_parte_local": M + ".@example.com",
    "ponto_no_comeco": "." + M + "@example.com",
    "ponto_duplo": M + "..x@example.com",
    "sem_ponto_no_dominio": M + "@localhost",
    "dominio_com_acento": M + "@exempl\u00f3.com",
    "punycode": M + "@xn--exmplo-bva.com",
    "punycode_no_meio": M + "@mail.xn--exmplo-bva.com",
    "local_com_acento": M + "\u00e9@example.com",
    "arroba_largura_total": M + "\uff20example.com",
    "cirilico_no_dominio": M + "@ex\u0430mple.com",
    "cirilico_na_parte_local": M + "\u043e@example.com",
    "grego": M + "@ex\u03bfmple.com",
    "kelvin": M + "@\u212aexample.com",
    "s_longo": M + "\u017f@example.com",
    "digito_arabe": M + "\u0661@example.com",
    "letra_largura_total": M + "\uff41@example.com",
    "rlo": M + "\u202e@example.com",
    "largura_zero": M + "\u200b@example.com",
    "ip_literal": M + "@[127.0.0.1]",
    "tld_numerico": M + "@example.123",
    "hifen_no_fim_do_rotulo": M + "@exemplo-.com",
    "hifen_no_comeco_do_rotulo": M + "@-exemplo.com",
    "rotulo_vazio": M + "@exemplo..com",
    "percentual": M + "%x@example.com",
    "exclamacao": M + "!x@example.com",
    "barra": M + "/x@example.com",
    "local_65": M + "a" * 57 + "@example.com",
    "total_255": LOCAL_64 + "@" + DOMINIO_190,
    "rotulo_64": M + "@" + "a" * 64 + ".com",
}

# Os casos de injeção de cabeçalho, usados também na montagem e no envio.
INJECAO = ("cr", "lf", "crlf_bcc", "bcc_sozinho")

SEM_MARCADOR = ("", "@", M + "@", "@example.com")
SEM_MARCADOR_IDS = ("vazio", "so_arroba", "sem_dominio", "sem_parte_local")
NAO_TEXTO = (None, 0, True, ["a@example.com"], b"a@example.com")
NAO_TEXTO_IDS = ("none", "zero", "verdadeiro", "lista", "bytes")

# id do caso → (valor, normalizado)
ACEITOS: dict[str, tuple[str, str]] = {
    "simples": ("ana@example.com", "ana@example.com"),
    "ponto": ("ana.souza@example.com", "ana.souza@example.com"),
    "mais_e_dois_rotulos": ("ana+cobranca@example.com.br", "ana+cobranca@example.com.br"),
    "sublinhado_hifen_digito": ("ana_souza-1@sub.example.org", "ana_souza-1@sub.example.org"),
    "maiusculas": ("Ana@Example.COM", "Ana@example.com"),
    "curto": ("a@b.co", "a@b.co"),
    "local_64": (LOCAL_64 + "@example.com", LOCAL_64 + "@example.com"),
    "total_254": (LOCAL_64 + "@" + DOMINIO_189, LOCAL_64 + "@" + DOMINIO_189),
    "rotulo_63": ("ana@" + "a" * 63 + ".com", "ana@" + "a" * 63 + ".com"),
}
