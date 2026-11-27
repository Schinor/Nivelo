# ADR 014 — E-mail: Mailpit no dev e no CI, Brevo em produção

- **Status:** aceito (27/11/2026)
- **Data:** 27/11/2026
- **Substitui:** o SMTP de testes usado até a P2

## Contexto

O sistema envia e-mails transacionais (redefinição de senha, convite, pagamento falhou) e vai precisar de e-mails de marketing para o próprio SaaS. O provedor SMTP usado até a P2 servia só para teste. O Brevo junta, numa conta, o relay SMTP transacional e as campanhas de marketing, com um plano grátis de 300 e-mails por dia somando os dois tipos.

## Decisão

- Todo envio passa por uma porta de e-mail com um único adaptador SMTP, configurado só por variáveis. O domínio não conhece o provedor.
- Dev e CI usam o Mailpit (SMTP na 1025, tela e API na 8025, só em `127.0.0.1`). Os testes conferem as mensagens pela API do Mailpit.
- Produção usa o relay SMTP do Brevo, com o domínio autenticado por SPF, DKIM e DMARC.
- Os templates ficam no repositório, em HTML e texto puro, para serem testáveis no Mailpit.
- Marketing só com consentimento registrado (`aceita_marketing`, `consentimento_em`, `consentimento_versao`), opt-in desmarcado por padrão. A sincronização de contatos com o Brevo fica para depois do lançamento, por uma camada anticorrupção (`brevo_gateway`).

## Consequências

- Trocar de provedor é trocar variáveis.
- A cota grátis é compartilhada: uma campanha pode impedir um e-mail de redefinição de senha. Campanhas só depois de separar a cota (plano pago ou conta separada).
- Falha de envio gera log e o evento `email.falhou`, sem derrubar a requisição.
- O Mailpit existe só nos composes de dev e CI, nunca em produção.
