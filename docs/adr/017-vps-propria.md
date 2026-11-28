# ADR 017 — VPS própria no lugar da stack do professor

- **Status:** aceito (28/11/2026); só o domínio fica para depois (variável `NIVELO_DOMINIO`)
- **Data:** 27/11/2026
- **Substitui:** a regra de "infra congelada" (mesma stack, sem container novo, sem porta nova)

## Contexto

O Nivelo nasceu na stack do professor, que dava domínio, proxy, Portainer, MariaDB, Redis e Garage prontos, com a regra de não criar containers nem portas. Para virar produto, ele precisa de uma infra própria, sob controle do Marcio, que pode ser compartilhada com os outros SaaS.

## Decisão

- Produção numa VPS própria, com o compose de produção versionado no repositório.
- Só o proxy reverso publica portas (80 e 443). Banco, Redis, Garage, auth-service e log-service ficam só na rede interna; acesso administrativo por túnel SSH.
- Todo container com `mem_limit`, `healthcheck`, `restart: unless-stopped` e rotação de log.
- Imagens continuam no GHCR com tag `sha-<commit>`.
- Backup diário do PostgreSQL (`pg_dump -Fc`) e do bucket, com cópia fora da VPS e teste de restauração documentado.
- Domínio: ainda não registrado. Tudo que depende dele lê a variável `NIVELO_DOMINIO` (proxy, `APP_BASE_URL`, `FRONTEND_URL`, webhook do Stripe, remetente de e-mail).
- Proxy: Caddy, com a Cloudflare na frente (DNS com proxy ligado, SSL em "Full (strict)"). O Caddy usa o certificado de origem da Cloudflare (arquivos no servidor, fora do git), porque o desafio HTTP do Let's Encrypt falha com o "Always Use HTTPS" da Cloudflare. O IP real do cliente vem do cabeçalho `CF-Connecting-IP`, aceito só das faixas de IP da Cloudflare.
- Deploy: depois do CI verde, o GitHub Actions entra por SSH, copia o compose e os arquivos de configuração e roda `docker compose pull && up -d` com a tag `sha-<commit>`. Sem Portainer. Chave SSH e `known_hosts` ficam nos secrets do repositório.
- Infra: um compose só do Nivelo, autocontido (Postgres, Redis, Garage e Caddy dentro dele). Uma stack `plataforma` compartilhada pode ser extraída depois, com novo ADR.
- Dados de produção: começar limpo (só havia contas e assinaturas de teste; o dump da stack antiga fica arquivado fora do repositório).
- Destino do backup fora da VPS: um remote do `rclone` configurado por variáveis (`BACKUP_RCLONE_REMOTE`). O provedor é escolhido na hora de configurar o servidor.

## Consequências

- Segurança e disponibilidade da infra passam a ser do Marcio: endurecimento do SSH, firewall, atualizações e monitor externo.
- O Docker ignora o `ufw` para portas publicadas: nenhuma porta além de 80/443 pode ir para `ports:`.
- A URL de produção, o webhook do Stripe e o `APP_BASE_URL` mudam.
- Os links das evidências da P2 apontam para o subdomínio do professor; a stack antiga só é desligada com o ok dele.
