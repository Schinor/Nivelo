# Configuração do Stripe

O modo é uma escolha explícita: sem `STRIPE_MODO_LIVE=true`, a API só sobe com a chave de **teste**;
com ele, só com a de **produção**. Qualquer mistura derruba o boot, de propósito. Os passos 1 a 6
valem para os dois modos (no painel, cada modo tem os próprios produtos, preços, webhook e portal);
a virada para o live, no lançamento, está no passo 7. Chaves e segredos ficam só no `.env` da
produção, nunca no repositório.

Quem muda o plano é só o webhook. Voltar do checkout não altera nada: a tela `/assinatura` aguarda a
confirmação consultando a API.

## 1. Produtos e preços

Em **Product catalog → Add product**, com moeda BRL e cobrança recorrente mensal:

| Produto | Preço | Imagem |
|---|---|---|
| Nivelo Free | R$ 0,00/mês | `docs/stripe/nivelo-free.png` |
| Nivelo Pro | R$ 29,90/mês | `docs/stripe/nivelo-pro.png` |
| Nivelo Construtora | R$ 69,90/mês | `docs/stripe/nivelo-construtora.png` |

A imagem é enviada no campo **Image** do produto e aparece no Checkout. Use o PNG: os `.svg` da mesma
pasta são a fonte editável, e o Stripe não os aceita como imagem de produto.

Copie o ID do **preço** do Pro e da Construtora: na página do produto, seção **Pricing**, abra o
preço mensal e use o ID que começa com `price_`. O ID que aparece no topo da página do produto
começa com `prod_` e **não serve**: com ele o checkout responde 503 (seção 6).

## 2. Portal do cliente

Em **Settings → Billing → Customer portal**:

- permita trocar de plano entre Pro e Construtora;
- permita o cancelamento **imediato** (para o teste);
- defina o link de retorno como `https://<NIVELO_DOMINIO>/assinatura`;
- salve as alterações do modo de teste.

## 3. Webhook

Em **Developers → Webhooks → Add destination**:

- URL: `https://<NIVELO_DOMINIO>/webhooks/stripe` (o Stripe entra pelo domínio público, pela
  Cloudflare e pelo Caddy);
- eventos: `checkout.session.completed`, `customer.subscription.updated`,
  `customer.subscription.deleted` e `invoice.payment_failed`.

Depois de criar, copie o **Signing secret** do destino.

## 4. Variáveis da produção (`/opt/nivelo/.env`)

| Variável | Valor |
|---|---|
| `STRIPE_MODO_LIVE` | vazio ou `false` no teste; `true` só depois do passo 7 |
| `STRIPE_SECRET_KEY` | Developers → API keys → Secret key, do mesmo modo de `STRIPE_MODO_LIVE` |
| `STRIPE_WEBHOOK_SECRET` | Signing secret do passo 3 |
| `STRIPE_PRICE_PRO` | ID do preço do Pro (`price_...`, nunca `prod_...`) |
| `STRIPE_PRICE_CONSTRUTORA` | ID do preço da Construtora (`price_...`, nunca `prod_...`) |
| `AUTH_INTERNAL_TOKEN` | `openssl rand -hex 32` (sem ele, a Minha Conta não carrega, o e-mail de inadimplência não sai e o painel admin fica sem usuários) |

O `FRONTEND_URL` (para onde o Stripe devolve o usuário) é montado pelo `docker-compose.yml` a partir
do `NIVELO_DOMINIO`. Sem qualquer uma das quatro variáveis `STRIPE_*`, o checkout e o webhook
respondem 503.

### Troca para a VPS (Fase 15, ainda em modo de teste)

1. Crie um destino de webhook **novo** com a URL do domínio novo (passo 3) e os mesmos eventos.
2. Ponha o **Signing secret novo** em `STRIPE_WEBHOOK_SECRET` no `.env` da VPS. Cada destino tem o
   seu segredo: o antigo não vale para o novo.
3. Troque o link de retorno do portal (passo 2) para o domínio novo.
4. Faça um checkout de teste no domínio novo e confira, em **Developers → Webhooks → <destino>**, o
   evento entregue com 200.
5. Só depois da virada (`docs/DEPLOY.md`), **desative** o destino antigo, o do subdomínio do professor.

Na stack do professor, antes do **Pull and redeploy**, o dump do banco era o passo 0 do deploy
(`git show bcbb117:docs/DEPLOY.md`): a migração `008_remove_premium` apagava as colunas e a tabela do
premium antigo. Desde a Fase 14 o esquema nasce da baseline do PostgreSQL (ADR 016).

## 5. Teste

| Cartão | Resultado |
|---|---|
| `4242 4242 4242 4242` | pagamento aprovado |
| `4000 0000 0000 0341` | anexa, mas a cobrança falha (provoca `invoice.payment_failed`) |

Data futura qualquer e CVC qualquer. O caminho completo, como dono de uma empresa:

1. **Assinatura → Assinar Pro** abre o Checkout. Pague com o cartão aprovado.
2. A tela volta com "Confirmando pagamento…" e passa para o Pro quando o webhook chegar.
3. Em Developers → Webhooks, o evento aparece com resposta 200.
4. **Gerenciar assinatura** abre o portal. Cancele: a empresa volta para o Free.
5. No **Painel** do admin (`/admin`), o MRR de teste mostra R$ 29,90 enquanto a assinatura está
   ativa e volta a R$ 0,00 depois do cancelamento.

