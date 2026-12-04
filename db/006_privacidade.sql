-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== api: 0002_logos_de_empresa:0003_privacidade =====
BEGIN;

SET search_path TO api;

-- Running upgrade 0002_logos_de_empresa -> 0003_privacidade

CREATE TABLE exportacoes (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    pedida_por INTEGER NOT NULL, 
    pedida_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    gerada_em TIMESTAMP WITH TIME ZONE, 
    expira_em TIMESTAMP WITH TIME ZONE, 
    object_key VARCHAR(255), 
    tamanho_bytes BIGINT, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_exportacoes_object_key UNIQUE (object_key), 
    CONSTRAINT ck_exportacoes_status CHECK (status IN ('pendente', 'pronta', 'expirada', 'falhou'))
);

CREATE UNIQUE INDEX uq_exportacoes_uma_pendente ON exportacoes (empresa_id) WHERE status = 'pendente';

CREATE TABLE exclusoes_de_empresa (
    empresa_id UUID NOT NULL, 
    pedida_por INTEGER NOT NULL, 
    pedida_em TIMESTAMP WITH TIME ZONE NOT NULL, 
    agendada_para TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (empresa_id)
);

CREATE INDEX ix_exclusoes_de_empresa_agendada_para ON exclusoes_de_empresa (agendada_para);

ALTER TABLE exportacoes ENABLE ROW LEVEL SECURITY;

ALTER TABLE exportacoes FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON exportacoes USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON exportacoes TO nivelo_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON exportacoes TO nivelo_api_sistema;

ALTER TABLE exclusoes_de_empresa ENABLE ROW LEVEL SECURITY;

ALTER TABLE exclusoes_de_empresa FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON exclusoes_de_empresa USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON exclusoes_de_empresa TO nivelo_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON exclusoes_de_empresa TO nivelo_api_sistema;

UPDATE api.alembic_version_api SET version_num='0003_privacidade' WHERE api.alembic_version_api.version_num = '0002_logos_de_empresa';

COMMIT;

