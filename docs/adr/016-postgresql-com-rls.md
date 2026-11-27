# ADR 016 — PostgreSQL 16 com Row-Level Security

- **Status:** aceito (27/11/2026)
- **Data:** 27/11/2026
- **Substitui:** a escolha do banco herdada da stack do professor; complementa os ADRs 004, 010 e 011

## Contexto

O Nivelo saiu da stack do professor, onde o banco disponível era outro. O PostgreSQL 16 é o banco padrão dos SaaS na VPS nova. A tenancy hoje depende só da aplicação: o repositório recebe o `empresa_id` e o evento `do_orm_execute` aplica `with_loader_criteria`. Um SQL cru, um repositório escrito errado ou uma consulta fora do ORM escapa dessas duas proteções.

## Decisão

- Adotar o PostgreSQL 16, com um banco `nivelo` e um schema por serviço (`auth` e `api`).
- Ativar a RLS (`ENABLE` e `FORCE ROW LEVEL SECURITY`) em toda tabela do schema `api` com `empresa_id`, com a política `empresa_id = current_setting('app.empresa_id')::uuid` em `USING` e em `WITH CHECK`.
- O tenant chega ao banco por `set_config('app.empresa_id', <id>, true)` no `after_begin` da `Session`, a partir do mesmo `ContextVar` da `TenantContext`.
- Roles separadas: `nivelo_migracao` (dona das tabelas), `nivelo_api` (sujeita à RLS), `nivelo_api_sistema` (`BYPASSRLS`, só para painel admin, webhook do Stripe e relay da outbox) e `nivelo_auth` (só o schema `auth`).
- A rede de segurança no ORM continua: a RLS é a segunda barreira, não a única.
- `ENUM` vira `VARCHAR` com `CHECK`; UUID, JSONB e TIMESTAMPTZ nativos.
- Baseline nova do Alembic por serviço, sem migrar dados de produção (só havia dados de teste).

## Consequências

- Uma consulta sem tenant falha no banco, mesmo que escape do ORM.
- A regra "um contexto não lê as tabelas de outro" passa a ser garantida por `GRANT`.
- A stack do CI deixa o SQLite: todos os testes de integração rodam no PostgreSQL.
- O e-mail deixa de ser único sem distinguir maiúsculas por padrão: é preciso normalizar para minúsculas e indexar `lower(email)`.
- Toda sessão nova com `sem_tenant=True` vira um ponto de revisão obrigatório no PR.
- O filtro por vínculo (encarregado e cliente) continua na aplicação; a RLS só isola empresas.

## Conferência com o código (Fase 14)

- **Usos de `sem_tenant` hoje:** painel admin (`admin/infrastructure/leituras.py`, também usado pelo coletor do Prometheus), webhook do Stripe (`assinaturas/api/rotas.py`) e a auditoria do 404 por tenancy (`obras/infrastructure/consultas.py::de_outra_empresa`, que só confere se o recurso existe em outra empresa para registrar o evento; nunca muda a resposta). O relay da outbox não usa `sem_tenant`, porque a `outbox` não tem `empresa_id`, mas lê a tabela, e só a `nivelo_api_sistema` pode fazer isso. A auditoria do 404 é um quarto uso, fora da lista acima, e fica marcada para revisão.
- **Como a sessão escolhe a role:** a `Session` da API escolhe o engine em `get_bind`. Dentro de um `sem_tenant(...)` a consulta vai para o engine da `nivelo_api_sistema`; fora dele, para o da `nivelo_api`. Assim as chamadas existentes não mudam, e uma sessão sem tenant que esqueça o `sem_tenant` continua caindo na RLS.
- **Isolamento (ADR 011):** o padrão do PostgreSQL já é READ COMMITTED; o ajuste de isolamento só para o MariaDB sai do código. O `FOR UPDATE` na assinatura continua serializando as criações de obra.
- **Datas:** as colunas viram `TIMESTAMPTZ`, mas a aplicação continua lendo e gravando UTC sem fuso (um tipo próprio converte na fronteira). Mudar a aplicação inteira para datas com fuso fica fora desta fase.
