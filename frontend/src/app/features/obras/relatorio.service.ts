import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Api } from '../../api/api';
import { gerarRelatorio } from '../../api/fn/relatorio/gerar-relatorio';

export const DIAS_NO_RELATORIO_MAXIMO = 31;

export interface PdfBaixado {
  blob: Blob;
  nome: string;
}

function lerTexto(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const leitor = new FileReader();
    leitor.onload = () => resolve(String(leitor.result));
    leitor.onerror = () => reject(leitor.error);
    leitor.readAsText(blob);
  });
}

/** O corpo de um erro de uma rota que responde Blob também chega como Blob: volta a ser JSON. */
async function comCorpoEmJson(e: unknown): Promise<unknown> {
  if (!(e instanceof HttpErrorResponse) || !(e.error instanceof Blob)) return e;
  try {
    const corpo = JSON.parse(await lerTexto(e.error));
    return new HttpErrorResponse({ error: corpo, status: e.status, statusText: e.statusText, url: e.url ?? undefined, headers: e.headers });
  } catch {
    return e;
  }
}

/** Dias do período com os dois extremos incluídos (datas AAAA-MM-DD). */
export function diasNoPeriodo(de: string, ate: string): number {
  const ms = Date.parse(`${ate}T00:00:00Z`) - Date.parse(`${de}T00:00:00Z`);
  return Math.round(ms / 86_400_000) + 1;
}

/** O RDO em PDF da obra, pelo cliente gerado do OpenAPI. A empresa vem do token. */
@Injectable({ providedIn: 'root' })
export class RelatorioService {
  private api = inject(Api);

  async baixar(obraId: string, de: string, ate: string): Promise<PdfBaixado> {
    try {
      const resp = await this.api.invoke$Response(gerarRelatorio, { obra_id: obraId, de, ate });
      const nome = /filename="([^"]+)"/.exec(resp.headers.get('content-disposition') ?? '')?.[1] ?? `rdo-${de}-a-${ate}.pdf`;
      return { blob: resp.body as Blob, nome };
    } catch (e) {
      throw await comCorpoEmJson(e);
    }
  }
}
