-- Inicialização do banco do Nivelo no PostgreSQL 16 (ADR 016). Idempotente.
-- Roda como superusuário no banco `nivelo`: no primeiro boot do container (docker-entrypoint-initdb.d)
-- ou à mão, nos testes e num banco novo. As senhas são definidas à parte (20_senhas.sh), por variáveis.
--
-- Roles:
--   nivelo_migracao     dona dos schemas e das tabelas; só o Alembic usa (sujeita à RLS, pelo FORCE)
--   nivelo_api          requisições da API; só DML, sujeita à RLS
--   nivelo_api_sistema  sessões sem tenant da API (painel admin, webhook do Stripe, relay da outbox); BYPASSRLS
--   nivelo_auth         auth-service; só o schema auth

DO $$
DECLARE
  papel text;
BEGIN
  FOREACH papel IN ARRAY ARRAY['nivelo_migracao', 'nivelo_api', 'nivelo_api_sistema', 'nivelo_auth'] LOOP
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = papel) THEN
      EXECUTE format('CREATE ROLE %I LOGIN', papel);
    END IF;
  END LOOP;
END
$$;

ALTER ROLE nivelo_migracao NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE nivelo_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE nivelo_api_sistema NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
ALTER ROLE nivelo_auth NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- Cada role da aplicação enxerga só o próprio schema
ALTER ROLE nivelo_api SET search_path = api;
ALTER ROLE nivelo_api_sistema SET search_path = api;
ALTER ROLE nivelo_auth SET search_path = auth;

-- Ninguém além das roles do Nivelo conecta neste banco, e ninguém cria nada no schema public
DO $$
BEGIN
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format(
    'GRANT CONNECT ON DATABASE %I TO nivelo_migracao, nivelo_api, nivelo_api_sistema, nivelo_auth',
    current_database()
  );
END
$$;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

-- Um schema por serviço. Um contexto não lê as tabelas do outro: a API não tem GRANT em auth
CREATE SCHEMA IF NOT EXISTS auth AUTHORIZATION nivelo_migracao;
CREATE SCHEMA IF NOT EXISTS api AUTHORIZATION nivelo_migracao;
REVOKE ALL ON SCHEMA auth, api FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO nivelo_auth;
GRANT USAGE ON SCHEMA api TO nivelo_api, nivelo_api_sistema;
-- Os GRANTs de cada tabela ficam na baseline do Alembic de cada serviço
