import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { Api } from '../../api/api';
import { PrivacidadeService, tamanhoLegivel } from './privacidade.service';

function servico(invoke: (fn: unknown, params: unknown) => Promise<unknown>): PrivacidadeService {
  TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: { invoke } }] });
  return TestBed.inject(PrivacidadeService);
}

describe('tamanhoLegivel', () => {
  it('mostra KB abaixo de 1 MB e MB com vírgula acima', () => {
    expect(tamanhoLegivel(300)).toBe('1 KB');
    expect(tamanhoLegivel(512 * 1024)).toBe('512 KB');
    expect(tamanhoLegivel(2.45 * 1024 * 1024)).toBe('2,5 MB');
    expect(tamanhoLegivel(null)).toBe('');
  });
});

describe('PrivacidadeService', () => {
  it('sem exclusão agendada (404) devolve null', async () => {
    const s = servico(() => Promise.reject(new HttpErrorResponse({ status: 404 })));

    expect(await s.exclusao()).toBeNull();
  });

  it('outros erros da exclusão sobem', async () => {
    const s = servico(() => Promise.reject(new HttpErrorResponse({ status: 403 })));

    await expect(s.exclusao()).rejects.toBeInstanceOf(HttpErrorResponse);
  });

  it('agenda mandando o nome digitado e exclui a conta mandando a senha', async () => {
    const chamadas: unknown[] = [];
    const s = servico((_fn, params) => {
      chamadas.push(params);
      return Promise.resolve({ pedida_em: '', agendada_para: '' });
    });

    await s.agendarExclusao('Construtora Horizonte');
    await s.excluirConta('segredo');

    expect(chamadas).toEqual([{ body: { nome_da_empresa: 'Construtora Horizonte' } }, { body: { senha: 'segredo' } }]);
  });
});
