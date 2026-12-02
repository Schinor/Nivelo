import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Api } from '../../api/api';
import { apagarLogo } from '../../api/fn/relatorio/apagar-logo';
import { enviarLogo } from '../../api/fn/relatorio/enviar-logo';
import { verLogo } from '../../api/fn/relatorio/ver-logo';

/** O logo da empresa no relatório em PDF (só o dono; enviar exige o Construtora). */
@Injectable({ providedIn: 'root' })
export class LogoService {
  private api = inject(Api);

  /** A URL de leitura do logo, ou null se a empresa ainda não enviou um. */
  async url(): Promise<string | null> {
    try {
      return (await this.api.invoke(verLogo, {})).url;
    } catch (e) {
      if (e instanceof HttpErrorResponse && e.status === 404) return null;
      throw e;
    }
  }

  async enviar(arquivo: File): Promise<string> {
    return (await this.api.invoke(enviarLogo, { body: { arquivo } })).url;
  }

  apagar(): Promise<void> {
    return this.api.invoke(apagarLogo, {});
  }
}
