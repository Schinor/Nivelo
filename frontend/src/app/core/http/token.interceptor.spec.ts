import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthService } from '../auth.service';
import { tokenInterceptor } from './token.interceptor';

const TOKEN_NOVO = { access_token: 'novo', token_type: 'bearer', user: { id: 7, nome: 'Ana', email: 'a@x.com' }, contexto: null };

describe('tokenInterceptor (ADR 018)', () => {
  let http: HttpClient;
  let servidor: HttpTestingController;
  let auth: AuthService;
  const navegar = vi.fn();

  beforeEach(() => {
    navegar.mockReset();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([tokenInterceptor])),
        provideHttpClientTesting(),
        { provide: Router, useValue: { navigate: navegar, url: '/obras' } },
      ],
    });
    http = TestBed.inject(HttpClient);
    servidor = TestBed.inject(HttpTestingController);
    auth = TestBed.inject(AuthService);
  });

  it('não guarda nada no localStorage: o token fica só em memória', async () => {
    const restaurar = auth.restaurarSessao();
    servidor.expectOne('/api/auth/refresh').flush(TOKEN_NOVO);
    await restaurar;
    expect(auth.token()).toBe('novo');
    expect(localStorage.getItem('nivelo_token')).toBeNull();
  });

  it('num 401, faz um refresh só para várias requisições e repete cada uma com o token novo', async () => {
    const a = firstValueFrom(http.get('/api/obras'));
    const b = firstValueFrom(http.get('/api/diarios'));
    servidor.expectOne('/api/obras').flush(null, { status: 401, statusText: 'Unauthorized' });
    servidor.expectOne('/api/diarios').flush(null, { status: 401, statusText: 'Unauthorized' });

    const refreshes = servidor.match('/api/auth/refresh');
    expect(refreshes.length).toBe(1);
    refreshes[0].flush(TOKEN_NOVO);

    const obras = servidor.expectOne('/api/obras');
    const diarios = servidor.expectOne('/api/diarios');
    expect(obras.request.headers.get('Authorization')).toBe('Bearer novo');
    obras.flush([]);
    diarios.flush([]);
    await expect(a).resolves.toEqual([]);
    await expect(b).resolves.toEqual([]);
    expect(navegar).not.toHaveBeenCalled();
  });

  it('refresh recusado limpa a sessão e manda para o login', async () => {
    const pedido = firstValueFrom(http.get('/api/obras'));
    servidor.expectOne('/api/obras').flush(null, { status: 401, statusText: 'Unauthorized' });
    servidor.expectOne('/api/auth/refresh').flush(null, { status: 401, statusText: 'Unauthorized' });

    await expect(pedido).rejects.toBeTruthy();
    expect(auth.token()).toBeNull();
    expect(navegar).toHaveBeenCalledTimes(1);
    expect(navegar).toHaveBeenCalledWith(['/login'], { queryParams: { voltar: '/obras' } });
  });

  it('repete só uma vez: 401 de novo com o token novo vai para o login', async () => {
    const pedido = firstValueFrom(http.get('/api/obras'));
    servidor.expectOne('/api/obras').flush(null, { status: 401, statusText: 'Unauthorized' });
    servidor.expectOne('/api/auth/refresh').flush(TOKEN_NOVO);
    servidor.expectOne('/api/obras').flush(null, { status: 401, statusText: 'Unauthorized' });

    await expect(pedido).rejects.toBeTruthy();
    servidor.expectNone('/api/auth/refresh');
    expect(navegar).toHaveBeenCalledTimes(1);
  });

  it('401 do login é resposta, não sessão vencida: não tenta o refresh', async () => {
    const pedido = firstValueFrom(http.post('/api/auth/login', 'x'));
    servidor.expectOne('/api/auth/login').flush(null, { status: 401, statusText: 'Unauthorized' });
    await expect(pedido).rejects.toBeTruthy();
    servidor.expectNone('/api/auth/refresh');
    expect(navegar).not.toHaveBeenCalled();
  });
});
