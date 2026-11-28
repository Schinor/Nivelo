-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== auth: 0001_baseline_postgres:0002_consentimento_marketing =====
BEGIN;

SET search_path TO auth;

-- Running upgrade 0001_baseline_postgres -> 0002_consentimento_marketing

ALTER TABLE usuarios ADD COLUMN aceita_marketing BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE usuarios ADD COLUMN consentimento_em TIMESTAMP WITH TIME ZONE;

ALTER TABLE usuarios ADD COLUMN consentimento_versao VARCHAR(20);

UPDATE auth.alembic_version SET version_num='0002_consentimento_marketing' WHERE auth.alembic_version.version_num = '0001_baseline_postgres';

COMMIT;

