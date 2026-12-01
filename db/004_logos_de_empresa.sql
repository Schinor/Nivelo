-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== api: 0001_baseline_postgres:0002_logos_de_empresa =====
BEGIN;

SET search_path TO api;

-- Running upgrade 0001_baseline_postgres -> 0002_logos_de_empresa

CREATE TABLE logos_de_empresa (
    empresa_id UUID NOT NULL, 
    object_key VARCHAR(255) NOT NULL, 
    tamanho_bytes INTEGER NOT NULL, 
    enviado_por INTEGER NOT NULL, 
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (empresa_id), 
    CONSTRAINT uq_logos_de_empresa_object_key UNIQUE (object_key), 
    CONSTRAINT ck_logos_de_empresa_tamanho CHECK (tamanho_bytes > 0)
);

ALTER TABLE logos_de_empresa ENABLE ROW LEVEL SECURITY;

ALTER TABLE logos_de_empresa FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON logos_de_empresa USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON logos_de_empresa TO nivelo_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON logos_de_empresa TO nivelo_api_sistema;

UPDATE api.alembic_version_api SET version_num='0002_logos_de_empresa' WHERE api.alembic_version_api.version_num = '0001_baseline_postgres';

COMMIT;

