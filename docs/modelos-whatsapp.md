# Modelos de mensagem do WhatsApp (rascunho)

Rascunho dos três modelos usados pelo comando `vesper-cobranca enviar`. Eles **ainda não foram
criados na Meta**: o número de envio, o token e o webhook dependem de uma decisão da plataforma
Vesper. Neste incremento o envio é falso, e nada chama a Meta.

- O texto abaixo é **idêntico** ao do código (`src/vesper_cobranca/envio/modelos.py`). Um teste
  (`tests/unit/test_modelos_whatsapp.py::test_documento_igual_ao_codigo`) garante que os dois não
  divergem.
- `[contato]` é marcador: será trocado pelo canal de contato da Vesper ao criar os modelos na
  Meta, e então este documento e o código mudam juntos.
- Parâmetros, nesta ordem, em todos os modelos:
  1. `{{1}}` nome do cliente;
  2. `{{2}}` valor, no formato `R$ 1.234,56`;
  3. `{{3}}` vencimento, no formato `dd/mm/aaaa`;
  4. `{{4}}` link da fatura (`invoiceUrl` da cobrança no Asaas).
- Regras conferidas na documentação oficial da Meta:
  - o corpo tem até 1024 caracteres;
  - nenhuma variável fica no início ou no fim do corpo (erro 2388299);
  - os parâmetros são numerados a partir de 1, na ordem do texto;
  - `pt_BR` é o português do Brasil.
- Regras **assumidas, não confirmadas** nas páginas oficiais. O comando não envia quando uma
  delas é quebrada:
  - nenhum parâmetro vazio, com quebra de linha, tab ou mais de 4 espaços seguidos;
  - nenhum caractere de controle, de formatação, surrogate, de uso privado ou não atribuído em
    parâmetro (categorias Unicode Cc, Cf, Cs, Co e Cn; os separadores U+2028 e U+2029 já caem
    em "quebra de linha");
  - o corpo montado, com os parâmetros, tem até 1024 unidades UTF-16 (um caractere acima de
    U+FFFF conta 2). A Meta confirma 1024 para o texto do modelo; para o corpo montado e a
    unidade de contagem, as páginas lidas em 2026-12-08 não dizem.
- A categoria Utilidade é escolha da Vesper. A Meta pode reclassificar o modelo.

## vesper_lembrete_vencimento

Categoria: Utilidade
Idioma: pt_BR
Etapa: D-3 (três dias antes do vencimento)

```text
Olá, {{1}}! Passando para lembrar que a fatura da Vesper no valor de {{2}} vence em {{3}}. Você pode pagar por este link: {{4}}
Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
```

## vesper_vencimento_hoje

Categoria: Utilidade
Idioma: pt_BR
Etapa: D0 (dia do vencimento)

```text
Olá, {{1}}! A fatura da Vesper no valor de {{2}} vence hoje, {{3}}.
Link para pagamento: {{4}}
Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
```

## vesper_fatura_em_aberto

Categoria: Utilidade
Idioma: pt_BR
Etapa: D+3 (três dias depois do vencimento)

```text
Olá, {{1}}. Ainda não identificamos o pagamento da fatura da Vesper no valor de {{2}}, que venceu em {{3}}. Para pagar, use este link: {{4}}
Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, fale com a Vesper pelo [contato].
```
