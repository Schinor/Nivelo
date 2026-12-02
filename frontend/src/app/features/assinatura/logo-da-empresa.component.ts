import { ChangeDetectionStrategy, Component, OnInit, inject, input, signal } from '@angular/core';
import { AvisosService } from '../../core/avisos.service';
import { mensagemDe } from '../../core/http/erro-da-api';
import { LogoService } from './logo.service';

/**
 * O logo que sai no cabeçalho do relatório em PDF. Enviar é do plano Construtora (a API responde
 * 402 nos outros); nos outros planos o relatório sai com "feito com Nivelo" no rodapé.
 */
@Component({
  selector: 'app-logo-da-empresa',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section aria-labelledby="logo-t" class="cartao cartao-g">
      <h2 id="logo-t">Logo no relatório</h2>
      @if (url(); as u) {
        <img class="previa" [src]="u" alt="Logo da empresa" />
      }
      @if (liberado()) {
        <p class="sub">Sai no cabeçalho do relatório em PDF, no lugar do nome da empresa. JPEG, PNG ou WEBP de até 2 MB.</p>
        <div class="acoes">
          <label class="btn btn-contorno" [class.desabilitado]="ocupado()">
            {{ url() ? 'Trocar o logo' : 'Enviar o logo' }}
            <input type="file" accept="image/jpeg,image/png,image/webp" (change)="escolher($event)" [disabled]="ocupado()" hidden />
          </label>
          @if (url()) {
            <button type="button" class="btn btn-perigo" (click)="apagar()" [disabled]="ocupado()">Tirar o logo</button>
          }
        </div>
      } @else {
        <p class="sub">
          O logo da empresa no relatório é do plano Construtora. Nos outros planos, o relatório sai com o nome da empresa e "feito com Nivelo" no rodapé.
          @if (url()) { O logo enviado fica guardado e volta a sair quando a empresa estiver no Construtora. }
        </p>
        @if (url()) {
          <button type="button" class="btn btn-perigo esquerda" (click)="apagar()" [disabled]="ocupado()">Tirar o logo</button>
        }
      }
    </section>
  `,
  styles: `
    .previa { max-height: 64px; max-width: 240px; object-fit: contain; align-self: flex-start; }
    .acoes { display: flex; gap: 8px; flex-wrap: wrap; }
    .esquerda { align-self: flex-start; }
    .desabilitado { opacity: .6; pointer-events: none; }
  `,
})
export class LogoDaEmpresaComponent implements OnInit {
  private logos = inject(LogoService);
  private avisos = inject(AvisosService);

  /** Os direitos efetivos da empresa permitem o logo (plano Construtora em dia). */
  readonly liberado = input.required<boolean>();

  readonly url = signal<string | null>(null);
  readonly ocupado = signal(false);

  async ngOnInit(): Promise<void> {
    try {
      this.url.set(await this.logos.url());
    } catch {
      this.url.set(null);
    }
  }

  async escolher(evento: Event): Promise<void> {
    const campo = evento.target as HTMLInputElement;
    const arquivo = campo.files?.[0];
    campo.value = '';
    if (!arquivo) return;
    this.ocupado.set(true);
    try {
      this.url.set(await this.logos.enviar(arquivo));
      this.avisos.sucesso('Logo atualizado. Ele sai nos próximos relatórios.');
    } catch (e) {
      this.avisos.erro(mensagemDe(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  async apagar(): Promise<void> {
    this.ocupado.set(true);
    try {
      await this.logos.apagar();
      this.url.set(null);
      this.avisos.sucesso('Logo retirado.');
    } catch (e) {
      this.avisos.erro(mensagemDe(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
