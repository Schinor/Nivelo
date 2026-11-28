-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== auth: 0002_consentimento_marketing:0003_refresh_tokens =====
BEGIN;

SET search_path TO auth;

-- Running upgrade 0002_consentimento_marketing -> 0003_refresh_tokens

CREATE TABLE refresh_tokens (
    id UUID NOT NULL, 
    usuario_id INTEGER NOT NULL, 
    familia_id UUID NOT NULL, 
    empresa_id UUID, 
    token_hash CHAR(64) NOT NULL, 
    expira_em TIMESTAMP WITH TIME ZONE NOT NULL, 
    usado_em TIMESTAMP WITH TIME ZONE, 
    revogado_em TIMESTAMP WITH TIME ZONE, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    user_agent VARCHAR(255), 
    PRIMARY KEY (id), 
    CONSTRAINT uq_refresh_tokens_token_hash UNIQUE (token_hash), 
    CONSTRAINT fk_refresh_tokens_usuario FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE, 
    CONSTRAINT fk_refresh_tokens_empresa FOREIGN KEY(empresa_id) REFERENCES empresas (id) ON DELETE CASCADE
);

CREATE INDEX ix_refresh_tokens_familia ON refresh_tokens (familia_id);

CREATE INDEX ix_refresh_tokens_usuario ON refresh_tokens (usuario_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON refresh_tokens TO nivelo_auth;

UPDATE auth.alembic_version SET version_num='0003_refresh_tokens' WHERE auth.alembic_version.version_num = '0002_consentimento_marketing';

COMMIT;

