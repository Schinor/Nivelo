import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AuthService } from '../../core/auth.service';

/** Endereço que não existe: diz isso em vez de voltar calado para a landing. */
@Component({
  selector: 'app-nao-encontrada',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    <main class="erro">
      <a routerLink="/" class="marca">Nivelo</a>
      <span class="codigo" aria-hidden="true">404</span>
      <h1>Página não encontrada</h1>
      <p>O endereço pode ter sido digitado errado, ou a página saiu do ar. Se você chegou por um link do Nivelo, avise o suporte.</p>
      <a class="btn btn-primario btn-grande" [routerLink]="auth.isLoggedIn() ? '/obras' : '/'">{{ auth.isLoggedIn() ? 'Ir para as obras' : 'Ir para o início' }}</a>
    </main>
  `,
  styles: `
    .erro { max-width: 560px; margin: 0 auto; min-height: 100vh; padding: 32px 20px; display: flex; flex-direction: column; justify-content: center; gap: 16px; }
    .marca { font-weight: 800; font-size: 20px; color: var(--tinta-1); text-decoration: none; }
    .codigo { font-family: var(--fonte-mono); font-size: 56px; color: var(--tinta-3); line-height: 1; }
    h1 { font-weight: 800; font-size: 30px; }
    p { color: var(--tinta-2); }
    .btn { align-self: flex-start; }
  `,
})
export class NaoEncontradaComponent {
  readonly auth = inject(AuthService);
}
