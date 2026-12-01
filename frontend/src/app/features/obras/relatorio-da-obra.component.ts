import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { paraErroDaApi } from '../../core/http/erro-da-api';
import { hoje } from '../../shared/formatos';
import { DIAS_NO_RELATORIO_MAXIMO, RelatorioService, diasNoPeriodo } from './relatorio.service';

function inicioDoMes(dia: string): string {
  return `${dia.slice(0, 8)}01`;
}

/**
 * Baixa o RDO em PDF da obra num período de até 31 dias. Vale para os três papéis: a API só
 * põe no PDF os diários publicados, e o cliente e o encarregado só alcançam as obras deles.
 */
@Component({
  selector: 'app-relatorio-da-obra',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule],
  template: `
    <div class="cartao">
      <strong class="titulo-lateral">Relatório em PDF</strong>
      <div class="periodo">
        <div class="campo">
          <label for="relatorio-de">De</label>
          <input id="relatorio-de" type="date" [ngModel]="de()" (ngModelChange)="de.set($event); erroDaApi.set(null)" [max]="ate()" />
        </div>
        <div class="campo">
          <label for="relatorio-ate">Até</label>
          <input id="relatorio-ate" type="date" [ngModel]="ate()" (ngModelChange)="ate.set($event); erroDaApi.set(null)" [min]="de()" />
        </div>
      </div>
      @if (problema() ?? erroDaApi(); as p) { <span class="ajuda erro" role="alert">{{ p }}</span> }
      <button type="button" class="btn btn-pequeno btn-bloco" (click)="baixar()" [disabled]="ocupado() || !!problema()">
        {{ ocupado() ? 'Gerando o PDF…' : 'Baixar o relatório' }}
      </button>
      <span class="ajuda">Só os diários publicados entram, com fotos e ocorrências. Até {{ MAXIMO }} dias por relatório.</span>
    </div>
  `,
  styles: `
    .periodo { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 8px 0; }
    .erro { color: var(--perigo, #b91c1c); display: block; margin-bottom: 6px; }
  `,
})
export class RelatorioDaObraComponent {
  private relatorios = inject(RelatorioService);

  readonly obraId = input.required<string>();
  readonly MAXIMO = DIAS_NO_RELATORIO_MAXIMO;

  readonly ate = signal(hoje());
  readonly de = signal(inicioDoMes(hoje()));
  readonly ocupado = signal(false);
  readonly erroDaApi = signal<string | null>(null);

  readonly problema = computed(() => {
    const de = this.de();
    const ate = this.ate();
    if (!de || !ate) return 'Escolha as duas datas.';
    const dias = diasNoPeriodo(de, ate);
    if (dias < 1) return 'A data final vem antes da inicial.';
    if (dias > DIAS_NO_RELATORIO_MAXIMO) return `O período tem ${dias} dias; o máximo é ${DIAS_NO_RELATORIO_MAXIMO}.`;
    return null;
  });

  async baixar(): Promise<void> {
    this.ocupado.set(true);
    this.erroDaApi.set(null);
    try {
      const { blob, nome } = await this.relatorios.baixar(this.obraId(), this.de(), this.ate());
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = nome;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      this.erroDaApi.set(paraErroDaApi(e).mensagem);
    } finally {
      this.ocupado.set(false);
    }
  }
}