Se a tela ficar em "Confirmando pagamento…" até o aviso de demora, veja em Developers → Webhooks a
resposta recebida: 400 é `STRIPE_WEBHOOK_SECRET` errado, 503 é variável faltando, e 500 está no log
do `api`. Teste local:
`stripe listen --forward-to localhost:8000/webhooks/stripe`.

## 6. Se o checkout responder 503

A resposta "Não foi possível falar com o meio de pagamento" quer dizer que o Stripe recusou a
chamada ou não foi alcançado. "Pagamentos não configurados neste ambiente" é outra coisa: falta uma
das variáveis `STRIPE_*`.

Em **Containers → api → Logs**, procure `Stripe recusou a chamada`. A linha traz o tipo do erro, o
status HTTP, o código, o campo recusado e a mensagem do Stripe.

| No log | Causa provável | O que fazer |
|---|---|---|
| `campo=line_items[0][price]` ou `No such price` | O ID é de produto (`prod_`), ou o preço é de outra conta ou de outro modo | Copie o ID que começa com `price_`, com o painel em modo de teste, na conta da chave |
| Mensagem sobre `recurring price` ou modo `subscription` | O preço foi criado como pagamento único | Crie um preço recorrente mensal e troque a variável |
| `campo=success_url` ou `Not a valid URL` | `FRONTEND_URL` vazia ou sem `https://` | Use a URL pública completa |
| `campo=customer` ou `No such customer` | A empresa guardou um cliente de outra conta do Stripe | Limpe o `stripe_customer_id` dessa empresa |
| `AuthenticationError` | Chave errada, revogada ou colada com espaço | Copie a Secret key de teste de novo |
| `PermissionError` | Chave restrita sem permissão | Use a Secret key padrão |
| `APIConnectionError` | O container não alcança `api.stripe.com` | Verifique a saída de rede do host |
| `IdempotencyError` | O nome ou o e-mail do dono mudou entre tentativas em menos de 24 h | Espere 24 h ou teste com outra empresa |

Caso real (12/11/2026): o log mostrou
`InvalidRequestError http=400 codigo=resource_missing campo=line_items[0][price]: No such price: 'prod_...'`.
A variável do preço estava com o ID do produto. Com os IDs `price_` nas duas variáveis e o redeploy,
o checkout passou a abrir.

Depois de corrigir uma variável, faça **Pull and redeploy**: o container só recebe o valor novo ao
ser recriado.

## 7. Modo live (lançamento, Fase 19)

Feito por você no painel do Stripe; o Code não tem acesso à conta. Anote cada ID novo: nada do modo
de teste vale no live.

1. **Ative a conta** (Settings → Business → Activate): dados da empresa ou do MEI, conta bancária
   para os repasses e a descrição que aparece na fatura do cartão (ex.: `NIVELO`).
2. Desligue o **Test mode** no canto do painel. Tudo daqui para baixo é no live.
3. **Produtos e preços** como no passo 1 (mesmos valores e imagens). Copie os dois `price_` novos.
4. **Portal do cliente** como no passo 2, com uma diferença: o cancelamento é **no fim do período**
   (não imediato), o mesmo que a exclusão agendada da empresa usa. Salve as alterações do live.
5. **Webhook** novo como no passo 3, com a URL do domínio de produção e os mesmos quatro eventos.
   Copie o **Signing secret** desse destino.
6. No `/opt/nivelo/.env` da VPS:

   ```
   STRIPE_MODO_LIVE=true
   STRIPE_SECRET_KEY=<Secret key do live>
   STRIPE_WEBHOOK_SECRET=<Signing secret do destino live>
   STRIPE_PRICE_PRO=<price_ do Pro no live>
   STRIPE_PRICE_CONSTRUTORA=<price_ da Construtora no live>
   ```

   e `docker compose up -d api` para recriar o container. Se o log mostrar `exige a chave de
   produção` ou `só aceita a chave de teste`, a chave e o modo não combinam.
7. **Assinatura real:** com uma conta nova no domínio de produção, assine o Pro com o seu cartão.
   Confira: a tela passa para o Pro, o evento aparece com 200 em Developers → Webhooks, e o painel do
   admin mostra "Cobrança real" e MRR de R$ 29,90.
8. **Reembolso:** em Payments, abra o pagamento e use **Refund**. Depois cancele pelo **Gerenciar
   assinatura**; no fim do período a empresa volta para o Free.
9. Desative o destino de webhook do **modo de teste** que aponta para a produção (ele continua
   útil só no ambiente de teste).

As empresas que assinaram no modo de teste guardam um `stripe_customer_id` de teste, que não existe
no live: o checkout delas responde 503 com `No such customer` (seção 6). Antes da virada, limpe os
clientes de teste da produção:

```sql
UPDATE api.assinaturas SET stripe_customer_id = NULL, stripe_subscription_id = NULL,
  stripe_price_id = NULL, plano = 'free', status = 'active', valor_mensal_centavos = 0,
  periodo_fim = NULL, cancelar_no_fim = false
WHERE stripe_customer_id IS NOT NULL;
```

(como `postgres`, que ignora a RLS; confira o número de linhas antes do `COMMIT`).

### Exclusão da empresa e o Stripe (ADR 019)

- Ao **agendar** a exclusão, a assinatura passa a `cancel_at_period_end`: não renova, mas a empresa
  usa o período já pago. Ao **desistir**, volta a renovar.
- No **dia da exclusão**, a tarefa da LGPD apaga o cliente no Stripe, o que cancela de vez o que
  restar e tira de lá o nome e o e-mail. As faturas já emitidas continuam no Stripe (obrigação
  fiscal). Um aviso `customer.subscription.deleted` que chegar depois não acha a empresa e é ignorado.
