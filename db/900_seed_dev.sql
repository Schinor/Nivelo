-- Seed de DESENVOLVIMENTO do Nivelo (PostgreSQL). Escrito à mão; nunca rode em produção.
-- A API aplica este arquivo no boot só com SEED=true, depois das migrações, com a role dona das
-- tabelas (MIGRACAO_DATABASE_URL), porque ele grava nos schemas auth e api.
-- Idempotente: ON CONFLICT DO NOTHING com IDs fixos e chaves únicas, então rodar de novo não duplica nada.
-- A RLS forçada vale também para a dona das tabelas: cada bloco da API define o tenant antes (set_config).
-- Senha de todos os usuários: nivelo-dev-123 (hash bcrypt abaixo).
--
-- Empresa A (PF): Rocha Reformas, do empreiteiro Valdir. Empresa B (PJ): Construtora Horizonte.
-- Cada uma tem dono, encarregado, cliente, uma obra e a assinatura Free.
-- Diários: dois na obra de A (um publicado com ocorrência e comentário, um rascunho) e um publicado na obra de B.

-- ── Identidade (schema auth) ────────────────────────────────────────────────

INSERT INTO auth.empresas (id, nome, tipo_pessoa, documento) VALUES
  ('0190f3a0-0000-7000-8000-00000000000a', 'Rocha Reformas', 'PF', NULL),
  ('0190f3a0-0000-7000-8000-00000000000b', 'Construtora Horizonte', 'PJ', NULL)
ON CONFLICT DO NOTHING;

INSERT INTO auth.usuarios (nome, email, senha_hash) VALUES
  ('Valdir Rocha', 'dono.a@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm'),
  ('José Carlos', 'encarregado.a@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm'),
  ('Jorge Lima', 'cliente.a@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm'),
  ('Helena Prado', 'dono.b@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm'),
  ('Marcos Souza', 'encarregado.b@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm'),
  ('Lúcia Alves', 'cliente.b@example.com', '$2b$12$Utzq6LgTN34IB5tX9ygnWeNMqX301LeBob2bXr6atN3ILkzmGjNPm')
ON CONFLICT DO NOTHING;

INSERT INTO auth.vinculos (usuario_id, empresa_id, papel) VALUES
  ((SELECT id FROM auth.usuarios WHERE email = 'dono.a@example.com'), '0190f3a0-0000-7000-8000-00000000000a', 'dono'),
  ((SELECT id FROM auth.usuarios WHERE email = 'encarregado.a@example.com'), '0190f3a0-0000-7000-8000-00000000000a', 'encarregado'),
  ((SELECT id FROM auth.usuarios WHERE email = 'cliente.a@example.com'), '0190f3a0-0000-7000-8000-00000000000a', 'cliente'),
  ((SELECT id FROM auth.usuarios WHERE email = 'dono.b@example.com'), '0190f3a0-0000-7000-8000-00000000000b', 'dono'),
  ((SELECT id FROM auth.usuarios WHERE email = 'encarregado.b@example.com'), '0190f3a0-0000-7000-8000-00000000000b', 'encarregado'),
  ((SELECT id FROM auth.usuarios WHERE email = 'cliente.b@example.com'), '0190f3a0-0000-7000-8000-00000000000b', 'cliente')
ON CONFLICT DO NOTHING;

-- ── Empresa A (schema api) ──────────────────────────────────────────────────

SELECT set_config('app.empresa_id', '0190f3a0-0000-7000-8000-00000000000a', true);

INSERT INTO api.assinaturas (empresa_id) VALUES ('0190f3a0-0000-7000-8000-00000000000a') ON CONFLICT DO NOTHING;

INSERT INTO api.obras (id, empresa_id, nome, logradouro, cidade, uf, cliente_nome, data_inicio, previsao_termino, criado_por) VALUES
  ('0190f3a0-0000-7000-8000-0000000000a1', '0190f3a0-0000-7000-8000-00000000000a', 'Reforma da casa do Sr. Jorge', 'Rua das Acácias, 120', 'Marília', 'SP', 'Jorge Lima',
   '2026-10-01', '2026-12-20', (SELECT id FROM auth.usuarios WHERE email = 'dono.a@example.com'))
ON CONFLICT DO NOTHING;

INSERT INTO api.obra_membros (obra_id, usuario_id, empresa_id, papel) VALUES
  ('0190f3a0-0000-7000-8000-0000000000a1', (SELECT id FROM auth.usuarios WHERE email = 'encarregado.a@example.com'), '0190f3a0-0000-7000-8000-00000000000a', 'encarregado'),
  ('0190f3a0-0000-7000-8000-0000000000a1', (SELECT id FROM auth.usuarios WHERE email = 'cliente.a@example.com'), '0190f3a0-0000-7000-8000-00000000000a', 'cliente')
