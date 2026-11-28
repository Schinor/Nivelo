import { HttpContextToken, HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from '../auth.service';

/** Rotas em que um 401 é resposta, não token vencido: não tentam renovar nem mandam para o login. */
const SEM_RENOVAR = ['/api/auth/login', '/api/auth/cadastro', '/api/auth/refresh', '/api/auth/logout', '/api/convites/aceitar'];

/** Marca a requisição que já foi repetida depois de um refresh: ela não renova de novo. */
const JA_RENOVOU = new HttpContextToken<boolean>(() => false);

function comToken(req: HttpRequest<unknown>, token: string | null): HttpRequest<unknown> {
  const paraApi = req.url.startsWith('/api/') || req.url.startsWith('api/');
  return token && paraApi ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req;
}

/**
 * Põe o access token nas chamadas à API (não em /storage: lá a autorização é a assinatura da URL).
 *
 * Num 401 (o access token de 15 min venceu), faz **um** refresh por vez pelo cookie: as outras
 * requisições que caírem no 401 ao mesmo tempo esperam o mesmo refresh. Repete a requisição uma
 * vez com o token novo; se o refresh falhar, ou o 401 voltar, limpa a sessão e vai para o login.
 */
export const tokenInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const router = inject(Router);

  const paraOLogin = (erro: unknown) => {
    auth.limparSessao();
    router.navigate(['/login'], { queryParams: { voltar: router.url } });
    return throwError(() => erro);
  };

  return next(comToken(req, auth.token())).pipe(
    catchError((e: unknown) => {
      const venceu = e instanceof HttpErrorResponse && e.status === 401 && !SEM_RENOVAR.some((u) => req.url.includes(u));
      if (!venceu) return throwError(() => e);
      if (req.context.get(JA_RENOVOU)) return paraOLogin(e);
      let renovou = false;
      return auth.renovar().pipe(
        switchMap((token) => {
          renovou = true;
          return next(comToken(req.clone({ context: req.context.set(JA_RENOVOU, true) }), token));
        }),
        catchError((depois: unknown) => {
          // Refresh recusado (sessão acabou) ou 401 de novo com o token novo: login
          const sessaoAcabou = !renovou || (depois instanceof HttpErrorResponse && depois.status === 401);
          return sessaoAcabou ? paraOLogin(renovou ? depois : e) : throwError(() => depois);
        }),
      );
    }),
  );
};
