"""Envio de e-mail do auth-service.

Uma porta (`EnvioDeEmail`) com um único adaptador SMTP (`EnvioPorSmtp`), configurado só por
variáveis: Mailpit no dev e no CI, relay do Brevo em produção (docs/adr/014). As funções
`send_*` montam a mensagem a partir dos templates em `app/templates/email/` (HTML e texto puro,
no repositório, para serem testáveis no Mailpit) e não sabem qual servidor está do outro lado.

Falha de envio (SMTP fora, recusa, cota estourada ou SMTP não configurado) nunca derruba a
requisição: vira um log estruturado e o evento `email.falhou`, e a função devolve False.
"""

import html
import json
import logging
import smtplib
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from string import Template
from typing import Protocol

from app.core.config import settings
from app.core.eventos import registrar_evento

logger = logging.getLogger("auth-service.email")

PASTA_DOS_TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "email"


class EmailNotConfiguredError(RuntimeError):
    """SMTP não configurado (`SMTP_HOST` vazio): o e-mail não pode ser enviado."""


@dataclass(frozen=True)
class Mensagem:
    para: str
    assunto: str
    texto: str
    html: str


class EnvioDeEmail(Protocol):
    def enviar(self, mensagem: Mensagem) -> None: ...


def _limpo(valor: object) -> str:
    """Tira espaços e aspas que às vezes sobram ao colar o valor numa variável."""
    return str(valor or "").strip(" \"'")


class EnvioPorSmtp:
    """Adaptador SMTP. STARTTLS e login são opcionais: o Mailpit não usa nenhum dos dois."""

    def __init__(
        self,
        host: str,
        porta: int,
        usuario: str,
        senha: str,
        starttls: bool,
        remetente: str,
        nome_do_remetente: str,
        responder_para: str = "",
        timeout: float = 10,
    ) -> None:
        self.host = host
        self.porta = porta
        self.usuario = usuario
        self.senha = senha
        self.starttls = starttls
        self.remetente = remetente
        self.nome_do_remetente = nome_do_remetente
        self.responder_para = responder_para
        self.timeout = timeout

    def enviar(self, mensagem: Mensagem) -> None:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = mensagem.assunto
        msg["From"] = f"{self.nome_do_remetente} <{self.remetente}>"
        msg["To"] = mensagem.para
        if self.responder_para:
            msg["Reply-To"] = self.responder_para
        msg.attach(MIMEText(mensagem.texto, "plain", "utf-8"))
        msg.attach(MIMEText(mensagem.html, "html", "utf-8"))
        with smtplib.SMTP(self.host, self.porta, timeout=self.timeout) as server:
            if self.starttls:
                server.starttls()
            if self.usuario:
                server.login(self.usuario, self.senha)
            server.sendmail(self.remetente, [mensagem.para], msg.as_string())


def envio_de_email() -> EnvioDeEmail | None:
    """O adaptador configurado pelas variáveis, ou None se `SMTP_HOST` estiver vazio."""
    host = _limpo(settings.SMTP_HOST)
    if not host:
        return None
    try:
        porta = int(_limpo(settings.SMTP_PORT))
    except ValueError:
        porta = 587
    return EnvioPorSmtp(
        host=host,
        porta=porta,
        usuario=_limpo(settings.SMTP_USERNAME),
        senha=_limpo(settings.SMTP_PASSWORD),
        starttls=settings.SMTP_STARTTLS,
        remetente=_limpo(settings.EMAIL_FROM) or "nao-responda@nivelo.app",
        nome_do_remetente=_limpo(settings.EMAIL_FROM_NAME) or "Nivelo",
        responder_para=_limpo(settings.EMAIL_REPLY_TO),
    )


def renderizar(template: str, assunto: str, **valores: object) -> tuple[str, str]:
    """(texto, html) do template. Os valores entram escapados no HTML e crus no texto."""
    seguros = {chave: html.escape(str(valor)) for chave, valor in valores.items()}
    crus = {chave: str(valor) for chave, valor in valores.items()}
    conteudo = Template((PASTA_DOS_TEMPLATES / f"{template}.html").read_text(encoding="utf-8")).substitute(seguros)
    pagina = Template((PASTA_DOS_TEMPLATES / "base.html").read_text(encoding="utf-8")).substitute(
        titulo=html.escape(assunto), conteudo=conteudo
    )
    texto = Template((PASTA_DOS_TEMPLATES / f"{template}.txt").read_text(encoding="utf-8")).substitute(crus)
    return texto + "\n-- \nNivelo, diário de obra\n", pagina


def _registrar_falha(tipo: str, motivo: str, usuario_id: int | None, empresa_id: str | None) -> None:
    """Log estruturado (uma linha JSON) e evento `email.falhou`, sem o e-mail do destinatário."""
    dados = {
        "evento": "email.falhou",
        "tipo": tipo,
        "motivo": motivo,
        "usuario_id": usuario_id,
        "empresa_id": empresa_id,
    }
    logger.error(json.dumps(dados, ensure_ascii=False))
    registrar_evento(
        "email.falhou",
        recurso="email",
        detalhes=json.dumps({"tipo": tipo, "motivo": motivo}, ensure_ascii=False),
        usuario_id=usuario_id,
        empresa_id=empresa_id,
    )


