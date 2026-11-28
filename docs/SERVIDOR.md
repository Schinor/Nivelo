# Servidor (VPS)

Endurecimento da VPS do Nivelo (ADR 017). Os comandos são para Debian 12 ou Ubuntu 24.04. Rode na ordem; cada bloco termina com um **Confirme**.

> **Antes de fechar o SSH por senha**, deixe uma segunda sessão SSH aberta, com a chave já funcionando. Se algo der errado, é por ela que você desfaz.

## 1. Usuário de deploy e chave SSH

```bash
# como root, no primeiro acesso
adduser --disabled-password --gecos "" nivelo
usermod -aG sudo nivelo
install -d -m 700 -o nivelo -g nivelo /home/nivelo/.ssh
# cole a SUA chave pública (a da sua máquina) e, numa linha separada, a do deploy (passo 6)
nano /home/nivelo/.ssh/authorized_keys
chown nivelo:nivelo /home/nivelo/.ssh/authorized_keys && chmod 600 /home/nivelo/.ssh/authorized_keys
```

**Confirme:** de outra janela, `ssh nivelo@<ip>` entra sem pedir senha e `sudo -v` funciona.

## 2. SSH só por chave e sem login de root

```bash
sudo tee /etc/ssh/sshd_config.d/10-nivelo.conf > /dev/null <<'EOF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
MaxAuthTries 3
EOF
sudo sshd -t && sudo systemctl reload ssh
```

**Confirme:** `ssh root@<ip>` é recusado e `ssh -o PubkeyAuthentication=no nivelo@<ip>` também. A sessão que já estava aberta continua de pé.

## 3. Firewall (ufw)

```bash
sudo apt-get update && sudo apt-get install -y ufw
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

> **Atenção: o Docker passa por cima do ufw.** O Docker escreve as próprias regras de iptables para as portas em `ports:`, e elas ficam abertas para a internet mesmo com o ufw fechado. Por isso o `docker-compose.yml` publica **só** 80 e 443 (o Caddy). Banco, Redis, Garage, auth-service e log-service não têm `ports:` e não podem ganhar. O acesso administrativo ao banco é pelo túnel SSH do passo 8.

**Confirme:** `sudo ufw status verbose` mostra só 22, 80 e 443. De fora da VPS, `nmap -Pn -p 1-65535 <ip>` mostra só essas três abertas.

## 4. fail2ban

```bash
sudo apt-get install -y fail2ban
sudo tee /etc/fail2ban/jail.d/sshd.local > /dev/null <<'EOF'
[sshd]
enabled = true
maxretry = 5
findtime = 10m
bantime = 1h
EOF
sudo systemctl enable --now fail2ban
```

**Confirme:** `sudo fail2ban-client status sshd` mostra a jail ativa.

## 5. Atualizações automáticas de segurança

```bash
sudo apt-get install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades   # responda "Yes"
```

**Confirme:** `systemctl status unattended-upgrades` ativo e `/etc/apt/apt.conf.d/20auto-upgrades` com `"1"` nas duas linhas.

## 6. Docker e a pasta do Nivelo

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker nivelo        # saia e entre de novo no SSH
sudo install -d -m 750 -o nivelo -g nivelo /opt/nivelo /opt/nivelo/certs /opt/nivelo/backups
```

O deploy (GitHub Actions) entra com uma chave própria, só para isso:

```bash
# na SUA máquina
ssh-keygen -t ed25519 -N "" -C "deploy-nivelo" -f ./deploy-nivelo
# a pública vai no authorized_keys do usuário nivelo (passo 1);
# a privada vai no secret VPS_SSH_KEY do repositório e depois é apagada da sua máquina
ssh-keyscan -t ed25519 <ip>           # a saída vai no secret VPS_KNOWN_HOSTS
```

O `.env` de produção fica em `/opt/nivelo/.env`, com permissão `600`, e **nunca** vai para o git. Os nomes das variáveis estão no `.env.example`. Gere cada segredo com `openssl rand -hex 32`.

**Confirme:** `docker run --rm hello-world` funciona com o usuário `nivelo`, e `ls -l /opt/nivelo/.env` mostra `-rw-------`.

## 7. Cloudflare e certificado de origem

1. No painel da Cloudflare, aponte o registro `A` do domínio (`NIVELO_DOMINIO`) para o IP da VPS, com o **proxy ligado** (nuvem laranja).
2. **SSL/TLS → Overview:** modo **Full (strict)**.
3. **SSL/TLS → Origin Server → Create Certificate:** RSA ou ECC, o domínio e o `*.` dele, validade de 15 anos. Salve o certificado em `/opt/nivelo/certs/origem.pem` e a chave em `/opt/nivelo/certs/origem-chave.pem` (`chmod 600` na chave). A chave só aparece uma vez.
4. **SSL/TLS → Edge Certificates:** ligue **Always Use HTTPS**.

O Caddy usa esse certificado (`caddy/Caddyfile`) e só aceita o IP do cliente (`CF-Connecting-IP`) quando a conexão vem das faixas da Cloudflare.

**Confirme:** depois do deploy, `curl -sI https://<domínio>/health/ready` responde `200`, com `server: cloudflare`.

## 8. Acesso administrativo ao banco (túnel SSH)

O PostgreSQL não tem porta publicada. Para usar um cliente na sua máquina:

```bash
# na VPS, descubra o IP do container na rede interna
docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $(docker compose -f /opt/nivelo/docker-compose.yml ps -q postgres)
# na sua máquina: o túnel leva a porta local 15432 até o container
ssh -N -L 15432:<ip-do-container>:5432 nivelo@<ip>
psql "postgresql://postgres@127.0.0.1:15432/nivelo"
```

Ou, sem túnel: `docker compose exec postgres psql -U postgres nivelo` na própria VPS.

## 9. Monitor externo

Cadastre um monitor HTTP(S) num serviço externo (UptimeRobot, Better Stack ou similar) para `https://<domínio>/health/ready`, de 5 em 5 minutos, com alerta por e-mail. O `/health/ready` responde 200 só com o banco e o auth-service no ar.

**Confirme:** pare a API (`docker compose stop api`) e veja o alerta chegar; depois `docker compose start api`.

## 10. Memória

Os limites de cada container estão no `docker-compose.yml` (`mem_limit`, 2,7 GiB somados; medido em 28/11 sem carga: ~1,1 GiB em uso). Depois de uma semana de uso normal, confira:

```bash
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}'
```

Nada deve passar de ~80 % do próprio limite. Se passar, ajuste o limite no compose (com ADR, regra 5 do `CLAUDE.md`). Prometheus e Grafana são os primeiros a sair se a VPS não tiver memória.
