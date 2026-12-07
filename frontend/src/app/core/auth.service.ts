import { Injectable, signal, computed } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, finalize, firstValueFrom, map, shareReplay, tap } from 'rxjs';

export interface Usuario {
  id: number;
  nome: string;
  email: string;
  admin?: boolean;
}

export type Papel = 'dono' | 'encarregado' | 'cliente';

/** Empresa ativa do token. null = token sem tenant (usuário ainda sem empresa). */
export interface Contexto {
  empresa_id: string;
  empresa_nome: string;
  papel: Papel;
}

export interface Token {
  access_token: string;
  token_type: string;
  user?: Usuario;
  contexto?: Contexto | null;
}

export interface Vinculo {
  empresa_id: string;
  empresa_nome: string;
  tipo_pessoa: 'PF' | 'PJ';
  papel: 'dono' | 'encarregado' | 'cliente';
  ativa: boolean;
}

export interface NovaEmpresa {
  nome: string;
  tipo_pessoa: 'PF' | 'PJ';
  documento: string | null;
}

export interface Cadastro {
  nome: string;
  email: string;
  senha: string;
  empresa_nome: string;
  tipo_pessoa: 'PF' | 'PJ';
  documento: string | null;
  /** Opt-in de e-mails de marketing (LGPD): a caixa da tela nasce desmarcada. */
  aceita_marketing: boolean;
  /** Aceite dos termos de uso e da política de privacidade: obrigatório (ADR 019) */
  aceita_termos: boolean;
}

export interface ForgotPasswordResponse {
  message: string;
}

export interface ResetPasswordResponse {
  message: string;
}

export interface ValidateTokenResponse {
  valid: boolean;
  email?: string;
  message?: string;
}

/** Chaves que o front antigo guardava no localStorage (ADR 005); apagadas ao abrir o app. */
const CHAVES_ANTIGAS = ['nivelo_token', 'nivelo_user', 'nivelo_contexto'];

/**
 * Sessão (ADR 018): o access token (15 min), o usuário e o contexto ficam só em memória. O refresh
 * mora num cookie HttpOnly que o JavaScript não lê; `restaurarSessao` (ao abrir o app) e `renovar`
 * (num 401) trocam esse cookie por um access token novo.
 */
@Injectable({ providedIn: 'root' })
export class AuthService {
  private _token = signal<string | null>(null);
  private _user = signal<Usuario | null>(null);
  private _contexto = signal<Contexto | null>(null);
  /** Refresh em andamento: quem cair num 401 ao mesmo tempo espera o mesmo, e não abre outro. */
  private renovando: Observable<string> | null = null;

  readonly token = this._token.asReadonly();
  readonly user = this._user.asReadonly();
  readonly isLoggedIn = computed(() => !!this._token());
  /** Empresa ativa do token. null = token sem tenant (só cria empresa e lista vínculos). */
  readonly contexto = this._contexto.asReadonly();
  readonly papel = computed(() => this._contexto()?.papel ?? null);
  /** Só conforto de tela: quem decide é a API (403). */
  readonly isAdmin = computed(() => !!this._user()?.admin);
  readonly semEmpresa = computed(() => this.isLoggedIn() && !this.isAdmin() && !this._contexto());
  readonly usuarioId = computed(() => this._user()?.id ?? null);
  /** Só conforto de tela: esconde o que o papel não pode fazer (a API confere de novo). */
  readonly ehDono = computed(() => this.papel() === 'dono');
  readonly escreveDiario = computed(() => this.papel() === 'dono' || this.papel() === 'encarregado');
  readonly ehCliente = computed(() => this.papel() === 'cliente');

  constructor(private http: HttpClient) {
    try {
      CHAVES_ANTIGAS.forEach((chave) => localStorage.removeItem(chave));
    } catch {
      // Sem localStorage (modo privado restrito): não há o que limpar
    }
  }

  /** Ao abrir o app: tenta recuperar a sessão pelo cookie. Nunca falha (sem sessão = deslogado). */
  async restaurarSessao(): Promise<void> {
    try {
      await firstValueFrom(this.renovar());
    } catch {
      this.limparSessao();
    }
  }

  /**
   * Troca o refresh do cookie por um access token novo. Um por vez: chamadas simultâneas recebem
   * o mesmo resultado (o refresh é de uso único; dois em paralelo derrubariam a família).
   */
  renovar(): Observable<string> {
    if (!this.renovando) {
      this.renovando = this.http.post<Token>('/api/auth/refresh', {}).pipe(
        tap((res) => this.guardarSessao(res)),
        map((res) => res.access_token),
        finalize(() => (this.renovando = null)),
        shareReplay(1),
      );
    }
    return this.renovando;
  }

  /** Cria a empresa, o usuário e o vínculo de dono. O papel nunca é enviado: é sempre dono. */
  cadastrar(dados: Cadastro): Observable<unknown> {
    return this.http.post('/api/auth/cadastro', dados);
  }

  login(email: string, senha: string): Observable<Token> {
    const body = new HttpParams()
      .set('username', email.trim())
      .set('password', senha);

    return this.http
      .post<Token>('/api/auth/login', body.toString(), {
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      })
      .pipe(tap((res) => this.guardarSessao(res)));
  }

  /** Empresas em que o usuário tem vínculo ativo. */
  vinculos(): Observable<Vinculo[]> {
    return this.http.get<Vinculo[]>('/api/auth/vinculos');
  }

  /** Cria uma empresa com o usuário como dono; o token devolvido já vem com ela ativa. */
  criarEmpresa(dados: NovaEmpresa): Observable<Token> {
    return this.http.post<Token>('/api/auth/empresas', dados).pipe(tap((res) => this.guardarSessao(res)));
  }

  /** Troca a empresa ativa (a API confere o vínculo e emite um token novo). */
  trocarEmpresa(empresaId: string): Observable<Token> {
    return this.http
      .post<Token>('/api/auth/empresa-ativa', { empresa_id: empresaId })
      .pipe(tap((res) => this.guardarSessao(res)));
  }

  private guardarSessao(res: Token): void {
    this._token.set(res.access_token);
    this._contexto.set(res.contexto ?? null);
    if (res.user) this._user.set(res.user);
  }

  esqueciSenha(email: string): Observable<ForgotPasswordResponse> {
    return this.http.post<ForgotPasswordResponse>('/api/auth/forgot-password', {
      email: email.trim(),
    });
  }

  validarTokenReset(token: string): Observable<ValidateTokenResponse> {
    return this.http.get<ValidateTokenResponse>(`/api/auth/validate-reset-token/${encodeURIComponent(token)}`);
  }

  redefinirSenha(token: string, novaSenha: string): Observable<ResetPasswordResponse> {
    return this.http.post<ResetPasswordResponse>('/api/auth/reset-password', {
      token,
      nova_senha: novaSenha,
    });
  }

  /** Revoga a sessão no servidor (o cookie do refresh cai) e limpa a local, mesmo que o aviso falhe. */
  logout(): void {
    const token = this._token();
    if (token) {
      this.http
        .post<void>('/api/auth/logout', {}, { headers: { Authorization: `Bearer ${token}` } })
        .subscribe({ error: () => {} });
    }
    this.limparSessao();
  }

  /** Limpa somente o estado local (usado quando o servidor já rejeitou a sessão). */
  limparSessao(): void {
    this._token.set(null);
    this._user.set(null);
    this._contexto.set(null);
  }
}
