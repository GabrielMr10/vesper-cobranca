# ADR-0004: Servidor próprio para a cobrança, com o IP dele como o único liberado no Asaas

**Status:** Aceito
**Data:** 2026-12-10
**Decisores:** Gabriel Meira (dono do produto), com implementação de Claude Code

## Contexto

A chave de produção do Asaas movimenta dinheiro: com ela se cria cobrança, se estorna e se
transfere. O Asaas permite restringir o uso da chave a uma lista de IPs
([whitelist de IPs][asaas-ip]). Hoje o dono já tem uma VPS com o n8n, que roda automações de
terceiros e guarda credenciais de outros serviços.

As forças:
- **A lista de IPs só protege se o IP for de uma máquina que só a cobrança usa.** Na VPS do n8n,
  qualquer automação de lá sairia pelo IP liberado.
- **Uma plataforma gerenciada sem IP fixo de saída** não deixa usar a lista.
- **O dono opera sozinho:** o servidor precisa de painel e de um runbook curto.

## Decisão

1. **Uma VPS só para a cobrança,** separada da do n8n: Hostinger KVM 1, com o Ubuntu 24.04 sem
   painel (aba Plain OS; [sistema operacional da VPS][ho-so]). O Easypanel é instalado depois,
   pelo instalador oficial ([instalação do Easypanel][ep-instalar]), com o firewall e o SSH já
   travados (runbook, passos 1 a 5).

   **Nota (2026-12-11):** a primeira versão desta decisão usava o modelo Ubuntu 24.04 que já traz
   o Easypanel ([modelo do Easypanel][ho-easypanel]). Esse modelo liga a VPS com o painel no ar, e
   quem abre `http://IP:3000` primeiro cria o administrador. Entre ligar a VPS e ativar o
   firewall, a tela de criação de conta ficaria exposta à internet. Por isso a VPS passou a ser
   criada sem o painel.
2. **O IP público dela é o único liberado** na lista de IPs do Asaas de produção.
3. **Nenhuma conexão de entrada além do SSH.** O firewall gerenciado da Hostinger
   ([firewall][ho-firewall]) deixa só a porta do SSH, com login só por chave. A porta 3000 do
   Easypanel fica fechada: o painel é acessado por túnel SSH. As portas 80 e 443 ficam fechadas,
   porque o sistema não recebe conexão (ADR-0003).
4. **O sistema roda pelo compose de produção** (`compose.producao.yml`): Postgres e migrações numa
   rede interna sem saída, e só o serviço do sistema na rede que fala com o Asaas.

## Opções consideradas

### Opção A: VPS própria (escolhida)

| Dimensão | Avaliação |
|----------|-----------|
| Isolamento | A chave e o banco ficam numa máquina que só a cobrança usa |
| Lista de IPs | Funciona: um IP, uma máquina, um uso |
| Custo | Uma VPS a mais |
| Operação | O dono cuida das atualizações e do SSH (runbook) |

### Opção B: a mesma VPS do n8n

| Dimensão | Avaliação |
|----------|-----------|
| Isolamento | Nenhum: uma automação comprometida no n8n alcança a chave e o banco |
| Lista de IPs | Vira decoração: o n8n sai pelo mesmo IP |
| Custo | Zero a mais |

### Opção C: plataforma gerenciada

| Dimensão | Avaliação |
|----------|-----------|
| Isolamento | Bom |
| Lista de IPs | Não funciona sem IP fixo de saída, ou custa um plano à parte |
| Operação | Menor |

## Consequências

- **O IP vira credencial.** Trocar de VPS exige atualizar a lista no Asaas antes do primeiro
  `planejar`, senão a consulta falha e nada é planejado (falha fechada).
- **O dono opera a máquina:** atualizações automáticas, SSH só por chave, senha do root desligada
  e `PermitRootLogin no` com um usuário sudo, conferidos com `sshd -T` (runbook).
- **Backup e alertas ficam para a parte 2.** Até lá, o volume `dados_postgres` não tem cópia fora
  da VPS.
- **O que não está documentado** (se o firewall deixa passar as respostas, se a lista do Asaas
  aceita CIDR e IPv6) está nos VÃOS 7 e 8 da spec da produção, parte 1.

## Itens de ação

1. [x] Compose de produção com as redes `interna` e `saida` e a guarda dele.
2. [x] Runbook com a criação da VPS, o firewall, o SSH e a lista de IPs.
3. [ ] Backup e alertas (parte 2).

[asaas-ip]: https://docs.asaas.com/docs/whitelist-de-ips
[ep-instalar]: https://easypanel.io/docs
[ho-easypanel]: https://www.hostinger.com/support/8703798-how-to-use-the-easypanel-vps-template
[ho-firewall]: https://www.hostinger.com/support/8172641-how-to-use-a-managed-vps-firewall-at-hostinger/
[ho-so]: https://www.hostinger.com/support/4965922-how-to-change-the-operating-system-of-your-vps-at-hostinger/
