import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink } from '@angular/router';

/** Moldura das páginas públicas de texto (termos, privacidade): marca, título e volta. */
@Component({
  selector: 'app-documento-legal',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    <div class="documento">
      <a routerLink="/" class="marca">Nivelo</a>
      <article>
        <ng-content />
      </article>
      <nav class="rodape"><a routerLink="/termos">Termos de uso</a> · <a routerLink="/privacidade">Privacidade</a> · <a routerLink="/">Início</a></nav>
    </div>
  `,
  styles: `
    .documento { max-width: 760px; margin: 0 auto; padding: 32px 20px 64px; display: flex; flex-direction: column; gap: 24px; }
    .marca { font-weight: 800; font-size: 20px; color: var(--tinta-1); text-decoration: none; }
    article { display: flex; flex-direction: column; gap: 12px; line-height: 1.6; color: var(--tinta-1); }
    article ::ng-deep h1 { font-size: 30px; font-weight: 800; }
    article ::ng-deep h2 { font-size: 20px; margin-top: 16px; }
    article ::ng-deep .versao { color: var(--tinta-3); font-family: var(--fonte-mono); font-size: 13px; }
    article ::ng-deep .preencher { background: #fef3c7; padding: 2px 4px; }
    .rodape { color: var(--tinta-3); font-size: 14px; }
  `,
})
export class DocumentoLegalComponent {}
