# ADR 018 — Sessão com access token de 15 min e refresh token rotativo

- **Status:** aceito (28/11/2026)
- **Data:** 28/11/2026
- **Substitui:** ADR 005 (JWT de 2 h sem refresh)

## Contexto

O ADR 005 deixou o access token valendo 2 h, sem refresh, e o front o guardava no `localStorage`. Um token roubado (XSS, extensão, máquina compartilhada) valia por até 2 h, e não havia como encerrar uma sessão no servidor: o logout só limpava o navegador. Trocar a senha não derrubava quem já estava logado.

## Decisão

- **Access token** JWT de **15 min**, com os mesmos claims (`sub`, `empresa_id`, `papel`, `admin`), validado localmente pela API (Padrão B, como antes). O front guarda **só em memória**, nunca no `localStorage`.
- **Refresh token** opaco de 256 bits (`secrets.token_urlsafe(32)`), válido por **30 dias** a partir da última rotação. O banco guarda **só o SHA-256** em `auth.refresh_tokens`, com `familia_id`, `empresa_id`, `usado_em`, `revogado_em` e `user_agent`.
- **Cookie** `nivelo_refresh`: `HttpOnly; Secure; SameSite=Strict; Path=/api/auth`. O caminho é `/api/auth` (e não `/auth`) porque o navegador só fala com a API, e as rotas públicas de autenticação moram em `/api/auth`. O JavaScript nunca lê o refresh.
- **Quem faz o quê:** o auth-service emite, gira e revoga (é dono de `refresh_tokens`); a API só põe e tira o cookie e confere o `Origin`.
- **Rotação a cada uso:** `POST /api/auth/refresh` marca o refresh usado e emite um novo na mesma família. A linha é lida com `FOR UPDATE`, então dois refreshes simultâneos do mesmo token não passam os dois.
- **Reuso detectado:** apresentar um refresh já usado revoga a família inteira e emite o evento `sessao.reuso_detectado`. Quem roubou e quem é dono do token perdem a sessão; o dono entra de novo.
- **Origin:** o refresh só é aceito com o cabeçalho `Origin` igual ao do `FRONTEND_URL` (além do `SameSite=Strict`).
- **Logout** revoga a família. **Redefinir a senha** revoga todas as famílias do usuário.
- **Troca de empresa** (`POST /api/auth/empresa-ativa`) e **empresa nova** (`POST /api/auth/empresas`) giram o refresh já com a empresa nova: o próximo refresh continua nela.
- **Vínculo desativado:** o refresh confere o vínculo no banco a cada rotação; vínculo inativo faz o refresh daquela empresa falhar (401) e revoga a família.
- **Front:** ao abrir o app, um refresh recupera a sessão. Num 401, o interceptor faz **um** refresh por vez (as outras requisições esperam o mesmo), repete a requisição uma vez e, se falhar de novo, manda para o login.

## Consequências

- Um access token vazado vale no máximo 15 min; o refresh não é legível por script.
- O logout e a troca de senha encerram sessões de verdade.
- O auth-service passa a receber uma chamada de refresh a cada 15 min por aba aberta; é uma consulta por chave única.
- Tabela nova (`auth.refresh_tokens`) com linhas que crescem: as expiradas há mais de 30 dias podem ser apagadas por uma tarefa de limpeza (fora desta fase).
- O cookie `Secure` exige HTTPS; o `localhost` é exceção nos navegadores, então o dev continua em `http://localhost:8000`. `COOKIE_SEGURO=false` só existe para testes.