def _enviar_email(
    to_email: str,
    subject: str,
    texto: str,
    html_content: str,
    link_para_log: str,
    tipo: str = "transacional",
    usuario_id: int | None = None,
    empresa_id: str | None = None,
) -> bool:
    """Envia pela porta. Devolve False (e registra a falha) em vez de levantar erro.

    Sem SMTP no modo dev (`EMAIL_LOG_LINK_WITHOUT_SMTP`), registra o link no log e devolve True.
    """
    envio = envio_de_email()
    if envio is None:
        if settings.EMAIL_LOG_LINK_WITHOUT_SMTP:
            logger.warning("SMTP não configurado; link (modo dev): %s", link_para_log)
            return True
        _registrar_falha(tipo, EmailNotConfiguredError.__name__, usuario_id, empresa_id)
        return False
    try:
        envio.enviar(Mensagem(para=to_email, assunto=subject, texto=texto, html=html_content))
    except Exception as erro:
        _registrar_falha(tipo, f"{type(erro).__name__}: {erro}"[:300], usuario_id, empresa_id)
        return False
    logger.info("E-mail '%s' (%s) enviado via %s", subject, tipo, settings.SMTP_HOST)
    return True


def _url_publica() -> str:
    return (settings.APP_BASE_URL or settings.CATALOGO_URL or "http://localhost:8000").strip(" \"'").rstrip("/")


def send_password_reset_email(
    to_email: str, token: str, user_name: str = "Usuário", usuario_id: int | None = None
) -> bool:
    """Link de redefinição de senha. O link aponta para a URL pública da aplicação, e o
    auth-service continua isolado na rede interna."""
    link = f"{_url_publica()}/reset-password?token={token}"
    assunto = "Redefinição de senha — Nivelo"
    texto, pagina = renderizar(
        "redefinicao_de_senha", assunto, nome=user_name, link=link, minutos=settings.RESET_TOKEN_EXPIRE_MINUTES
    )
    return _enviar_email(to_email, assunto, texto, pagina, link, "redefinicao_de_senha", usuario_id)


PAPEL_NO_CONVITE = {"encarregado": "encarregado", "cliente": "cliente da obra"}


def send_convite_email(
    to_email: str, token: str, empresa_nome: str, papel: str, convidado_por: str, empresa_id: str | None = None
) -> bool:
    """Convite para entrar numa empresa. O link leva o token em claro; o banco guarda só o hash."""
    link = f"{_url_publica()}/convite?token={token}"
    assunto = f"Convite de {empresa_nome} no Nivelo"
    texto, pagina = renderizar(
        "convite",
        assunto,
        quem=convidado_por,
        empresa=empresa_nome,
        como=PAPEL_NO_CONVITE.get(papel, papel),
        horas=settings.CONVITE_VALIDADE_HORAS,
        link=link,
    )
    return _enviar_email(to_email, assunto, texto, pagina, link, "convite", empresa_id=empresa_id)


def send_aviso_de_inadimplencia_email(to_email: str, empresa_nome: str, empresa_id: str | None = None) -> bool:
    """O pagamento falhou: a empresa está com os limites do Free até regularizar."""
    link = f"{_url_publica()}/assinatura"
    assunto = f"Pagamento não aprovado — {empresa_nome}"
    texto, pagina = renderizar("pagamento_falhou", assunto, empresa=empresa_nome, link=link)
    return _enviar_email(to_email, assunto, texto, pagina, link, "pagamento_falhou", empresa_id=empresa_id)


def send_boas_vindas_email(
    to_email: str, nome: str, empresa_nome: str, usuario_id: int | None = None, empresa_id: str | None = None
) -> bool:
    """Boas-vindas a quem acabou de criar a conta e a empresa."""
    link = _url_publica()
    assunto = "Boas-vindas ao Nivelo"
    texto, pagina = renderizar("boas_vindas", assunto, nome=nome, empresa=empresa_nome, link=link)
    return _enviar_email(to_email, assunto, texto, pagina, link, "boas_vindas", usuario_id, empresa_id)


def send_exportacao_pronta_email(
    to_email: str,
    nome: str,
    empresa_nome: str,
    horas: int,
    usuario_id: int | None = None,
    empresa_id: str | None = None,
) -> bool:
    """A exportação dos dados da empresa está pronta. O link leva à tela de Assinatura, nunca ao
    arquivo: o download exige entrar como dono (ADR 019)."""
    link = f"{_url_publica()}/assinatura"
    assunto = f"Exportação dos dados pronta — {empresa_nome}"
    texto, pagina = renderizar("exportacao_pronta", assunto, nome=nome, empresa=empresa_nome, horas=horas, link=link)
    return _enviar_email(to_email, assunto, texto, pagina, link, "exportacao_pronta", usuario_id, empresa_id)


def send_exclusao_agendada_email(
    to_email: str, empresa_nome: str, data: str, usuario_id: int | None = None, empresa_id: str | None = None
) -> bool:
    """A exclusão da empresa foi pedida e acontece na data; até lá dá para desistir."""
    link = f"{_url_publica()}/assinatura"
    assunto = f"Exclusão agendada — {empresa_nome}"
    texto, pagina = renderizar("exclusao_agendada", assunto, empresa=empresa_nome, data=data, link=link)
    return _enviar_email(to_email, assunto, texto, pagina, link, "exclusao_agendada", usuario_id, empresa_id)
