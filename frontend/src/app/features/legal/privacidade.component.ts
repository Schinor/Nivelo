import { ChangeDetectionStrategy, Component } from '@angular/core';
import { DocumentoLegalComponent } from './documento-legal.component';
import { VERSAO_DOS_TERMOS } from './versao';

/**
 * Política de privacidade (LGPD). O texto é do Marcio, com revisão jurídica: cada [PREENCHER]
 * marca o que falta. Os fatos técnicos abaixo vêm do sistema (ADR 019) e devem continuar certos.
 */
@Component({
  selector: 'app-privacidade',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DocumentoLegalComponent],
  template: `
    <app-documento-legal>
      <h1>Política de privacidade</h1>
      <p class="versao">Versão {{ versao }}</p>
      <p class="preencher">[PREENCHER: controlador dos dados e encarregado (DPO), com o e-mail de contato.]</p>

      <h2>1. Quais dados tratamos</h2>
      <p>Da conta: nome, e-mail e senha (guardada só como hash). Da empresa: nome e, se informado, CPF ou CNPJ. Das obras: endereço, nome do cliente, diários, ocorrências, fotos e comentários registrados pela equipe. Da assinatura: o identificador do cliente no Stripe (os dados do cartão ficam só no Stripe).</p>
      <p class="preencher">[PREENCHER: dados técnicos (registros de acesso, endereço IP) e por quanto tempo ficam.]</p>

      <h2>2. Para quê</h2>
      <p class="preencher">[PREENCHER: finalidades e bases legais (execução de contrato, obrigação legal, legítimo interesse, consentimento para e-mails de marketing).]</p>

      <h2>3. Com quem compartilhamos</h2>
      <p class="preencher">[PREENCHER: operadores (Stripe para pagamento, Brevo para e-mail, provedor da VPS e do backup) e onde ficam os dados.]</p>

      <h2>4. E-mails de marketing</h2>
      <p>Só com o seu consentimento, pedido numa caixa que vem desmarcada no cadastro. Você muda a decisão quando quiser, em Minha conta.</p>

      <h2>5. Seus direitos</h2>
      <p>O dono da empresa exporta todos os dados dela (um arquivo ZIP com os dados e as fotos, por um link que vale 24 horas) e pede a exclusão da empresa, que acontece 30 dias depois do pedido; até lá dá para desistir. Qualquer pessoa exclui a própria conta em Minha conta, confirmando a senha.</p>
      <p class="preencher">[PREENCHER: como pedir acesso, correção e os demais direitos do art. 18 da LGPD, e o prazo de resposta.]</p>

      <h2>6. Por quanto tempo guardamos</h2>
      <p>Os dados ficam enquanto a conta e a empresa existirem. Depois da exclusão, as cópias de segurança ainda os guardam por até 4 semanas, até serem substituídas. Os registros de auditoria guardam só identificadores numéricos, sem nome nem e-mail.</p>
      <p class="preencher">[PREENCHER: retenções por obrigação legal, se houver.]</p>

      <h2>7. Segurança</h2>
      <p class="preencher">[PREENCHER: medidas de segurança e como avisamos de incidentes.]</p>
    </app-documento-legal>
  `,
})
export class PrivacidadeComponent {
  readonly versao = VERSAO_DOS_TERMOS;
}
