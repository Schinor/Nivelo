import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface Perfil {
  usuario_id: number;
  nome: string;
  /** URL relativa (/storage/...), pré-assinada e com expiração; null sem foto */
  foto_url: string | null;
}

/** Decisão sobre e-mails de marketing (LGPD), registrada no auth-service. */
export interface Consentimento {
  aceita_marketing: boolean;
  consentimento_em?: string | null;
}

@Injectable({ providedIn: 'root' })
export class PerfilService {
  constructor(private http: HttpClient) {}

  getMeu(): Observable<Perfil> {
    return this.http.get<Perfil>('/api/perfis/me');
  }

  enviarFoto(id: number, arquivo: File): Observable<Perfil> {
    const form = new FormData();
    form.append('foto', arquivo);
    return this.http.put<Perfil>(`/api/perfis/${id}/foto`, form);
  }

  removerFoto(id: number): Observable<void> {
    return this.http.delete<void>(`/api/perfis/${id}/foto`);
  }

  consentimento(): Observable<Consentimento> {
    return this.http.get<Consentimento>('/api/auth/me');
  }

  trocarConsentimento(aceita: boolean): Observable<Consentimento> {
    return this.http.put<Consentimento>('/api/auth/me/consentimento', { aceita_marketing: aceita });
  }
}
