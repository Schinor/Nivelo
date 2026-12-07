import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { AvisosService } from '../../core/avisos.service';
import { ErroDaApi, paraErroDaApi } from '../../core/http/erro-da-api';
import { PrivacidadeService } from './privacidade.service';

/**
 * Excluir a própria conta (LGPD, ADR 019), confirmando a senha. Quem é a única dona de uma
 * empresa recebe a recusa da API (409) dizendo qual empresa resolver antes.
 */
@Component({
  selector: 'app-excluir-conta',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <section aria-labelledby="excluir-conta-t" class="cartao cartao-g">
      <h2 id="excluir-conta-t">Excluir a conta</h2>
      @if (!aberto()) {
        <p class="sub">Apaga a sua conta, o perfil e a foto. Os diários que você registrou continuam com a empresa, sem o seu nome.</p>
        <button type="button" class="btn btn-perigo esquerda" (click)="aberto.set(true)">Quero excluir a minha conta</button>
      } @else {
        <form class="formulario" (ngSubmit)="excluir()" #f="ngForm">
          <p class="sub">Não dá para desfazer. Se você é a única pessoa dona de uma empresa, exclua a empresa antes, em Assinatura.</p>
          <div class="campo">
            <label for="senha-exclusao">Sua senha</label>
            <input id="senha-exclusao" name="senha" type="password" required autocomplete="current-password" [(ngModel)]="senha" />
          </div>
          @if (erro(); as e) { <p class="alerta alerta-erro" role="alert">{{ e.mensagem }}</p> }
          <div class="acoes">
            <button type="submit" class="btn btn-perigo" [disabled]="enviando() || f.invalid">{{ enviando() ? 'Excluindo…' : 'Excluir a conta' }}</button>
            <button type="button" class="btn" (click)="cancelar()" [disabled]="enviando()">Cancelar</button>
          </div>
        </form>
      }
    </section>
  `,
  styles: `
    .acoes { display: flex; gap: 8px; flex-wrap: wrap; }
    .esquerda { align-self: flex-start; }
  `,
})
export class ExcluirContaComponent {
  private servico = inject(PrivacidadeService);
  private auth = inject(AuthService);
  private avisos = inject(AvisosService);
  private router = inject(Router);

  readonly aberto = signal(false);
  readonly enviando = signal(false);
  readonly erro = signal<ErroDaApi | null>(null);
  senha = '';

  cancelar(): void {
    this.aberto.set(false);
    this.senha = '';
    this.erro.set(null);
  }

  async excluir(): Promise<void> {
    this.enviando.set(true);
    this.erro.set(null);
    try {
      await this.servico.excluirConta(this.senha);
      this.auth.limparSessao();
      this.avisos.sucesso('Conta excluída.');
      await this.router.navigate(['/']);
    } catch (e) {
      this.erro.set(paraErroDaApi(e));
    } finally {
      this.enviando.set(false);
    }
  }
}
