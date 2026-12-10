# Runbook da produção, parte 1

Para o Gabriel executar. Esta parte põe no ar o agendador: às 08:05 de São Paulo ele roda o
`planejar` uma vez por dia, com a reserva do dia no banco. **Nada é enviado:** o `enviar` em
produção recusa com código 2, antes do banco e do Asaas.

Cada afirmação sobre a Hostinger, o Easypanel, o Asaas e o Ubuntu leva o link da página oficial,
conferida em 2026-12-10. O que as páginas não dizem está nos [VÃOS](#12-vãos-da-operação).

**Nunca, em nenhum passo:**
- colar segredo na sessão do Claude Code, em chat, em issue ou em arquivo do repositório;
- rodar `docker inspect`, `docker compose config`, `env`, `printenv` ou `docker exec ... env` no
  servidor: eles mostram as variáveis com os segredos. Tudo o que este runbook confere é lido de
  dentro dos contêineres;
- chamar a API do Asaas de produção de outra máquina para "testar".

## Antes de começar

- [ ] O PR da parte 1 está no `main`, com o CI verde (`testes`, `auditoria`, `imagem`,
      `segredos`).
- [ ] O repositório no GitHub é privado.
- [ ] Na sua máquina, uma chave SSH **Ed25519** (a Hostinger aceita só Ed25519 ou ECDSA;
      [chaves SSH][ho-ssh]). Se não tiver: `ssh-keygen -t ed25519`.
- [ ] O `.env` de desenvolvimento, na pasta do repositório, com `VESPER_AMBIENTE=sandbox` (o
      passo 8 precisa dele).
- [ ] Acesso à conta de produção do Asaas.

## 1. Criar a VPS

**Faça:** no hPanel, crie a VPS KVM 1 com o modelo Ubuntu 24.04 com o Easypanel pré-instalado
([modelo do Easypanel][ho-easypanel]). Anote o IP público.

**Não abra `http://IP:3000` ainda.** Na primeira visita, o painel pede para criar a conta
([modelo do Easypanel][ho-easypanel]): quem chegar primeiro fica com o administrador. O firewall
do passo 2 vem antes.

**Confira:** a VPS aparece como em execução no hPanel, e você tem o IP.

## 2. Firewall do hPanel: só o SSH

**Faça:** no painel da VPS, em Security → Firewall, crie um grupo, adicione **uma** regra de
aceitação TCP na porta 22 e nada mais, ative o grupo no servidor e clique em "Apply changes"
([firewall][ho-firewall]).
- Depois de ativado, o firewall descarta todo o tráfego que não tenha regra de aceitação. Ele
  filtra antes de o tráfego chegar ao servidor, em IPv4 e IPv6 ([firewall][ho-firewall]).
- Mudança de regra vale só para conexões novas; as estabelecidas ficam como estão
  ([firewall][ho-firewall]).

**Confira, da sua máquina:** a 22 responde e a 3000, a 80 e a 443 não.

```sh
# Linux ou macOS
for porta in 22 3000 80 443; do nc -vz -w 5 IP "$porta"; done
```
```powershell
# Windows
foreach ($porta in 22, 3000, 80, 443) { Test-NetConnection IP -Port $porta | Select-Object RemotePort, TcpTestSucceeded }
```

## 3. SSH só por chave, sem root

O passo não depende de a chave no hPanel desligar a senha: a página das chaves não diz que
desliga (VÃO 7). Quem desliga é o `sshd`.

**Faça:**
1. Adicione a chave pública no painel da VPS, na aba SSH keys de Settings
   ([chaves SSH][ho-ssh]), e entre como root por chave: `ssh root@IP`. **Mantenha esta sessão
   aberta até o fim do passo.**
2. Crie o seu usuário de administração no grupo `sudo` ([segurança da VPS][ho-seguranca]) e dê a
   ele a mesma chave:
   ```sh
   adduser <usuario>
   usermod -aG sudo <usuario>
   install -d -m 700 -o <usuario> -g <usuario> /home/<usuario>/.ssh
   install -m 600 -o <usuario> -g <usuario> /root/.ssh/authorized_keys /home/<usuario>/.ssh/authorized_keys
   ```
3. **Num terminal novo**, entre com ele e confira o sudo: `ssh <usuario>@IP` e `sudo -v`.
   Mantenha esta segunda sessão aberta também.
4. Grave a configuração ([segurança da VPS][ho-seguranca], [sshd_config][man-sshd-config]):
   ```sh
   printf '%s\n' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' 'PermitRootLogin no' \
     | sudo tee /etc/ssh/sshd_config.d/00-hardening.conf
   ```
   O pacote do Debian inclui os arquivos de `/etc/ssh/sshd_config.d/` no começo da configuração,
   em ordem lexical, e o `sshd` fica com o primeiro valor que lê de cada chave
   ([sshd_config][man-sshd-config]). Por isso o `00-` vale sobre os outros arquivos da pasta.
5. Trave a senha do root: `sudo passwd -l root`. Travar a senha não desativa a conta
   ([passwd][ub-passwd]); quem impede o root de entrar pelo SSH é o `PermitRootLogin no`.
6. Confira a sintaxe e a configuração efetiva ([sshd][man-sshd]):
   ```sh
   sudo sshd -t
   sudo sshd -T | grep -Ei '^(passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '
   sudo passwd -S root
   ```
7. Recarregue o serviço ([segurança da VPS][ho-seguranca]): `sudo systemctl reload ssh`.
8. **De um terceiro terminal na sua máquina**, tente entrar forçando senha e entrar como root
   ([ssh][man-ssh]):
   ```sh
   ssh -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive <usuario>@IP
   ssh root@IP
   ```

**Confira:**
- o `sshd -t` não imprime nada;
- o `sshd -T` imprime as três chaves com `no`;
- o `passwd -S root` tem `L` no segundo campo ([passwd][ub-passwd]);
- as duas tentativas do item 8 são recusadas (`Permission denied`), sem pedir senha.

**Só depois disso** feche a sessão do root. Se alguma conferência falhar, conserte pelas sessões
que ficaram abertas.

## 4. Atualizações automáticas de segurança

**Faça:** o `unattended-upgrades` já vem instalado ([atualizações automáticas][ub-updates]).
Confira que está ligado e rode o teste a seco:

```sh
cat /etc/apt/apt.conf.d/20auto-upgrades
sudo unattended-upgrade -v --dry-run
```

Se o `20auto-upgrades` não tiver as duas linhas com `"1"`, ligue com
`sudo dpkg-reconfigure unattended-upgrades` e responda Yes ([segurança da VPS][ho-seguranca]).

**Confira:** `APT::Periodic::Update-Package-Lists "1";` e `APT::Periodic::Unattended-Upgrade "1";`
no arquivo, e o teste a seco sem erro ([atualizações automáticas][ub-updates]).

## 5. Túnel para o painel, conta e 2FA

**Faça:**
1. Abra o túnel da sua máquina ([ssh][man-ssh]: `-N` não roda comando remoto, `-L` encaminha a
   porta) e deixe o terminal aberto:
   ```sh
   ssh -N -L 3000:127.0.0.1:3000 <usuario>@IP
   ```
2. Abra `http://localhost:3000` e crie a conta de administrador, com senha do gerenciador de
   senhas ([modelo do Easypanel][ho-easypanel]).
3. Ligue o 2FA. Ele existe ([API do 2FA][ep-2fa]; o [changelog 2.38.1][ep-2fa-log] passa a pedir a
   senha atual para ligar ou desligar), mas onde fica na interface não está documentado (VÃO 5).
4. Para atualizar o painel depois: pela barra de navegação, ou como root
   ([manutenção][ep-manutencao]):
   `sudo sh -c 'docker image pull easypanel/easypanel && docker service update easypanel --force'`.

**Confira:** o painel abre só pelo túnel (o passo 2 já mostrou a 3000 fechada de fora), e o 2FA
pede o código num login novo.

Se o túnel não abrir o painel, ele pode não responder em `127.0.0.1` dentro da VPS (VÃO 9): use o
IP público, por dentro dela: `ssh -N -L 3000:IP:3000 <usuario>@IP`.

## 6. Projeto e serviço Compose do Git

**Faça:** no painel, crie um projeto e, nele, um serviço Compose com origem Git
([compose do Easypanel][ep-compose]):
- repositório: o endereço SSH do repositório, ramo `main`;
- **Build Path:** `/`;
- **Docker Compose File:** `compose.producao.yml` (o caminho é relativo ao Build Path);
- repositório privado: adicione a chave SSH que o Easypanel mostra para o serviço como **deploy
  key só de leitura** no GitHub (Settings → Deploy keys, sem "Allow write access")
  ([compose do Easypanel][ep-compose]).

O deploy roda `docker compose up --build -d`, e os caminhos relativos partem do Build Path
([compose do Easypanel][ep-compose]). A página avisa contra `container_name` e `ports`; o
`compose.producao.yml` não tem nenhum dos dois (a guarda confere).

**Não faça o deploy ainda.**

**Confira:** o painel lê o repositório (a deploy key funcionou).

## 7. Travas do Asaas, antes de a chave ser usada

Este passo vem antes dos segredos e do deploy porque, se o deploy acontecer depois das 08:05, o
agendador roda o `planejar` do dia logo ao subir.

**Faça,** na conta de produção do Asaas, em Menu do usuário → Integrações → Segurança
([whitelist de IPs][asaas-ip]):
1. cadastre o IP da VPS na lista de IPs autorizados (um endereço só, não um intervalo).
   Requisições de IPs fora dela são recusadas com `403 Forbidden` ([whitelist de IPs][asaas-ip]);
2. deixe "Evento crítico em requisições de saque" **ativado**. Por padrão, um saque pedido pela API
   gera um evento crítico e espera aprovação manual; ativado, continua esperando mesmo vindo de
   um IP autorizado ([whitelist de IPs][asaas-ip]; [ações críticas][asaas-criticas]);
3. tenha à mão a chave de produção. Ela começa com `$aact_prod_` ([autenticação][asaas-auth]);
   a de outro formato é recusada pelo programa.

**Confira:** o IP aparece na lista e a opção do saque está ativada. Não teste a lista chamando a
API de outra máquina.

## 8. Segredos no ambiente do serviço

**Faça:**
1. Na sua máquina, num terminal **fora do Claude Code**, na pasta do repositório:
   ```sh
   uv run vesper-cobranca segredos-do-banco
   ```
   O comando lê o `VESPER_AMBIENTE=sandbox` do `.env` de desenvolvimento e imprime seis linhas.
   Fora do sandbox ele recusa (código 2), para as senhas nunca irem a um log de produção.
2. Cole as seis linhas no editor de ambiente do serviço. O compose as usa por `${NOME}`
   ([compose do Easypanel][ep-compose]).
3. Troque o valor de `ASAAS_API_KEY` pela chave de produção, **entre aspas simples**:
   `ASAAS_API_KEY='$aact_prod_...'`. As outras linhas com `$` já vêm entre aspas simples. Sem as
   aspas, o Compose lê o `$` como variável e imprime a chave num aviso do log do deploy (passo 9).
4. Ligue "Create .env file" ([compose do Easypanel][ep-compose]). Sem ele, não está documentado se
   a interpolação funciona (VÃO 2).
5. Feche o terminal. As linhas não ficam em arquivo nenhum além do painel (ADR-0005).

O editor começa vazio: o Easypanel copia o `.env.example` quando o repositório não tem `.env`
([compose do Easypanel][ep-compose]), e o daqui se chama `.env.exemplo`. O `.env` que o Easypanel
grava no Build Path nunca entra na imagem: `docker/producao/Dockerfile.dockerignore` começa com
`*`, e o CI confere que `/app/.env` não existe na imagem.

**Confira:** o editor tem exatamente seis variáveis: `VESPER_SUPER_SENHA`,
`VESPER_DONO_VERIFICADOR`, `VESPER_SISTEMA_VERIFICADOR`, `VESPER_DONO_URL`, `VESPER_SISTEMA_URL`
e `ASAAS_API_KEY`. Nenhuma `ASAAS_BASE_URL` (o programa recusa).

O init do Postgres só roda com a pasta de dados vazia: as senhas valem a partir do primeiro
deploy. Trocar depois é o giro dos segredos (VÃO 13).

## 9. Subir e conferir o endurecimento

**Faça:** o deploy pelo painel.

**Antes de tudo, no log do deploy:** um aviso `The "..." variable is not set` com um nome que
começa com `aact_` quer dizer que a chave foi lida sem as aspas simples e saiu no log do painel. O
sistema também a recusa, lembrando as aspas simples (`não é uma chave do Asaas` ou `não definida
ou vazia`). Trate a chave como vazada: pare o serviço, gere uma chave nova no Asaas, ponha-a no
editor **entre aspas simples** e faça o deploy de novo. A lista de IPs do passo 7 recusa a chave
vazada fora da VPS ([whitelist de IPs][asaas-ip]); invalidar a antiga é o giro dos segredos
(VÃO 13).

**Se as migrações falharem no primeiro deploy:**
1. Leia o log do `postgres`. `falta VESPER_DONO_VERIFICADOR` (ou `..._SISTEMA_...`) ou
   `o verificador do dono ou do sistema não é SCRAM-SHA-256` quer dizer que o init parou no meio.
   O `migracoes` mostra `Banco de dados indisponível ou login recusado`. Sem erro no init e com o
   login recusado, os verificadores e as URLs não batem (uma linha colada sem as aspas simples,
   por exemplo): o conserto é o mesmo.
2. O init não roda de novo: a pasta de dados já existe, e o Postgres reinicia sem os papéis.
   Consertar o editor e refazer o deploy não basta.
3. Pare o serviço no painel, conserte as linhas do editor (passo 8) e apague o volume, que no
   primeiro deploy ainda não tem dado nenhum:
   ```sh
   docker volume ls --filter name=dados_postgres --format '{{.Name}}'
   docker volume rm <o nome que saiu>
   ```
   Se o `docker volume rm` disser que o volume está em uso, remova antes o contêiner parado:
   `docker rm "$(docker ps -a --filter label=com.docker.compose.service=postgres --format '{{.Names}}')"`.
4. Faça o deploy de novo e volte ao começo deste passo.

Isso vale só para o primeiro deploy: depois que o `planejar` rodou, apagar o volume apaga o banco.

**Confira no log do painel** (cada linha é um JSON; o nome está no campo `evento`):
- `migracoes`: `migracao_concluida` e `permissoes_aplicadas`;
- `sistema`: `agendador_iniciado`, com a `mensagem` `agendador_iniciado horario=08:05
  fuso=America/Sao_Paulo`. Se já passou das 08:05 de São Paulo, logo depois vêm
  `planejar_agendado_iniciado` e `planejar_agendado_terminado`.

**Confira de dentro dos contêineres,** por SSH na VPS. O contêiner se acha pelo label que o
Compose põe (medido localmente; a referência do Compose não o documenta), e o `docker ps`
imprime só o nome ([docker ps][docker-ps]):

```sh
sistema=$(docker ps --filter label=com.docker.compose.service=sistema --format '{{.Names}}')
postgres=$(docker ps --filter label=com.docker.compose.service=postgres --format '{{.Names}}')
echo "$sistema $postgres"   # um nome cada; se vier mais de um, filtre também por com.docker.compose.project

docker exec "$sistema" sh -c 'grep -E "^(NoNewPrivs|CapEff):" /proc/1/status; touch /prova'
docker exec "$postgres" grep -E '^NoNewPrivs:' /proc/1/status
docker exec "$postgres" awk 'NR>1 && $2=="00000000"' /proc/net/route
docker exec "$sistema" awk 'NR>1 && $2=="00000000"' /proc/net/route
docker ps -a --filter label=com.docker.compose.service=migracoes --format '{{.Names}} {{.Status}}'
docker network ls
```

O esperado:
- no `sistema`: `NoNewPrivs: 1`, `CapEff: 0000000000000000` e
  `touch: cannot touch '/prova': Read-only file system`;
- no `postgres`: `NoNewPrivs: 1`;
- a rota padrão: **nenhuma linha** no `postgres` (a rede `interna` não tem saída) e uma linha no
  `sistema` (a rede `saida`);
- as migrações: `Exited (0)`. O endurecimento delas foi medido na prova do zero, com o mesmo
  arquivo (`provas/producao/prova_do_zero.py`);
- o `docker network ls`: as redes do projeto terminam em `_interna` e `_saida`. Uma rede a mais
  ligada aos serviços é o VÃO 3.

Se o `postgres` tiver rota padrão, o Easypanel o ligou a uma rede com saída (VÃO 3). Se algum
valor não bater, o painel não aplicou uma chave do endurecimento (VÃO 14). Nos dois casos, pare
o serviço (passo 11) e registre o que viu.

## 10. Conferir o primeiro `planejar`

**Faça:** rode uma vez à mão, por SSH:

```sh
docker exec "$sistema" vesper-cobranca planejar
```

Rodar à mão no mesmo dia do agendado não duplica nada: o `planejar` é idempotente (ADR-0001) e
não mexe na linha do dia do agendador.

**Confira:**
- a saída é só JSON: `lembrete_do_dia`, `nao_planejada` e `resumo_do_planejar`;
- os ids do Asaas (`pay_`, `cus_`) podem aparecer, mas **nunca** nome, telefone, e-mail ou valor;
- no dia seguinte, depois das 08:05 de São Paulo (11:05 em UTC, o fuso do campo `momento`),
  `docker logs --since 24h "$sistema"` mostra `planejar_agendado_iniciado dia=...` e
  `planejar_agendado_terminado dia=... codigo=0`.

Se a saída for `Sincronização falhou (motivo=http_403): nada foi planejado` (código 1), o Asaas
recusou o IP: confira a lista do passo 7. Nada é planejado com a consulta falha (falha fechada).

## 11. Como desligar

**Faça:** pare o serviço Compose no painel. Nada é enviado nesta parte, então não há o que
desfazer. Não apague o volume `dados_postgres` sem querer apagar o banco (a exceção é o init que
falhou no primeiro deploy, passo 9).

Se a chave do Asaas puder ter vazado: gere outra no Asaas, troque no editor de ambiente e faça
o deploy de novo. O giro das senhas do banco é o VÃO 13.

**Pare e registre o que viu** se aparecer:
- `variable is not set` no log do deploy: a chave vazou (passo 9);
- `planejar_agendado_sem_termino`: a rodada do dia começou e não terminou. Ela não é repetida
  sozinha (VÃO 15);
- `erro_inesperado` em qualquer serviço;
- `Read-only file system` no log: algo pediu escrita (VÃO 17);
- nome, telefone, e-mail ou valor em qualquer linha de log;
- uma conferência do passo 9 que não bate.

## 12. VÃOS da operação

A numeração é a da spec (`docs/superpowers/specs/2026-12-10-producao-parte-1.md`). Os VÃOS 10
(permissão na sequência, já medida) e 11 (Dependabot) não são da operação.

- **VÃO 1:** `profiles` e `depends_on` com condição não estão na documentação do Easypanel.
  Como o deploy é `docker compose up --build -d`, vale a do Compose; a prova do zero confere.
- **VÃO 2:** se a interpolação funciona sem "Create .env file", e onde os valores ficam
  guardados no servidor.
- **VÃO 3:** se o painel liga os serviços a uma rede própria. O passo 9 confere com
  `docker network ls` e pela rota padrão.
- **VÃO 4:** shell e TTY para serviço Compose no painel. Este runbook usa SSH e `docker exec`.
- **VÃO 5:** onde ligar o 2FA na interface, e HTTPS ou restrição do painel pela interface.
- **VÃO 6:** retenção dos logs (parte 2).
- **VÃO 7 (Hostinger):** se o firewall deixa passar as respostas das conexões que a VPS abre. A
  página diz que mudança de regra vale só para conexões novas e que as estabelecidas ficam, mas
  não fala das respostas; o primeiro `planejar` confere. O número máximo de regras não está
  escrito (só o mínimo de uma). A página das chaves SSH não diz se adicionar a chave desliga a
  senha; o passo 3 desliga no `sshd`.
- **VÃO 8 (Asaas):** a lista aceita um IP ou um intervalo de até 50 endereços; CIDR e IPv6 não
  estão documentados, nem se a lista vale por chave ou por conta (a da conta-pai é herdada pelas
  subcontas). O caminho na página é Menu do usuário → Integrações → Segurança; "Mecanismos de
  segurança" aparece só como título de link ([whitelist de IPs][asaas-ip]). O formato antigo da
  chave não está descrito.
- **VÃO 9:** se o painel responde em `127.0.0.1:3000` dentro da VPS (passo 5).
- **VÃO 12:** o superusuário ainda entra pela rede interna com senha; a linha `reject` no
  `pg_hba` fica para a parte 2.
- **VÃO 13:** giro dos segredos (parte 2).
- **VÃO 14:** a documentação do Easypanel não fala de `read_only`, `cap_drop`, `security_opt`
  nem `tmpfs`. O passo 9 confere de dentro dos contêineres.
- **VÃO 15:** nova tentativa do `planejar` agendado, só para código 1, antes de agendar o
  `enviar` (parte 3). Rodada sem término nunca é repetida sozinha.
- **VÃO 16:** o backend de build (`hatchling`) não tem versão travada; a imagem o baixa do PyPI
  ao construir.
- **VÃO 17:** a necessidade de escrita do `agendar` e do `planejar` não foi medida com
  `read_only`. Se aparecer `Read-only file system`, o caminho entra como `tmpfs` medido.

[asaas-auth]: https://docs.asaas.com/docs/autentica%C3%A7%C3%A3o-1
[asaas-ip]: https://docs.asaas.com/docs/whitelist-de-ips
[asaas-criticas]: https://docs.asaas.com/docs/como-testar-a%C3%A7%C3%B5es-cr%C3%ADticas
[docker-ps]: https://docs.docker.com/reference/cli/docker/container/ls/
[ep-compose]: https://easypanel.io/docs/services/compose
[ep-2fa]: https://easypanel.io/docs/api-reference/two-factor-authentication/enable
[ep-2fa-log]: https://easypanel.io/changelog/2-38-1
[ep-manutencao]: https://easypanel.io/docs/maintenance
[ho-easypanel]: https://www.hostinger.com/support/8703798-how-to-use-the-easypanel-vps-template
[ho-firewall]: https://www.hostinger.com/support/8172641-how-to-use-a-managed-vps-firewall-at-hostinger/
[ho-seguranca]: https://www.hostinger.com/tutorials/vps-security/
[ho-ssh]: https://www.hostinger.com/support/4792364-how-to-use-ssh-keys-at-hostinger-vps/
[man-ssh]: https://manpages.ubuntu.com/manpages/noble/man1/ssh.1.html
[man-sshd]: https://manpages.ubuntu.com/manpages/noble/man8/sshd.8.html
[man-sshd-config]: https://manpages.ubuntu.com/manpages/noble/man5/sshd_config.5.html
[ub-passwd]: https://manpages.ubuntu.com/manpages/noble/man1/passwd.1.html
[ub-updates]: https://ubuntu.com/server/docs/how-to/software/automatic-updates/
