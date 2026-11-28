# ADR 015 — Envio de e-mail pela outbox, com novas tentativas

- **Status:** proposto (27/11/2026), não implementado na Fase 13
- **Data:** 27/11/2026
- **Complementa:** ADR 003 e ADR 014

## Contexto

Hoje os três e-mails do auth-service são enviados por SMTP de forma **síncrona, dentro da requisição** (`app/core/email.py`, timeout de 10 s):

| E-mail | Rota | Se o SMTP falhar |
|---|---|---|
| Redefinição de senha | `POST /forgot-password` | resposta neutra 200; o e-mail se perde em silêncio (só log) |
| Convite | `POST /convites` | o convite fica gravado e a rota responde 201 com `email_enviado: false` (desde a Fase 16); o dono precisa convidar de novo |
| Pagamento falhou | `POST /internal/avisos/inadimplencia` (webhook do Stripe na API) | o aviso se perde (só log); a API não tenta de novo |

Desde a Fase 16 toda falha vira um log em JSON e o evento `email.falhou`, mas o e-mail não é tentado de novo. Um SMTP lento segura a requisição por até 10 s, e uma falha passageira do relay perde o e-mail. Com a cota de 300 e-mails por dia do Brevo (ADR 014), uma recusa por cota também perde o e-mail sem nova tentativa.

## Decisão proposta

- O auth-service ganha a própria tabela `outbox` no schema `auth` (depois da Fase 14), gravada na **mesma transação** do token de redefinição ou do convite. A linha guarda o tipo do e-mail, o destinatário e os dados do template, **nunca o token em claro**: o relay pede um token novo ao gerar a mensagem ou o token é cifrado com uma chave da aplicação. (Esse ponto precisa de decisão; ver Consequências.)
- Um relay `asyncio` dentro do próprio auth-service (sem container novo, como o da API) lê a `outbox`, envia pela porta `EnvioDeEmail` e marca `enviado_em`.
- Novas tentativas com espera exponencial (1 min, 5 min, 30 min, 2 h), no máximo 5. Esgotadas as tentativas, a linha recebe `falhou_em` e o evento `email.falhou` vai ao log-service (Fase 16).
- As rotas passam a responder sem esperar o SMTP: o convite responde 201 mesmo com o relay fora do ar.
- Os testes do Mailpit continuam valendo: o teste roda o relay uma vez e confere a caixa.

## Consequências

- Um e-mail gravado acaba enviado, mesmo com o SMTP fora por algumas horas.
- A entrega é "pelo menos uma vez": um e-mail pode chegar duplicado se o relay cair entre o envio e a marcação. Para redefinição de senha e convite, isso é aceitável.
- O token em claro não pode ficar no banco. As duas saídas são regerar o token no relay (o link fica válido a partir do envio, não do pedido) ou cifrá-lo na linha da outbox. A recomendação é regerar.
- O `email_enviado` do convite passa a dizer "na fila", e a tela precisa mostrar o estado do envio depois.
- Mais uma tabela e um relay para manter no auth-service. Com uma réplica só, não precisa de trava; com mais de uma, `SELECT ... FOR UPDATE SKIP LOCKED` (como no ADR 003).
- Momento sugerido: depois da Fase 14 (o schema `auth` nasce na baseline do PostgreSQL) e antes da Fase 16 (Brevo em produção, quando a cota passa a valer).
