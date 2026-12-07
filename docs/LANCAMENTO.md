# Checklist de lançamento (Fase 19)

Cada item tem o comando ou o lugar que comprova. Marque com a data em que conferiu. Os itens da
VPS dependem da virada da Fase 15 (`docs/DEPLOY.md`), ainda não feita: ficam em aberto até lá.

Legenda: ✅ feito e conferido · ⏳ depende da VPS ou do painel de um serviço (Marcio) · ❌ falta.

## 1. Produção

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 1.1 | `SEED=false` (ou ausente) no `.env` da produção | `grep -E '^SEED=' /opt/nivelo/.env` vazio ou `false`; no log do `api` não aparece `seed` | ⏳ VPS |
| 1.2 | Senha do admin trocada depois do primeiro login | Entrar com `ADMIN_SENHA_INICIAL` responde 401; apagar a variável do `.env` | ⏳ VPS |
| 1.3 | Backup diário rodando | `ls -l` do destino fora da VPS mostra o dump de hoje (`docs/BACKUP.md`, "Agendamento") | ⏳ VPS |
| 1.4 | Restauração testada na última semana | Roteiro "Teste (toda semana)" de `docs/BACKUP.md`, com a data anotada aqui | ⏳ VPS |
| 1.5 | Monitor de disponibilidade ativo | Monitor externo em `https://<domínio>/health/ready`, de 5 em 5 min, com alerta por e-mail (`docs/SERVIDOR.md`, passo 9) | ⏳ VPS |
| 1.6 | README com a URL nova | A linha "No ar" do `README.md` aponta para o domínio da VPS | ⏳ VPS |

## 2. E-mail

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 2.1 | DMARC em `quarantine` | `dig +short TXT _dmarc.<domínio>` mostra `p=quarantine` (`docs/EMAIL.md`, passo 2) | ⏳ DNS |
| 2.2 | SPF, DKIM e DMARC passando | Gmail → "Mostrar original" de um e-mail de redefinição: os três `PASS` | ⏳ DNS |

## 3. Segurança

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 3.1 | Nenhuma chave no repositório | `git grep -nE "sk_(test\|live)_\|wh""sec_\|pk_(test\|live)_"` vazio | ✅ 07/12/2026 |
| 3.2 | Rate limit no login (por IP e por e-mail), no cadastro, na redefinição de senha e no aceite de convite | `tests/test_limite_de_taxa.py`; 429 em Problem Details com `Retry-After` (ADR 019) | ✅ 07/12/2026 |
| 3.3 | Rate limit no webhook do Stripe | `test_webhook_tem_limite_por_origem` (120 avisos por minuto) | ✅ 07/12/2026 |
| 3.4 | IP real do cliente atrás do Caddy | `FORWARDED_ALLOW_IPS=*` no `api` do `docker-compose.yml` e `client_ip_headers CF-Connecting-IP` no `caddy/Caddyfile` | ✅ no código; ⏳ conferir na VPS que o log mostra IPs diferentes |

## 4. LGPD

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 4.1 | Termos de uso e política de privacidade com o texto final | `/termos` e `/privacidade` sem nenhum `[PREENCHER]`; revisão de alguém da área jurídica | ❌ texto do Marcio |
| 4.2 | O cadastro e o convite registram o aceite com a versão | `tests/test_auth_service.py -k termos`; `TERMOS_VERSAO` igual à versão das páginas (`frontend/src/app/features/legal/versao.ts`) | ✅ 07/12/2026 |
| 4.3 | Exportação dos dados da empresa | Assinatura → Exportar os dados; e-mail recebido; ZIP baixado com `dados/`, `pessoas.json` e `arquivos/` | ✅ nos testes; ⏳ na VPS |
| 4.4 | Exclusão agendada da empresa, com desistência | `tests/test_privacidade_api.py` (SQLite e PostgreSQL com RLS) | ✅ 07/12/2026 |
| 4.5 | Exclusão da conta (recusada para a única dona) | `tests/test_exclusao_da_conta_api.py` e `tests/test_auth_service.py -k conta` | ✅ 07/12/2026 |
| 4.6 | Auditoria só com ids | `login_falhou` sem e-mail e `obra.criada` sem nome (`fix(auditoria)`) | ✅ 07/12/2026 |

## 5. Cobrança

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 5.1 | Conta do Stripe ativada, produtos, preços, portal e webhook no live | `docs/STRIPE.md`, passo 7, itens 1 a 5 | ⏳ Marcio |
| 5.2 | `STRIPE_MODO_LIVE=true` e as chaves live no `.env` | O painel do admin mostra "Cobrança real" | ⏳ Marcio |
| 5.3 | Assinatura Pro real com o seu cartão, e o reembolso | `docs/STRIPE.md`, passo 7, itens 7 e 8; o webhook com 200 | ⏳ Marcio |
| 5.4 | Clientes de teste limpos da produção | A consulta de `docs/STRIPE.md` (passo 7) antes da virada | ⏳ Marcio |

## 6. Vitrine

| # | Item | Como conferir | Situação |
|---|---|---|---|
| 6.1 | Título e descrição da landing | `frontend/src/index.html`: `<title>`, `meta description` e Open Graph | ✅ 07/12/2026 |
| 6.2 | Página de erro | Um endereço inexistente (`/nao-existe`) mostra "Página não encontrada" com o caminho de volta | ✅ 07/12/2026 |

## 7. Verificação da fase

Com uma conta nova, no domínio de produção:

1. cadastro (aceitando os termos) →
2. primeira obra →
3. diário com foto →
4. publicar →
5. relatório em PDF →
6. assinatura Pro real (e o reembolso).

| Data | Quem | Resultado |
|---|---|---|
| | | |
