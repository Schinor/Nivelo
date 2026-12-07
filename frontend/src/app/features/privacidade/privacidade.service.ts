import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Api } from '../../api/api';
import { excluirMinhaConta } from '../../api/fn/auth/excluir-minha-conta';
import { agendarExclusaoDaEmpresa } from '../../api/fn/privacidade/agendar-exclusao-da-empresa';
import { baixarExportacao } from '../../api/fn/privacidade/baixar-exportacao';
import { desistirDaExclusao } from '../../api/fn/privacidade/desistir-da-exclusao';
import { listarExportacoes } from '../../api/fn/privacidade/listar-exportacoes';
import { pedirExportacaoDosDados } from '../../api/fn/privacidade/pedir-exportacao-dos-dados';
import { verExclusao } from '../../api/fn/privacidade/ver-exclusao';
import { ExclusaoOut } from '../../api/models/exclusao-out';
import { ExportacaoOut } from '../../api/models/exportacao-out';

/** LGPD (ADR 019): exportação e exclusão da empresa (só o dono; a API confere) e da conta. */
@Injectable({ providedIn: 'root' })
export class PrivacidadeService {
  private api = inject(Api);

  exportacoes(): Promise<ExportacaoOut[]> {
    return this.api.invoke(listarExportacoes, {});
  }

  pedirExportacao(): Promise<ExportacaoOut> {
    return this.api.invoke(pedirExportacaoDosDados, {});
  }

  /** URL assinada de 10 minutos para o ZIP. */
  async linkDaExportacao(id: string): Promise<string> {
    return (await this.api.invoke(baixarExportacao, { exportacao_id: id })).url;
  }

  /** A exclusão agendada, ou null se não houver. */
  async exclusao(): Promise<ExclusaoOut | null> {
    try {
      return await this.api.invoke(verExclusao, {});
    } catch (e) {
      if (e instanceof HttpErrorResponse && e.status === 404) return null;
      throw e;
    }
  }

  agendarExclusao(nomeDaEmpresa: string): Promise<ExclusaoOut> {
    return this.api.invoke(agendarExclusaoDaEmpresa, { body: { nome_da_empresa: nomeDaEmpresa } });
  }

  desistirDaExclusao(): Promise<void> {
    return this.api.invoke(desistirDaExclusao, {});
  }

  excluirConta(senha: string): Promise<void> {
    return this.api.invoke(excluirMinhaConta, { body: { senha } });
  }
}

/** "2,4 MB": o tamanho do arquivo para a tela. */
export function tamanhoLegivel(bytes: number | null | undefined): string {
  if (!bytes) return '';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
}
