-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== auth: 0003_refresh_tokens:0004_aceite_dos_termos =====
BEGIN;

SET search_path TO auth;

-- Running upgrade 0003_refresh_tokens -> 0004_aceite_dos_termos

ALTER TABLE usuarios ADD COLUMN termos_aceitos_em TIMESTAMP WITH TIME ZONE;

ALTER TABLE usuarios ADD COLUMN termos_versao VARCHAR(20);

UPDATE auth.alembic_version SET version_num='0004_aceite_dos_termos' WHERE auth.alembic_version.version_num = '0003_refresh_tokens';

COMMIT;

