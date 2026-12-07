import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ExclusaoOut } from '../../api/models/exclusao-out';
import { ExportacaoOut } from '../../api/models/exportacao-out';
import { AuthService } from '../../core/auth.service';
import { AvisosService } from '../../core/avisos.service';
import { mensagemDe } from '../../core/http/erro-da-api';
import { PrivacidadeService, tamanhoLegivel } from './privacidade.service';

/**
 * Os dados da empresa (LGPD, ADR 019), só para o dono: exportar tudo num ZIP e excluir a
 * empresa, 30 dias depois do pedido. A API confere o papel e o nome digitado.
 */
@Component({
  selector: 'app-dados-da-empresa',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, FormsModule],
  template: `
    <section aria-labelledby="exportar-t" class="cartao cartao-g">
      <h2 id="exportar-t">Exportar os dados</h2>
      <p class="sub">Um arquivo ZIP com as obras, os diários, as ocorrências, as fotos e a assinatura da empresa. Ele fica pronto em alguns minutos, você recebe um e-mail e pode baixar aqui por 24 horas.</p>
      @if (ultima(); as e) {
        @switch (e.status) {
          @case ('pendente') { <p class="alerta alerta-info" role="status">Preparando o arquivo pedido em {{ e.pedida_em | date: 'dd/MM HH:mm' }}…</p> }
          @case ('pronta') {
            <p class="alerta alerta-info">Pronto: {{ tamanho(e.tamanho_bytes) }}, disponível até {{ e.expira_em | date: 'dd/MM HH:mm' }}.</p>
          }
          @case ('falhou') { <p class="alerta alerta-erro">Não foi possível preparar o último arquivo. Peça de novo.</p> }
        }
      }
      <div class="acoes">
        @if (ultima()?.status === 'pronta') {
          <button type="button" class="btn btn-primario" (click)="baixar(ultima()!.id)" [disabled]="ocupado()">Baixar o ZIP</button>
        }
        @if (ultima()?.status === 'pendente') {
          <button type="button" class="btn btn-contorno" (click)="carregar()" [disabled]="ocupado()">Atualizar</button>
        } @else {
          <button type="button" class="btn btn-contorno" (click)="exportar()" [disabled]="ocupado()">Pedir a exportação</button>
        }
      </div>
    </section>

    <section aria-labelledby="excluir-t" class="cartao cartao-g perigo">
      <h2 id="excluir-t">Excluir a empresa</h2>
      @if (exclusao(); as x) {
        <p class="alerta alerta-erro" role="status">
          A exclusão está agendada para <strong>{{ x.agendada_para | date: 'dd/MM/yyyy' }}</strong>. Nesse dia as obras, os diários, as fotos e a assinatura são apagados de vez. Até lá tudo funciona normalmente.
        </p>
        <button type="button" class="btn btn-contorno esquerda" (click)="desistir()" [disabled]="ocupado()">Desistir da exclusão</button>
      } @else {
        <p class="sub">A exclusão acontece 30 dias depois do pedido; até lá qualquer dono pode desistir. A assinatura para de renovar. Antes, se quiser, exporte os dados. As contas das pessoas continuam.</p>
        <div class="campo">
          <label for="confirma">Para confirmar, digite o nome da empresa: <strong>{{ nomeDaEmpresa() }}</strong></label>
          <input id="confirma" name="confirma" [(ngModel)]="digitado" autocomplete="off" />
        </div>
        <button type="button" class="btn btn-perigo esquerda" (click)="excluir()" [disabled]="ocupado() || !digitado.trim()">Agendar a exclusão</button>
      }
    </section>
  `,
  styles: `
    .acoes { display: flex; gap: 8px; flex-wrap: wrap; }
    .esquerda { align-self: flex-start; }
    .perigo { border-color: var(--vermelho, #b42318); }
  `,
})
export class DadosDaEmpresaComponent implements OnInit {
  private servico = inject(PrivacidadeService);
  private avisos = inject(AvisosService);
  private auth = inject(AuthService);

  readonly exportacoes = signal<ExportacaoOut[]>([]);
  readonly exclusao = signal<ExclusaoOut | null>(null);
  readonly ocupado = signal(false);
  readonly ultima = computed<ExportacaoOut | null>(() => this.exportacoes()[0] ?? null);
  readonly nomeDaEmpresa = computed(() => this.auth.contexto()?.empresa_nome ?? '');
  digitado = '';
  readonly tamanho = tamanhoLegivel;

  ngOnInit(): void {
    void this.carregar();
  }

  async carregar(): Promise<void> {
    try {
      const [exportacoes, exclusao] = await Promise.all([this.servico.exportacoes(), this.servico.exclusao()]);
      this.exportacoes.set(exportacoes);
      this.exclusao.set(exclusao);
    } catch (e) {
      this.avisos.erro(mensagemDe(e));
    }
  }

  private async agir(acao: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await acao();
    } catch (e) {
      this.avisos.erro(mensagemDe(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  exportar(): Promise<void> {
    return this.agir(async () => {
      const nova = await this.servico.pedirExportacao();
      this.exportacoes.update((lista) => [nova, ...lista]);
      this.avisos.sucesso('Pedido feito. Você recebe um e-mail quando o arquivo ficar pronto.');
    });
  }

  baixar(id: string): Promise<void> {
    return this.agir(async () => {
      window.location.href = await this.servico.linkDaExportacao(id);
    });
  }

  excluir(): Promise<void> {
    return this.agir(async () => {
      this.exclusao.set(await this.servico.agendarExclusao(this.digitado));
      this.digitado = '';
      this.avisos.sucesso('Exclusão agendada. Os donos da empresa receberam um e-mail.');
    });
  }

  desistir(): Promise<void> {
    return this.agir(async () => {
      await this.servico.desistirDaExclusao();
      this.exclusao.set(null);
      this.avisos.sucesso('Exclusão cancelada. A empresa continua.');
    });
  }
}
