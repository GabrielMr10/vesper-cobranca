# Vesper Cobrança

Sistema de cobrança próprio da Vesper: lembretes de pagamento (WhatsApp e e-mail, com a
marca Vesper) para as cobranças emitidas no Asaas, no lugar das notificações pagas do Asaas.

O desenvolvimento acontece em incrementos, cada um em sua própria branch e PR.
O primeiro incremento ("saber o que cobrar") descobre, a cada dia, quais cobranças devem
receber qual lembrete, sem enviar nada.

A branch `main` recebe código apenas por PR revisado.
