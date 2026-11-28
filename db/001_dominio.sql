-- Gerado por scripts/exportar_sql.sh a partir do Alembic. Não edite à mão.
-- Dialeto: PostgreSQL 16. Antes: db/postgres/10_roles_e_schemas.sql. Ordem de aplicação: db/README.md.

-- ===== auth: base:0001_baseline_postgres =====
BEGIN;

SET search_path TO auth;

CREATE TABLE auth.alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_baseline_postgres

CREATE TABLE usuarios (
    id SERIAL NOT NULL, 
    nome VARCHAR(100) NOT NULL, 
    email VARCHAR(150) NOT NULL, 
    senha_hash VARCHAR(255) NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    admin_plataforma BOOLEAN DEFAULT false NOT NULL, 
    PRIMARY KEY (id)
);

CREATE UNIQUE INDEX uq_usuarios_email_lower ON usuarios (lower(email));

CREATE TABLE empresas (
    id UUID NOT NULL, 
    nome VARCHAR(160) NOT NULL, 
    tipo_pessoa VARCHAR(2) NOT NULL, 
    documento VARCHAR(18), 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_empresas_documento UNIQUE (documento), 
    CONSTRAINT tipo_pessoa CHECK (tipo_pessoa IN ('PF', 'PJ'))
);

CREATE TABLE vinculos (
    usuario_id INTEGER NOT NULL, 
    empresa_id UUID NOT NULL, 
    papel VARCHAR(11) NOT NULL, 
    ativo BOOLEAN DEFAULT true NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (usuario_id, empresa_id), 
    CONSTRAINT fk_vinculos_usuario FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE, 
    CONSTRAINT fk_vinculos_empresa FOREIGN KEY(empresa_id) REFERENCES empresas (id) ON DELETE CASCADE, 
    CONSTRAINT papel_vinculo CHECK (papel IN ('dono', 'encarregado', 'cliente'))
);

CREATE INDEX ix_vinculos_empresa_papel ON vinculos (empresa_id, papel);

CREATE TABLE convites (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    email VARCHAR(150) NOT NULL, 
    papel VARCHAR(11) NOT NULL, 
    obra_id UUID, 
    token_hash CHAR(64) NOT NULL, 
    expira_em TIMESTAMP WITH TIME ZONE NOT NULL, 
    usado_em TIMESTAMP WITH TIME ZONE, 
    criado_por INTEGER NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_convites_token_hash UNIQUE (token_hash), 
    CONSTRAINT fk_convites_empresa FOREIGN KEY(empresa_id) REFERENCES empresas (id) ON DELETE CASCADE, 
    CONSTRAINT papel_convite CHECK (papel IN ('encarregado', 'cliente')), 
    CONSTRAINT fk_convites_criado_por FOREIGN KEY(criado_por) REFERENCES usuarios (id)
);

CREATE INDEX ix_convites_empresa_email ON convites (empresa_id, email);

CREATE TABLE reset_tokens (
    id SERIAL NOT NULL, 
    token_hash CHAR(64) NOT NULL, 
    usuario_id INTEGER NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expira_em TIMESTAMP WITH TIME ZONE NOT NULL, 
    usado BOOLEAN DEFAULT false NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_reset_tokens_token_hash UNIQUE (token_hash), 
    CONSTRAINT fk_reset_tokens_usuario FOREIGN KEY(usuario_id) REFERENCES usuarios (id) ON DELETE CASCADE
);

CREATE INDEX ix_reset_tokens_usuario_criado ON reset_tokens (usuario_id, criado_em);

GRANT SELECT, INSERT, UPDATE, DELETE ON usuarios, empresas, vinculos, convites, reset_tokens TO nivelo_auth;

GRANT USAGE, SELECT ON SEQUENCE usuarios_id_seq, reset_tokens_id_seq TO nivelo_auth;

INSERT INTO auth.alembic_version (version_num) VALUES ('0001_baseline_postgres') RETURNING auth.alembic_version.version_num;

COMMIT;


-- ===== api: base:0001_baseline_postgres =====
BEGIN;

SET search_path TO api;

