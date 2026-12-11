# Runbook da produção, parte 1

**A chave de produção do Asaas só entra (passos 7 em diante) depois que as partes 2a, 2b e 2c
estiverem no `main`.** Os passos 1 a 6 não usam segredo e podem ser feitos antes.

Para o Gabriel executar. Esta parte põe no ar o agendador: às 08:05 de São Paulo ele roda o
`planejar` uma vez por dia, com a reserva do dia no banco. **Nada é enviado:** o `enviar` em
produção recusa com código 2, antes do banco e do Asaas.

Cada afirmação sobre a Hostinger, o Easypanel, o Asaas e o Ubuntu leva o link da página oficial,
conferida em 2026-12-10 (os passos 1, 2 e 5, em 2026-12-11). O que as páginas não dizem está
nos [VÃOS](#12-vãos-da-operação).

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

## 1. Criar a VPS, sem painel

**Faça:** no hPanel, crie a VPS KVM 1 com o **Ubuntu 24.04 da aba Plain OS**: só o sistema, sem
painel nem outro programa ([sistema operacional da VPS][ho-so]). Na mesma criação:
- adicione a sua chave Ed25519. Ela pode entrar na criação da VPS, na reinstalação ou depois
  ([chaves SSH][ho-ssh]);
- se a criação pedir a senha do root, use uma longa e aleatória, do gerenciador de senhas. Até o
  passo 3 desligar a senha no `sshd`, a 22 aceita conexão de qualquer origem (passo 2), e essa
  senha é o que segura quem tenta adivinhar senhas;
- anote o IP público: o v4 e, se houver, o v6.

**Não use o modelo Ubuntu 24.04 com o Easypanel pré-instalado.** Ele liga a VPS com o painel no
ar, e na primeira visita a `http://IP:3000` o painel pede para criar a conta de administrador
([modelo do Easypanel][ho-easypanel]): quem chegar primeiro fica com ela. Entre ligar a VPS e
ativar o firewall do passo 2, essa tela ficaria aberta para a internet. Aqui o Easypanel só é
instalado no passo 5, com o firewall provado e o SSH travado.

Se a VPS já foi criada com esse modelo, troque o sistema antes de seguir: OS & Panel → Operating
System → aba Plain OS → Ubuntu 24.04 → Change OS, com a chave e a senha como acima. A troca apaga
tudo o que está na VPS ([sistema operacional da VPS][ho-so]).

**Confira:** a VPS aparece como em execução no hPanel, com o Ubuntu 24.04 e sem painel, e você
tem o IP. A chave aparece na aba SSH keys de Settings ([chaves SSH][ho-ssh]). O plano tem pelo
menos 2 GB de RAM, o mínimo do instalador do Easypanel ([instalação do Easypanel][ep-instalar]).

## 2. Firewall do hPanel: só o SSH

Este passo e o 3 vêm antes de qualquer painel.

**Faça:** no painel da VPS, em Security → Firewall, crie um grupo, adicione **uma** regra de
aceitação TCP na porta 22 e nada mais, ative o grupo no servidor e clique em "Apply changes"
([firewall][ho-firewall]).
- Depois de ativado, o firewall descarta todo o tráfego que não tenha regra de aceitação. Ele
  filtra antes de o tráfego chegar ao servidor, em IPv4 e IPv6 ([firewall][ho-firewall]).
- Mudança de regra vale só para conexões novas; as estabelecidas ficam como estão
  ([firewall][ho-firewall]).
- Use este firewall, e não o `ufw` dentro da VPS: o Docker desvia o tráfego das portas que
  publica antes das regras do `ufw` ([Docker e ufw][docker-ufw]). O do hPanel filtra antes do
  servidor, então vale também para as portas que o Easypanel abrir no passo 5.

**Confira, da sua máquina:** a 22 responde.

```sh
# Linux ou macOS
nc -vz -w 5 IP 22
```
```powershell
# Windows
Test-NetConnection IP -Port 22 | Select-Object RemotePort, TcpTestSucceeded
```

A 3000, a 80 e a 443 ainda não têm nada escutando: não responder agora não prova nada. A prova de
que o firewall as fecha vem no passo 5, item 1, com um servidor de teste escutando na 3000, antes
de instalar o painel.

## 3. SSH só por chave, sem root

O passo não depende de a chave no hPanel desligar a senha: a página das chaves não diz que
desliga (VÃO 7). Quem desliga é o `sshd`.

**Faça:**
1. Entre como root pela chave do passo 1: `ssh root@IP`. Se a chave não estiver na aba SSH keys
   de Settings, adicione-a lá ([chaves SSH][ho-ssh]). **Mantenha esta sessão aberta até o fim do
   passo.**
2. Crie o seu usuário de administração no grupo `sudo` ([segurança da VPS][ho-seguranca]) e dê a
   ele só a sua chave:
   ```sh
   adduser <usuario>
   usermod -aG sudo <usuario>
   install -d -m 700 -o <usuario> -g <usuario> /home/<usuario>/.ssh
   grep -v 'hostinger-managed-key' /root/.ssh/authorized_keys > /home/<usuario>/.ssh/authorized_keys
   chown <usuario>:<usuario> /home/<usuario>/.ssh/authorized_keys
   chmod 600 /home/<usuario>/.ssh/authorized_keys
   ssh-keygen -lf /home/<usuario>/.ssh/authorized_keys
   ```
   O Web Console da Hostinger grava no `authorized_keys` do root chaves temporárias com o
   comentário `#hostinger-managed-key` ([chaves SSH][ho-ssh]). Copiadas, elas ficariam no arquivo
   do seu usuário, que tem sudo. O `ssh-keygen -lf` mostra a impressão digital de cada chave do
   arquivo ([ssh-keygen][man-ssh-keygen]).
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
- o `ssh-keygen -lf` do item 2 mostra **uma** impressão digital, igual à de
  `ssh-keygen -lf ~/.ssh/id_ed25519.pub` na sua máquina;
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

## 5. Easypanel: instalar, conferir o firewall, túnel, conta e 2FA

A [instalação do Easypanel][ep-instalar] manda rodar `curl -sSL https://get.easypanel.io | sh`
como root, num Ubuntu novo com pelo menos 2 GB de RAM e as portas 80 e 443 livres. Aqui o mesmo
script é baixado para um arquivo, conferido e lido, e só então roda como root:
- é o mesmo script da página, do mesmo endereço ([script do instalador][ep-script]);
- você vê o que vai rodar como root antes de rodar;
- com o `curl ... | sh`, se a conexão cair no meio, o `sh` executa o script pela metade. Com o
  arquivo, nada roda antes de ele estar inteiro.

**Faça:**
1. **Prove o firewall antes de instalar,** com algo escutando na 3000. Na sua sessão na VPS
   (usuário comum: a 3000 não precisa de root), suba um servidor de teste numa pasta vazia. Ele
   escuta em todas as interfaces ([http.server][py-http]):
   ```sh
   python3 -m http.server 3000 --directory "$(mktemp -d)"
   ```
   Num segundo terminal na VPS, `curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000`
   tem de imprimir `200`. Da sua máquina, pelo menos dois minutos depois do "Apply changes" do
   passo 2 (a mudança leva até dois minutos; [firewall][ho-firewall]):
   ```sh
   # Linux ou macOS
   for porta in 22 3000; do nc -vz -w 5 IP "$porta"; done
   for porta in 22 3000; do nc -6 -vz -w 5 IPv6 "$porta"; done   # se a sua rede tiver IPv6
   ```
   ```powershell
   # Windows
   foreach ($porta in 22, 3000) { Test-NetConnection IP -Port $porta | Select-Object RemotePort, TcpTestSucceeded }
   foreach ($porta in 22, 3000) { Test-NetConnection IPv6 -Port $porta | Select-Object RemotePort, TcpTestSucceeded }   # se a sua rede tiver IPv6
   ```
   - A 22 tem de responder e a 3000 não. Se a 3000 responder, **não instale:** o grupo do
     firewall não está ativo ou não foi aplicado. Conserte o passo 2 e repita este item.
   - A 80 e a 443 não precisam de teste à parte: o firewall descarta todo tráfego sem regra de
     aceitação ([firewall][ho-firewall]), e a 3000 fechada com algo escutando prova que o grupo
     está valendo.
   - Sem IPv6 na sua rede, o v6 fica sem medir: registre isso.

   Pare o servidor de teste com Ctrl+C.
2. Na sessão do seu usuário, na pasta dele, baixe e confira o script:
   ```sh
   curl -fsSL https://get.easypanel.io -o easypanel.sh; echo "curl saiu com $?"
   sh -n easypanel.sh && echo "sintaxe ok"
   tail -n 4 easypanel.sh
   less easypanel.sh
   ```
   - `curl saiu com 0`. Com `-f`, uma resposta HTTP 400 ou maior sai com 22; 18 é arquivo
     parcial e 56, falha ao receber os dados ([curl][man-curl]). A página do `curl` não diz que
     código um corte no meio dá; por isso as duas conferências seguintes.
   - `sintaxe ok`: o `sh -n` lê os comandos sem executar nenhum ([dash][man-dash], o
     interpretador padrão do sistema) e acusa um corte no meio de um bloco.
   - O `tail` mostra, no fim, o `docker run` que termina em `easypanel/easypanel setup`, o mesmo
     do método manual da [instalação do Easypanel][ep-instalar]. Um arquivo que termina antes
     disso veio cortado.
   - No `less`, o script (lido em 2026-12-11, com 72 linhas) faz, nesta ordem: recusa rodar sem
     root, no macOS e dentro de contêiner; recusa se algo escuta na 80 ou na 443; instala o
     Docker do repositório oficial (`download.docker.com`) se não houver; sai de um swarm que
     exista; baixa `easypanel/easypanel:latest` e roda o setup. Se ele fizer algo fora disso
     (outro endereço de download, outro comando), não rode: pare e registre o que viu.
3. Rode como root e volte ao seu usuário:
   ```sh
   sudo -i
   sh /home/<usuario>/easypanel.sh
   exit
   ```
   O script recusa rodar sem root ([script do instalador][ep-script]). O `PermitRootLogin no` do
   passo 3 continua valendo: o root entra só pelo `sudo -i`, a partir da sua sessão.

   **Não abra `http://IP:3000`,** que a [instalação do Easypanel][ep-instalar] manda abrir para
   criar o administrador: o painel só se abre pelo túnel (item 6).
4. Ainda na VPS, confira que o painel está no ar:
   ```sh
   curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000
   ```
   Tem de imprimir um código HTTP, e não `000`. Se não responder em `127.0.0.1`, tente
   `http://IP:3000` de dentro da VPS (VÃO 9).
5. **Da sua máquina,** confira que só a 22 responde, agora com o painel escutando:
   ```sh
   # Linux ou macOS
   for porta in 22 3000 80 443; do nc -vz -w 5 IP "$porta"; done
   for porta in 22 3000 80 443; do nc -6 -vz -w 5 IPv6 "$porta"; done   # se a sua rede tiver IPv6
   ```
   ```powershell
   # Windows
   foreach ($porta in 22, 3000, 80, 443) { Test-NetConnection IP -Port $porta | Select-Object RemotePort, TcpTestSucceeded }
   foreach ($porta in 22, 3000, 80, 443) { Test-NetConnection IPv6 -Port $porta | Select-Object RemotePort, TcpTestSucceeded }   # se a sua rede tiver IPv6
   ```
   Se a 3000, a 80 ou a 443 responder, **o painel ficou exposto à internet. Não abra o painel e
   reinstale como no item 7, sem olhar a tela.** O painel comanda o Docker do servidor, e quem
   comanda o Docker tem privilégio de root ([grupo docker][docker-grupo]): quem chegou antes pode
   ter deixado acesso e apagado a conta, e a tela de criação pode ter voltado.
6. Abra o túnel da sua máquina e deixe o terminal aberto:
   ```sh
   ssh -o ExitOnForwardFailure=yes -N -L 3000:127.0.0.1:3000 <usuario>@IP
   ```
   O `-N` não roda comando remoto, e o `-L` encaminha a porta ([ssh][man-ssh]). Com
   `ExitOnForwardFailure=yes`, o `ssh` sai se não conseguir abrir o encaminhamento
   ([ssh_config][man-ssh-config]), por exemplo se outro programa da sua máquina já usa a 3000.
   Sem isso, `localhost:3000` mostraria esse outro programa.
7. Abra `http://localhost:3000`. **Tem de aparecer a tela de criação da conta de
   administrador.** Se aparecer a tela de login, alguém criou a conta antes de você:
   - pare e não digite senha nenhuma; registre o que viu;
   - reinstale a VPS em OS & Panel → Operating System → Reinstall, que apaga tudo e refaz o
     mesmo sistema ([sistema operacional da VPS][ho-so]), com a chave e uma senha nova do root,
     como no passo 1 ([chaves SSH][ho-ssh]: a chave pode entrar na reinstalação);
   - recomece do Confira do passo 1. Confira que o firewall continua ativo e o IP é o mesmo
     (VÃO 20), refaça os passos 3 e 4, que o sistema novo não tem, e prove o firewall (item 1)
     antes de instalar de novo;
   - a chave do servidor muda com a reinstalação: na sua máquina, apague a antiga com
     `ssh-keygen -R IP` antes de entrar ([ssh-keygen][man-ssh-keygen]).
8. Crie a conta de administrador, com senha do gerenciador de senhas
   ([instalação do Easypanel][ep-instalar]).
9. Ligue o 2FA. Ele existe ([API do 2FA][ep-2fa]; o [changelog 2.38.1][ep-2fa-log] passa a pedir a
   senha atual para ligar ou desligar), mas onde fica na interface não está documentado (VÃO 5).
10. Para atualizar o painel depois: pela barra de navegação, ou como root
    ([manutenção][ep-manutencao]):
    `sudo sh -c 'docker image pull easypanel/easypanel && docker service update easypanel --force'`.

**Confira:**
- com o servidor de teste escutando, a 3000 não respondeu de fora (item 1);
- o `curl` saiu com 0, o `sh -n` passou e o arquivo termina no `easypanel/easypanel setup`
  (item 2);
- dentro da VPS o painel responde, e de fora só a 22 (itens 4 e 5);
- pelo túnel apareceu a tela de criação da conta, e não a de login (item 7);
- o 2FA pede o código num login novo.

Se o túnel não abrir o painel, ele pode não responder em `127.0.0.1` dentro da VPS (VÃO 9): use o
IP público, por dentro dela: `ssh -o ExitOnForwardFailure=yes -N -L 3000:IP:3000 <usuario>@IP`.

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
   sudo docker volume ls --filter name=dados_postgres --format '{{.Name}}'
   sudo docker volume rm <o nome que saiu>
   ```
   Se o `docker volume rm` disser que o volume está em uso, remova antes o contêiner parado:
   `sudo docker rm "$(sudo docker ps -a --filter label=com.docker.compose.service=postgres --format '{{.Names}}')"`.
4. Faça o deploy de novo e volte ao começo deste passo.

Isso vale só para o primeiro deploy: depois que o `planejar` rodou, apagar o volume apaga o banco.

**Confira no log do painel** (cada linha é um JSON; o nome está no campo `evento`):
- `migracoes`: `migracao_concluida`, `permissoes_aplicadas` e `limites_aplicados`;
- `sistema`: `agendador_iniciado`, com a `mensagem` `agendador_iniciado horario=08:05
  fuso=America/Sao_Paulo`. Se já passou das 08:05 de São Paulo, logo depois vêm
  `planejar_agendado_iniciado` e `planejar_agendado_terminado`.

**Confira de dentro dos contêineres,** por SSH na VPS. O contêiner se acha pelo label que o
Compose põe (medido localmente; a referência do Compose não o documenta), e o `docker ps`
imprime só o nome ([docker ps][docker-ps]). Os comandos `docker` deste runbook vão com `sudo`: o
seu usuário não entra no grupo `docker`, que dá privilégio de root ([grupo docker][docker-grupo]).

```sh
sistema=$(sudo docker ps --filter label=com.docker.compose.service=sistema --format '{{.Names}}')
postgres=$(sudo docker ps --filter label=com.docker.compose.service=postgres --format '{{.Names}}')
echo "$sistema $postgres"   # um nome cada; se vier mais de um, filtre também por com.docker.compose.project

sudo docker exec "$sistema" sh -c 'grep -E "^(NoNewPrivs|CapEff):" /proc/1/status; touch /prova'
sudo docker exec "$postgres" grep -E '^NoNewPrivs:' /proc/1/status
sudo docker exec "$postgres" awk 'NR>1 && $2=="00000000"' /proc/net/route
sudo docker exec "$sistema" awk 'NR>1 && $2=="00000000"' /proc/net/route
sudo docker ps -a --filter label=com.docker.compose.service=migracoes --format '{{.Names}} {{.Status}}'
sudo docker network ls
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
sudo docker exec "$sistema" vesper-cobranca planejar
```

Rodar à mão no mesmo dia do agendado não duplica nada: o `planejar` é idempotente (ADR-0001) e
não mexe na linha do dia do agendador.

**Confira:**
- a saída é só JSON: `lembrete_do_dia`, `nao_planejada` e `resumo_do_planejar`;
- os ids do Asaas (`pay_`, `cus_`) podem aparecer, mas **nunca** nome, telefone, e-mail ou valor;
- no dia seguinte, depois das 08:05 de São Paulo (11:05 em UTC, o fuso do campo `momento`),
  `sudo docker logs --since 24h "$sistema"` mostra `planejar_agendado_iniciado dia=... tentativa=1`
  e `planejar_agendado_terminado dia=... tentativa=1 codigo=0`.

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
- `planejar_agendado_sem_termino`: a rodada do dia começou e não terminou (o contêiner caiu no
  meio). Ela não é repetida sozinha;
- `planejar_agendado_terminado` com `codigo` diferente de 0, em WARNING:
  - código 1 (falha geral: a sincronização ou o planejamento não chegou ao fim): o agendador tenta
    de novo até 3 vezes no mesmo dia, 30 minutos depois do fim da anterior
    (`planejar_agendado_nova_tentativa`). Anote se a última também falhou
    (`planejar_agendado_sem_nova_tentativa`);
  - código 3 (concluído com falhas parciais): não há nova tentativa. Veja os `nao_planejada` da
    rodada: cada um diz a cobrança e o motivo;
  - código 124 (`planejar_agendado_tempo_esgotado`): o `planejar` passou do tempo máximo e foi
    encerrado. Não é repetido (VÃO 23);
- `banco_indisponivel` com `erro=QueryCanceled` ou `erro=LockNotAvailable`: um comando passou dos
  limites do banco (30 s por comando, 5 s esperando uma trava). A mensagem na tela fala da URL e
  do Postgres fora do ar, mas o banco está no ar. No `planejar` agendado é falha geral (código 1),
  com nova tentativa; no `agendar`, o contêiner reinicia;
- `erro_inesperado` em qualquer serviço;
- `Read-only file system` no log: algo pediu escrita (VÃO 17);
- nome, telefone, e-mail ou valor em qualquer linha de log;
- uma conferência do passo 9 que não bate.

## 12. VÃOS da operação

A numeração é a da spec (`docs/superpowers/specs/2026-12-10-producao-parte-1.md`). Os VÃOS 10
(permissão na sequência, já medida) e 11 (Dependabot) não são da operação. Os VÃOS 18 a 20 vieram
em 2026-12-11, com a VPS criada sem o painel, e não estão na spec. Os VÃOS 21 a 25 vieram da parte
2a (`docs/superpowers/specs/2026-12-11-producao-parte-2a.md`).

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
- **VÃO 12 (fechado em 2026-12-11, parte 2a):** o `02-rede.sh` põe `host all vesper_super all
  reject` no `pg_hba` no primeiro init, e a prova do zero confere que o superusuário é recusado
  pela rede interna. Ficou: dentro do contêiner do Postgres, o socket local e o loopback seguem em
  `trust` (o padrão do `initdb` da imagem, medido), para o `psql` do operador e o healthcheck. O
  init só roda com o volume vazio.
- **VÃO 13:** giro dos segredos (parte 2).
- **VÃO 14:** a documentação do Easypanel não fala de `read_only`, `cap_drop`, `security_opt`
  nem `tmpfs`. O passo 9 confere de dentro dos contêineres.
- **VÃO 15 (fechado em 2026-12-11, parte 2a):** nova tentativa do `planejar` agendado só para o
  código 1 (falha geral): até 4 tentativas no dia, cada uma 30 minutos depois do fim da anterior,
  e só se esse instante ainda cair no mesmo dia de São Paulo. Rodada sem término, código 3 e
  código 124 nunca são repetidos sozinhos.
- **VÃO 16:** o backend de build (`hatchling`) não tem versão travada; a imagem o baixa do PyPI
  ao construir.
- **VÃO 17:** a necessidade de escrita do `agendar` e do `planejar` não foi medida com
  `read_only`. Se aparecer `Read-only file system`, o caminho entra como `tmpfs` medido.
- **VÃO 18 (Easypanel):** o script do instalador não tem hash publicado para conferir. "Inteiro"
  quer dizer: o `curl` saiu com 0, o `sh -n` passou e o arquivo termina no setup (passo 5). O
  script pode mudar sem aviso; o que o passo 5 descreve foi lido em 2026-12-11. A imagem
  `easypanel/easypanel:latest` também não é fixada: ler o script não cobre o que a imagem faz.
- **VÃO 19 (Easypanel):** como o setup publica a 3000, a 80 e a 443, e em que interfaces, não está
  documentado: o script não tem `-p`, só roda o `easypanel/easypanel setup`. O Docker desvia o
  tráfego das portas publicadas antes das regras do `ufw` ([Docker e ufw][docker-ufw]); o firewall
  do hPanel filtra antes do servidor e cobre todas. O passo 5 mede de dentro e de fora.
- **VÃO 20 (Hostinger):** se reinstalar a VPS mantém o IP e o grupo do firewall ativo. A página
  só diz que a reinstalação apaga tudo ([sistema operacional da VPS][ho-so]). O passo 5 manda
  conferir os dois.
- **VÃO 21:** o `planejar` morto no tempo máximo não leva junto processos que ele tenha aberto.
  Hoje ele não abre nenhum. Se um dia abrir, matar o grupo (`start_new_session` e `killpg`), o que
  só se testa no Linux.
- **VÃO 22:** o `pg_dump` da parte 2b e os limites do banco. Medir na 2b que o `pg_dump` zera os
  três na sessão dele.
- **VÃO 23:** um dia com o Asaas lento a ponto de estourar os 79 minutos fica sem `planejar` até o
  dia seguinte, porque o 124 não é repetido. O alerta é da parte 2c.
- **VÃO 24:** o tempo máximo é uma conta, não uma medida contra o Asaas de produção. A primeira
  semana mostra o tempo real, pelo `momento` de `planejar_agendado_iniciado` e de
  `planejar_agendado_terminado`.
- **VÃO 25:** um erro inesperado depois que o plano do dia foi gravado sai com 1 e tem nova
  tentativa. Se for um bug que se repete, são até 3 rodadas a mais (156 requisições), e cada uma
  pode cancelar os lembretes de hoje de uma cobrança cuja reconsulta falhe. Ele sai em ERROR
  (`erro_inesperado`), e o término, em WARNING.

[asaas-auth]: https://docs.asaas.com/docs/autentica%C3%A7%C3%A3o-1
[asaas-ip]: https://docs.asaas.com/docs/whitelist-de-ips
[asaas-criticas]: https://docs.asaas.com/docs/como-testar-a%C3%A7%C3%B5es-cr%C3%ADticas
[docker-grupo]: https://docs.docker.com/engine/install/linux-postinstall/
[docker-ps]: https://docs.docker.com/reference/cli/docker/container/ls/
[docker-ufw]: https://docs.docker.com/engine/network/packet-filtering-firewalls/
[ep-compose]: https://easypanel.io/docs/services/compose
[ep-instalar]: https://easypanel.io/docs
[ep-2fa]: https://easypanel.io/docs/api-reference/two-factor-authentication/enable
[ep-2fa-log]: https://easypanel.io/changelog/2-38-1
[ep-manutencao]: https://easypanel.io/docs/maintenance
[ep-script]: https://get.easypanel.io
[ho-easypanel]: https://www.hostinger.com/support/8703798-how-to-use-the-easypanel-vps-template
[ho-firewall]: https://www.hostinger.com/support/8172641-how-to-use-a-managed-vps-firewall-at-hostinger/
[ho-seguranca]: https://www.hostinger.com/tutorials/vps-security/
[ho-so]: https://www.hostinger.com/support/4965922-how-to-change-the-operating-system-of-your-vps-at-hostinger/
[ho-ssh]: https://www.hostinger.com/support/4792364-how-to-use-ssh-keys-at-hostinger-vps/
[man-curl]: https://curl.se/docs/manpage.html
[man-dash]: https://manpages.ubuntu.com/manpages/noble/man1/dash.1.html
[man-ssh]: https://manpages.ubuntu.com/manpages/noble/man1/ssh.1.html
[man-ssh-config]: https://manpages.ubuntu.com/manpages/noble/man5/ssh_config.5.html
[man-ssh-keygen]: https://manpages.ubuntu.com/manpages/noble/man1/ssh-keygen.1.html
[man-sshd]: https://manpages.ubuntu.com/manpages/noble/man8/sshd.8.html
[man-sshd-config]: https://manpages.ubuntu.com/manpages/noble/man5/sshd_config.5.html
[py-http]: https://docs.python.org/3/library/http.server.html
[ub-passwd]: https://manpages.ubuntu.com/manpages/noble/man1/passwd.1.html
[ub-updates]: https://ubuntu.com/server/docs/how-to/software/automatic-updates/