ON CONFLICT DO NOTHING;

INSERT INTO api.diarios (id, empresa_id, obra_id, data, clima_manha, clima_tarde, condicao, atividades, efetivo, observacoes, status, autor_id, publicado_em) VALUES
  ('0190f3a0-0000-7000-8000-0000000000d1', '0190f3a0-0000-7000-8000-00000000000a', '0190f3a0-0000-7000-8000-0000000000a1', '2026-10-30', 'ensolarado', 'chuvoso', 'impraticavel',
   'Demolição da parede da cozinha e retirada do entulho pela manhã. À tarde a chuva parou o serviço.',
   4, 'Caçamba trocada às 10h.', 'publicado', (SELECT id FROM auth.usuarios WHERE email = 'encarregado.a@example.com'), '2026-10-30 18:00:00+00'),
  ('0190f3a0-0000-7000-8000-0000000000d2', '0190f3a0-0000-7000-8000-00000000000a', '0190f3a0-0000-7000-8000-0000000000a1', '2026-10-31', 'nublado', 'nublado', 'praticavel',
   'Contrapiso da cozinha.', 3, NULL, 'rascunho', (SELECT id FROM auth.usuarios WHERE email = 'encarregado.a@example.com'), NULL)
ON CONFLICT DO NOTHING;

INSERT INTO api.ocorrencias (id, empresa_id, diario_id, tipo, descricao, impacto_prazo_dias) VALUES
  ('0190f3a0-0000-7000-8000-0000000000e1', '0190f3a0-0000-7000-8000-00000000000a', '0190f3a0-0000-7000-8000-0000000000d1',
   'chuva', 'Chuva forte a partir das 13h, serviço externo suspenso', 1)
ON CONFLICT DO NOTHING;

INSERT INTO api.comentarios (id, empresa_id, diario_id, autor_id, texto) VALUES
  ('0190f3a0-0000-7000-8000-0000000000c1', '0190f3a0-0000-7000-8000-00000000000a', '0190f3a0-0000-7000-8000-0000000000d1',
   (SELECT id FROM auth.usuarios WHERE email = 'cliente.a@example.com'), 'Obrigado pelas fotos. Pode seguir com o contrapiso quando secar.')
ON CONFLICT DO NOTHING;

-- ── Empresa B (schema api) ──────────────────────────────────────────────────

SELECT set_config('app.empresa_id', '0190f3a0-0000-7000-8000-00000000000b', true);

INSERT INTO api.assinaturas (empresa_id) VALUES ('0190f3a0-0000-7000-8000-00000000000b') ON CONFLICT DO NOTHING;

INSERT INTO api.obras (id, empresa_id, nome, logradouro, cidade, uf, cliente_nome, data_inicio, previsao_termino, criado_por) VALUES
  ('0190f3a0-0000-7000-8000-0000000000b1', '0190f3a0-0000-7000-8000-00000000000b', 'Ampliação da residência Alves', 'Av. Sampaio Vidal, 900', 'Marília', 'SP', 'Lúcia Alves',
   '2026-09-15', '2027-01-31', (SELECT id FROM auth.usuarios WHERE email = 'dono.b@example.com'))
ON CONFLICT DO NOTHING;

INSERT INTO api.obra_membros (obra_id, usuario_id, empresa_id, papel) VALUES
  ('0190f3a0-0000-7000-8000-0000000000b1', (SELECT id FROM auth.usuarios WHERE email = 'encarregado.b@example.com'), '0190f3a0-0000-7000-8000-00000000000b', 'encarregado'),
  ('0190f3a0-0000-7000-8000-0000000000b1', (SELECT id FROM auth.usuarios WHERE email = 'cliente.b@example.com'), '0190f3a0-0000-7000-8000-00000000000b', 'cliente')
ON CONFLICT DO NOTHING;

INSERT INTO api.diarios (id, empresa_id, obra_id, data, clima_manha, clima_tarde, condicao, atividades, efetivo, status, autor_id, publicado_em) VALUES
  ('0190f3a0-0000-7000-8000-0000000000d3', '0190f3a0-0000-7000-8000-00000000000b', '0190f3a0-0000-7000-8000-0000000000b1', '2026-10-30', 'ensolarado', 'ensolarado', 'praticavel',
   'Concretagem da laje do quarto novo.', 6, 'publicado', (SELECT id FROM auth.usuarios WHERE email = 'encarregado.b@example.com'), '2026-10-30 17:30:00+00')
ON CONFLICT DO NOTHING;