CREATE TABLE api.alembic_version_api (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_api_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_baseline_postgres

CREATE TABLE perfis (
    usuario_id INTEGER NOT NULL, 
    bio VARCHAR(280), 
    foto_key VARCHAR(255), 
    foto_bytes INTEGER, 
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (usuario_id)
);

CREATE TABLE obras (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    nome VARCHAR(160) NOT NULL, 
    logradouro VARCHAR(200) NOT NULL, 
    cidade VARCHAR(120) NOT NULL, 
    uf CHAR(2) NOT NULL, 
    latitude NUMERIC(9, 6), 
    longitude NUMERIC(9, 6), 
    cliente_nome VARCHAR(160) NOT NULL, 
    data_inicio DATE NOT NULL, 
    previsao_termino DATE NOT NULL, 
    status VARCHAR(9) DEFAULT 'ativa' NOT NULL, 
    versao INTEGER DEFAULT '1' NOT NULL, 
    removida_em TIMESTAMP WITH TIME ZONE, 
    criado_por INTEGER NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_obras_empresa_id UNIQUE (empresa_id, id), 
    CONSTRAINT ck_obras_periodo CHECK (previsao_termino >= data_inicio), 
    CONSTRAINT status_obra CHECK (status IN ('ativa', 'pausada', 'concluida'))
);

CREATE INDEX ix_obras_empresa_status ON obras (empresa_id, status);

CREATE TABLE obra_membros (
    obra_id UUID NOT NULL, 
    usuario_id INTEGER NOT NULL, 
    empresa_id UUID NOT NULL, 
    papel VARCHAR(11) NOT NULL, 
    adicionado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (obra_id, usuario_id), 
    CONSTRAINT fk_obra_membros_obra FOREIGN KEY(empresa_id, obra_id) REFERENCES obras (empresa_id, id) ON DELETE CASCADE, 
    CONSTRAINT papel_membro CHECK (papel IN ('encarregado', 'cliente'))
);

CREATE INDEX ix_obra_membros_empresa_usuario ON obra_membros (empresa_id, usuario_id);

CREATE TABLE diarios (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    obra_id UUID NOT NULL, 
    data DATE NOT NULL, 
    clima_manha VARCHAR(20), 
    clima_tarde VARCHAR(20), 
    condicao VARCHAR(12) DEFAULT 'praticavel' NOT NULL, 
    atividades TEXT, 
    efetivo INTEGER DEFAULT '0' NOT NULL, 
    observacoes TEXT, 
    status VARCHAR(9) DEFAULT 'rascunho' NOT NULL, 
    autor_id INTEGER NOT NULL, 
    versao INTEGER DEFAULT '1' NOT NULL, 
    publicado_em TIMESTAMP WITH TIME ZONE, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_diarios_obra_data UNIQUE (obra_id, data), 
    CONSTRAINT uq_diarios_empresa_id UNIQUE (empresa_id, id), 
    CONSTRAINT ck_diarios_efetivo CHECK (efetivo >= 0), 
    CONSTRAINT fk_diarios_obra FOREIGN KEY(empresa_id, obra_id) REFERENCES obras (empresa_id, id), 
    CONSTRAINT condicao_trabalho CHECK (condicao IN ('praticavel', 'impraticavel')), 
    CONSTRAINT status_diario CHECK (status IN ('rascunho', 'publicado'))
);

CREATE INDEX ix_diarios_empresa_obra_data ON diarios (empresa_id, obra_id, data);

CREATE TABLE ocorrencias (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    diario_id UUID NOT NULL, 
    tipo VARCHAR(17) NOT NULL, 
    descricao TEXT NOT NULL, 
    impacto_prazo_dias INTEGER, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_ocorrencias_diario FOREIGN KEY(empresa_id, diario_id) REFERENCES diarios (empresa_id, id) ON DELETE CASCADE, 
    CONSTRAINT tipo_ocorrencia CHECK (tipo IN ('chuva', 'falta_de_material', 'pedido_do_cliente', 'acidente', 'outro'))
);

CREATE TABLE diario_fotos (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    diario_id UUID NOT NULL, 
    object_key VARCHAR(255) NOT NULL, 
    content_type VARCHAR(50) NOT NULL, 
    tamanho_bytes INTEGER NOT NULL, 
    legenda VARCHAR(280), 
    enviado_por INTEGER NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    apos_publicacao BOOLEAN DEFAULT false NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_diario_fotos_object_key UNIQUE (object_key), 
    CONSTRAINT fk_diario_fotos_diario FOREIGN KEY(empresa_id, diario_id) REFERENCES diarios (empresa_id, id) ON DELETE CASCADE
);

CREATE TABLE diario_revisoes (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    diario_id UUID NOT NULL, 
    versao_anterior INTEGER NOT NULL, 
    snapshot JSONB NOT NULL, 
    motivo VARCHAR(500) NOT NULL, 
    autor_id INTEGER NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_diario_revisoes_diario FOREIGN KEY(empresa_id, diario_id) REFERENCES diarios (empresa_id, id)
);

CREATE TABLE comentarios (
    id UUID NOT NULL, 
    empresa_id UUID NOT NULL, 
    diario_id UUID NOT NULL, 
    autor_id INTEGER NOT NULL, 
    texto TEXT NOT NULL, 
    criado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT fk_comentarios_diario FOREIGN KEY(empresa_id, diario_id) REFERENCES diarios (empresa_id, id)
);

CREATE TABLE assinaturas (
    empresa_id UUID NOT NULL, 
    plano VARCHAR(11) DEFAULT 'free' NOT NULL, 
    status VARCHAR(32) DEFAULT 'active' NOT NULL, 
    stripe_customer_id VARCHAR(255), 
    stripe_subscription_id VARCHAR(255), 
    stripe_price_id VARCHAR(255), 
    valor_mensal_centavos INTEGER DEFAULT '0' NOT NULL, 
    periodo_fim TIMESTAMP WITH TIME ZONE, 
    cancelar_no_fim BOOLEAN DEFAULT false NOT NULL, 
    atualizado_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    PRIMARY KEY (empresa_id), 
    CONSTRAINT uq_assinaturas_customer UNIQUE (stripe_customer_id), 
    CONSTRAINT uq_assinaturas_subscription UNIQUE (stripe_subscription_id), 
    CONSTRAINT plano CHECK (plano IN ('free', 'pro', 'construtora'))
);

CREATE TABLE stripe_eventos (
    event_id VARCHAR(255) NOT NULL, 
    tipo VARCHAR(100) NOT NULL, 
    recebido_em TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    processado_em TIMESTAMP WITH TIME ZONE, 
    erro TEXT, 
    PRIMARY KEY (event_id)
);

CREATE TABLE outbox (
    id UUID NOT NULL, 
    tipo VARCHAR(100) NOT NULL, 
    payload JSONB NOT NULL, 
    ocorrido_em TIMESTAMP WITH TIME ZONE NOT NULL, 
    publicado_em TIMESTAMP WITH TIME ZONE, 
    tentativas INTEGER DEFAULT '0' NOT NULL, 
    proxima_tentativa_em TIMESTAMP WITH TIME ZONE, 
    ultimo_erro VARCHAR(500), 
    PRIMARY KEY (id)
);

CREATE INDEX ix_outbox_pendentes ON outbox (publicado_em, ocorrido_em);

ALTER TABLE obras ENABLE ROW LEVEL SECURITY;

ALTER TABLE obras FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON obras USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE obra_membros ENABLE ROW LEVEL SECURITY;

ALTER TABLE obra_membros FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON obra_membros USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE diarios ENABLE ROW LEVEL SECURITY;

ALTER TABLE diarios FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON diarios USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE ocorrencias ENABLE ROW LEVEL SECURITY;

ALTER TABLE ocorrencias FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON ocorrencias USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE diario_fotos ENABLE ROW LEVEL SECURITY;

ALTER TABLE diario_fotos FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON diario_fotos USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE diario_revisoes ENABLE ROW LEVEL SECURITY;

ALTER TABLE diario_revisoes FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON diario_revisoes USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE comentarios ENABLE ROW LEVEL SECURITY;

ALTER TABLE comentarios FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON comentarios USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

ALTER TABLE assinaturas ENABLE ROW LEVEL SECURITY;

ALTER TABLE assinaturas FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolamento ON assinaturas USING (empresa_id = current_setting('app.empresa_id')::uuid) WITH CHECK (empresa_id = current_setting('app.empresa_id')::uuid);

GRANT SELECT, INSERT, UPDATE, DELETE ON obras, obra_membros, diarios, ocorrencias, diario_fotos, diario_revisoes, comentarios, assinaturas, perfis TO nivelo_api;

GRANT INSERT ON outbox TO nivelo_api;

GRANT SELECT, INSERT, UPDATE, DELETE ON obras, obra_membros, diarios, ocorrencias, diario_fotos, diario_revisoes, comentarios, assinaturas, perfis, stripe_eventos, outbox TO nivelo_api_sistema;

INSERT INTO api.alembic_version_api (version_num) VALUES ('0001_baseline_postgres') RETURNING api.alembic_version_api.version_num;

COMMIT;

