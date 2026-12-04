# ADR 019 — LGPD: aceite dos termos, exportação e exclusão de dados

- **Status:** proposto (04/12/2026)
- **Data:** 04/12/2026
- **Relaciona:** ADR 003 (outbox), ADR 012 (relay), ADR 014 (porta de e-mail), ADR 016 (RLS)

## Contexto

O lançamento exige atender os direitos do titular (LGPD, art. 18): saber o que foi aceito, levar os dados embora e pedir a exclusão. Os dados estão em dois serviços: o auth-service tem pessoas, empresas e vínculos (schema `auth`); a API tem obras, diários, fotos (Garage) e assinatura (schema `api`, com RLS). Não há worker: o único trabalho em segundo plano é o relay da outbox, uma tarefa `asyncio` dentro da API (ADR 012).

## Decisão

**Aceite dos termos.** O cadastro e o aceite de convite que cria conta exigem `aceita_termos=true` (422 sem ele). `auth.usuarios` guarda `termos_aceitos_em` e `termos_versao` (`TERMOS_VERSAO`, mudada quando o texto mudar). As páginas `/termos` e `/privacidade` ficam no front; o texto é do Marcio.

**Tarefas de segundo plano da LGPD.** Uma segunda tarefa `asyncio` na API, ao lado do relay, a cada minuto: gera as exportações pedidas, apaga as vencidas e executa as exclusões que chegaram à data. Sem container novo. Ela descobre o que fazer com a sessão `sem_tenant` (role `nivelo_api_sistema`), só para listar ids e datas; todo o trabalho com dados de uma empresa roda numa sessão presa ao tenant dela, sob a RLS. Uma linha por vez, travada com `FOR UPDATE SKIP LOCKED`, para uma segunda réplica no futuro não repetir o trabalho.

**Exportação.** Só o dono pede (`POST /api/empresa/exportacoes`, 202). O ZIP tem um JSON por tabela de domínio da empresa (obras, membros, diários, ocorrências, fotos, revisões, comentários, assinatura, logo) e as fotos e o logo do bucket. Ele é montado num arquivo temporário em disco, não na memória, e vai para `exportacoes/{empresa_id}/{id}.zip` no Garage. O arquivo fica disponível por 24 h. Quem pediu recebe um e-mail avisando que ele está pronto, com o link para a tela de Assinatura, e não para o arquivo: um e-mail encaminhado ou vazado não entrega os dados da empresa. O download passa por uma rota autenticada, só do dono (`GET /api/empresa/exportacoes/{id}/arquivo`), que devolve uma URL assinada de 10 minutos. A API pede o envio do e-mail ao auth-service (rota interna), que é quem tem o endereço e a porta de e-mail. Depois de 24 h o objeto é apagado. Uma exportação pendente ou em andamento por empresa; outra pedida enquanto isso responde 409.

**Exclusão da empresa.** Só o dono pede, confirmando o nome da empresa. A exclusão fica agendada para 30 dias (`api.exclusoes_de_empresa`); até lá a empresa funciona e o dono pode desistir. Os donos recebem um e-mail avisando do agendamento. A assinatura paga passa a `cancel_at_period_end` no Stripe na hora do pedido e volta ao normal se o dono desistir. No dia, a tarefa: apaga o cliente no Stripe (o que cancela de vez a assinatura que restar e tira de lá o nome e o e-mail; as faturas emitidas o Stripe guarda por obrigação fiscal); apaga as linhas da empresa no schema `api` (sessão do tenant, sob a RLS) e os objetos `empresas/{empresa_id}/` e `exportacoes/{empresa_id}/` do bucket; e pede ao auth-service que apague convites, vínculos, refresh tokens e a empresa. As contas das pessoas continuam (são globais); quem ficou sem vínculo pode excluir a própria conta.

**Exclusão da conta.** A pessoa confirma a senha. Se ela for a única dona ativa de alguma empresa, a exclusão é recusada (409) com a lista das empresas: precisa excluir a empresa (ou passar o papel) antes. A API apaga o perfil e o avatar depois que o auth-service apaga a conta. Os registros de domínio guardam só o `usuario_id` (autor do diário, membro da obra): com a conta apagada, o id fica sem nome.

**Auditoria só com ids.** Eventos de auditoria não levam nome nem e-mail: o `login_falhou` deixa de gravar o e-mail digitado, e o `obra.criada` deixa de gravar o nome da obra (que costuma trazer o nome do cliente). Os eventos novos (`exportacao.pedida`, `exportacao.gerada`, `empresa.exclusao_agendada`, `empresa.exclusao_cancelada`, `empresa.excluida`, `conta.excluida`) levam só ids e datas.

**Rate limit.** Janela deslizante em memória por processo, como o upload de avatar e o webhook já fazem: cada serviço roda um processo uvicorn só, então o limite vale para o serviço inteiro. Login (por IP e por e-mail), cadastro, redefinição de senha e aceite de convite, por IP real (`CF-Connecting-IP`/`X-Forwarded-For` só do proxy). Acima do limite, 429 em Problem Details com `Retry-After`. Ao passar para mais de uma réplica, o limite vai para o Redis (novo ADR).

## Consequências

- Nenhum serviço, porta ou dependência nova. A API ganha duas tabelas (`exportacoes`, `exclusoes_de_empresa`), com RLS; o auth-service ganha duas colunas em `usuarios`.
- A tarefa da LGPD é um novo uso do `sem_tenant`, restrito a listar ids e datas; está listado no PR.
- O limite em memória zera quando o container reinicia. É aceitável para um processo só; não é para várias réplicas.
- Excluir de fato é irreversível: os backups diários ainda têm os dados por até 4 semanas (retenção do `docs/BACKUP.md`). A política de privacidade precisa dizer isso.
