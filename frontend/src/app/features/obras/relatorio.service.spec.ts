import { HttpErrorResponse, HttpHeaders } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { Api } from '../../api/api';
import { paraErroDaApi } from '../../core/http/erro-da-api';
import { RelatorioService, diasNoPeriodo } from './relatorio.service';

function servico(invoke$Response: () => Promise<unknown>): RelatorioService {
  TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: { invoke$Response } }] });
  return TestBed.inject(RelatorioService);
}

describe('diasNoPeriodo', () => {
  it('conta os dois extremos', () => {
    expect(diasNoPeriodo('2026-12-01', '2026-12-31')).toBe(31);
    expect(diasNoPeriodo('2026-12-01', '2026-12-01')).toBe(1);
    expect(diasNoPeriodo('2026-12-02', '2026-12-01')).toBe(0);
  });

  it('atravessa o horário de verão e a virada do ano sem errar', () => {
    expect(diasNoPeriodo('2026-12-15', '2027-01-14')).toBe(31);
  });
});

describe('RelatorioService', () => {
  it('devolve o PDF com o nome do Content-Disposition', async () => {
    const pdf = new Blob(['%PDF'], { type: 'application/pdf' });
    const headers = new HttpHeaders({ 'content-disposition': 'attachment; filename="rdo-casa-2026-12-01-a-2026-12-31.pdf"' });
    const s = servico(() => Promise.resolve({ body: pdf, headers }));

    const baixado = await s.baixar('obra', '2026-12-01', '2026-12-31');

    expect(baixado.nome).toBe('rdo-casa-2026-12-01-a-2026-12-31.pdf');
    expect(baixado.blob).toBe(pdf);
  });

  it('o Problem Details que chega como Blob vira o erro de sempre', async () => {
    const corpo = { type: 'https://nivelo/erros/periodo-do-relatorio-invalido', detail: 'O relatório cobre no máximo 31 dias.' };
    const erro = new HttpErrorResponse({ status: 422, error: new Blob([JSON.stringify(corpo)], { type: 'application/problem+json' }) });
    const s = servico(() => Promise.reject(erro));

    const e = await s.baixar('obra', '2026-11-01', '2026-12-31').catch((x) => paraErroDaApi(x));

    expect(e).toMatchObject({ status: 422, codigo: 'periodo-do-relatorio-invalido', mensagem: 'O relatório cobre no máximo 31 dias.' });
  });
});
