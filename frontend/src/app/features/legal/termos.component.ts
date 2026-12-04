import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { DocumentoLegalComponent } from './documento-legal.component';
import { VERSAO_DOS_TERMOS } from './versao';

/**
 * Termos de uso. O texto é do Marcio, com revisão jurídica: cada [PREENCHER] marca o que falta.
 * Mudou o texto? Troque a versão aqui e no `TERMOS_VERSAO` do auth-service (ADR 019).
 */
@Component({
  selector: 'app-termos',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DocumentoLegalComponent, RouterLink],
  template: `
    <app-documento-legal>
      <h1>Termos de uso</h1>
      <p class="versao">Versão {{ versao }}</p>
      <p class="preencher">[PREENCHER: identificação do fornecedor do serviço (razão social ou nome, CNPJ ou CPF, endereço e e-mail de contato).]</p>

      <h2>1. O serviço</h2>
      <p class="preencher">[PREENCHER: o que o Nivelo oferece (diário de obra, fotos, relatórios), para quem e em que condições.]</p>

      <h2>2. Conta, empresa e equipe</h2>
      <p class="preencher">[PREENCHER: responsabilidade pela senha, pelo que a equipe registra, pelos convites e pelos dados das obras.]</p>

      <h2>3. Planos, pagamento e cancelamento</h2>
      <p class="preencher">[PREENCHER: planos, cobrança mensal pelo Stripe, renovação, cancelamento a qualquer momento, o que acontece ao voltar para o Free, política de reembolso e direito de arrependimento (art. 49 do CDC).]</p>

      <h2>4. Uso permitido</h2>
      <p class="preencher">[PREENCHER: condutas proibidas e consequências.]</p>

      <h2>5. Dados e privacidade</h2>
      <p>O tratamento de dados pessoais segue a <a routerLink="/privacidade">política de privacidade</a>. A empresa pode exportar os dados dela e pedir a exclusão a qualquer momento, em Assinatura.</p>

      <h2>6. Disponibilidade e responsabilidade</h2>
      <p class="preencher">[PREENCHER: disponibilidade, backups, limites de responsabilidade.]</p>

      <h2>7. Mudanças nestes termos</h2>
      <p class="preencher">[PREENCHER: como as mudanças são avisadas e quando passam a valer.]</p>

      <h2>8. Foro</h2>
      <p class="preencher">[PREENCHER: lei aplicável e foro.]</p>
    </app-documento-legal>
  `,
})
export class TermosComponent {
  readonly versao = VERSAO_DOS_TERMOS;
}
