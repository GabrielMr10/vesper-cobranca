# Modelos do lembrete por e-mail

Os três textos usados pelo comando `vesper-cobranca enviar` no canal de e-mail. Neste incremento o
envio é **falso**: a mensagem é montada inteira e guardada pelo enviador falso, e nada sai por
SMTP nem por provedor.

- O texto abaixo é **idêntico** ao do código (`src/vesper_cobranca/envio/modelos_email.py`). Um
  teste (`tests/unit/test_modelos_email.py::test_documento_igual_ao_codigo`) garante que os dois
  não divergem.
- Texto puro em UTF-8, sem HTML. O corpo vai em quoted-printable.
- Marcadores:
  - `{nome}` é o nome do cliente no Asaas, só na saudação. Ele passa pela mesma validação do
    WhatsApp, e o envio é barrado se ela falhar. Acima de 100 caracteres, ou com cara de link
    (`://`, `www.`, `@`, ou um ponto seguido de duas letras, como em `exemplo.com`), a saudação
    vira a genérica;
  - `{valor}` está no formato `R$ 1.234,56`;
  - `{vencimento}` está no formato `dd/mm/aaaa`;
  - `{link}` é o link da fatura (`invoiceUrl` da cobrança no Asaas), só se o host for um dos
    aceitos para fatura, todos do Asaas.
- O assunto é só ASCII: o texto fixo não tem acento, e valor e vencimento são formatados pelo
  código. O nome do cliente nunca entra no assunto nem em outro cabeçalho.
- A resposta do cliente ("não quero mais receber") ainda é tratada à mão, pelo `revogar-email`.

Rodapé e assinatura, iguais nas três etapas:

```text
Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

## email_lembrete_vencimento

Etapa: D-3 (três dias antes do vencimento)

Assunto: Lembrete: fatura da Vesper de {valor} vence em {vencimento}

```text
Olá, {nome}!

Passando para lembrar que a fatura da Vesper no valor de {valor} vence em {vencimento}.

Você pode pagar por este link:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: Olá!

## email_vencimento_hoje

Etapa: D0 (no dia do vencimento)

Assunto: Sua fatura da Vesper de {valor} vence hoje, {vencimento}

```text
Olá, {nome}!

A fatura da Vesper no valor de {valor} vence hoje, {vencimento}.

Link para pagamento:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: Olá!

## email_fatura_em_aberto

Etapa: D+3 (três dias depois do vencimento, se ainda não foi pago)

Assunto: Fatura da Vesper de {valor} vencida em {vencimento}

```text
Olá, {nome}.

Ainda não identificamos o pagamento da fatura da Vesper no valor de {valor}, que venceu em {vencimento}.

Para pagar, use este link:
{link}

Se já pagou, desconsidere esta mensagem.
Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.
Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.

Vesper
```

Saudação genérica: Olá.
