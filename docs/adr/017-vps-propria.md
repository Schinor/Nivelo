# ADR 017 — VPS própria no lugar da stack do professor

- **Status:** proposto (27/11/2026); as decisões marcadas [DECIDIR] fecham no início da Fase 15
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
- [DECIDIR] Domínio: ____.
- [DECIDIR] Proxy: Caddy (recomendado, TLS automático) ou outro; Cloudflare na frente: sim/não.
- [DECIDIR] Deploy: Portainer ou `docker compose pull && up -d` por SSH pelo GitHub Actions.
- [DECIDIR] Infra comum: Postgres, Redis, Garage e proxy numa stack `plataforma` compartilhada com os outros SaaS (cada um com banco, roles, bucket e usuário ACL do Redis próprios) ou só do Nivelo.
- [DECIDIR] Destino do backup fora da VPS: ____.

## Consequências

- Segurança e disponibilidade da infra passam a ser do Marcio: endurecimento do SSH, firewall, atualizações e monitor externo.
- O Docker ignora o `ufw` para portas publicadas: nenhuma porta além de 80/443 pode ir para `ports:`.
- A URL de produção, o webhook do Stripe e o `APP_BASE_URL` mudam.
- Os links das evidências da P2 apontam para o subdomínio do professor; a stack antiga só é desligada com o ok dele.
