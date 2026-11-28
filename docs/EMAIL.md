# E-mail: Brevo em produção

Todo e-mail do Nivelo sai do auth-service por um único adaptador SMTP, configurado só por variáveis (ADR 014). No dev e no CI o destino é o Mailpit (`http://127.0.0.1:8025`); em produção, o relay SMTP do Brevo. Os templates ficam em `auth-service/app/templates/email/`, em HTML e texto puro.

| E-mail | Quando sai | Template |
|---|---|---|
| Redefinição de senha | "Esqueci minha senha" | `redefinicao_de_senha` |
| Convite | o dono convida encarregado ou cliente | `convite` |
| Pagamento falhou | webhook `invoice.payment_failed` do Stripe | `pagamento_falhou` |
| Boas-vindas | depois do cadastro | `boas_vindas` |

Se o envio falhar (SMTP fora, recusa, cota estourada), a requisição continua: o auth-service grava um log em JSON (`"evento": "email.falhou"`) e manda o evento `email.falhou` ao log-service, sem o e-mail do destinatário. O convite responde `email_enviado: false`, e a tela pede para convidar de novo.

## 1. Conta e chave SMTP

1. Crie a conta em brevo.com com o e-mail do Nivelo.
2. **SMTP & API → SMTP:** anote o **login** (algo como `xxxxxx@smtp-brevo.com`) e gere uma **chave SMTP** nova, só para o Nivelo. Ela aparece uma vez; guarde no gerenciador de senhas.

## 2. Autenticar o domínio (SPF, DKIM e DMARC)

Em **Senders, Domains & Dedicated IPs → Domains → Add a domain**, informe o `NIVELO_DOMINIO`. O Brevo mostra os registros DNS. Cadastre todos na Cloudflare com o **proxy desligado** (nuvem cinza; registro TXT e CNAME de e-mail não passa pelo proxy):

| Tipo | Nome | Valor | Para quê |
|---|---|---|---|
| TXT | `@` | `brevo-code:...` (o código que o Brevo mostrar) | prova que o domínio é seu |
| TXT | `@` | `v=spf1 include:spf.brevo.com ~all` | SPF. Se já existir um SPF, **junte** o `include` no mesmo registro: dois registros SPF invalidam os dois |
| CNAME ou TXT | os nomes `..._domainkey` que o Brevo mostrar | os valores que o Brevo mostrar | DKIM |
| TXT | `_dmarc` | `v=DMARC1; p=none; rua=mailto:dmarc@<domínio>` | DMARC, começando só em observação |

Volte ao Brevo e clique em **Authenticate this email domain**. A propagação leva de minutos a algumas horas.

**DMARC em duas etapas:** comece em `p=none` e leia os relatórios (`rua`) por uma ou duas semanas. Quando só aparecerem envios do Brevo aprovados, troque para `p=quarantine`. O checklist de lançamento (Fase 19) exige `quarantine`.

## 3. Remetente

Em **Senders → Add a sender**: nome `Nivelo` e e-mail `nao-responda@<domínio>`. As respostas vão para o suporte pelo cabeçalho `Reply-To`.

## 4. Variáveis da produção (`/opt/nivelo/.env`)

| Variável | Valor |
|---|---|
| `SMTP_HOST` | `smtp-relay.brevo.com` |
| `SMTP_PORT` | `587` |
| `SMTP_STARTTLS` | `true` |
| `SMTP_USERNAME` | o login SMTP do passo 1 |
| `SMTP_PASSWORD` | a chave SMTP do passo 1 |
| `EMAIL_FROM` | `nao-responda@<domínio>` (vazio = esse mesmo valor) |
| `EMAIL_FROM_NAME` | `Nivelo` |
| `EMAIL_REPLY_TO` | o e-mail do suporte, ex.: `suporte@<domínio>` |

Depois de editar: `cd /opt/nivelo && docker compose up -d auth-service`. Nenhuma mudança de código.

## 5. Conferir a entrega

1. Peça "Esqueci minha senha" para uma conta Gmail e uma Outlook, e convide uma delas. Os dois e-mails precisam cair na **caixa de entrada**, não no spam.
2. No Gmail, **Mostrar original**: `SPF: PASS`, `DKIM: PASS` e `DMARC: PASS`.
3. Mande um convite para o endereço que o mail-tester.com mostrar e confira a nota: **9/10 ou mais**.
4. **Brevo → Transactional → Logs:** cada envio aparece como entregue.

## 6. Cota e marketing

- O plano grátis do Brevo tem **300 e-mails por dia, somando transacional e marketing**. Uma campanha pode impedir um e-mail de redefinição de senha de sair. Campanhas só depois de separar a cota (plano pago ou conta separada).
- **Nenhum contato vai para o Brevo nesta fase.** O consentimento de marketing (LGPD) fica registrado em `auth.usuarios`: `aceita_marketing` (opt-in, desmarcado por padrão), `consentimento_em` e `consentimento_versao` (a versão do texto, `CONSENTIMENTO_VERSAO`). A sincronização dos contatos que aceitaram é da Fase 20, por uma camada anticorrupção (`brevo_gateway`).
- Mudou o texto da caixa de consentimento? Troque o `CONSENTIMENTO_VERSAO` (padrão no `auth-service/app/core/config.py`) para que os aceites novos registrem a versão nova.
