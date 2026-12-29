"""
Envío de correos de la app (códigos de confirmación) por SMTP. Solo biblioteca estándar.

Se configura con variables de entorno o con un archivo `cepremix.env` junto a este módulo
(no va al repo). La forma fácil: `python scripts/configurar_correo.py`.

Para no caer en spam, el remitente debe ser la misma cuenta que se autentica (Gmail firma sus
propios correos) o un dominio con SPF, DKIM y DMARC publicados en su DNS.
"""
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

ENV_FILE = os.getenv("CEPREMIX_ENV_FILE") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "cepremix.env"
)


def load_env(path: str = ENV_FILE) -> None:
    """Carga CLAVE=valor sin pisar lo que ya esté en el entorno."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env()


def _config() -> dict:
    env = os.environ.get
    user = env("SMTP_USER", "").strip()
    return {
        "host": env("SMTP_HOST", "").strip(),
        "port": int(env("SMTP_PORT", "") or 587),
        "user": user,
        # Google muestra la contraseña de aplicación en grupos separados por espacios
        "password": env("SMTP_PASSWORD", "").replace(" ", ""),
        "sender": env("MAIL_FROM", "").strip() or user,
        "name": env("MAIL_FROM_NAME", "").strip() or "CEPREMIX",
    }


def enabled() -> bool:
    cfg = _config()
    return bool(cfg["host"] and cfg["sender"])


def _send(to: str, subject: str, text: str, html: str) -> None:
    cfg = _config()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((cfg["name"], cfg["sender"]))
    msg["To"] = to
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=cfg["sender"].rsplit("@", 1)[-1])
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    tls = ssl.create_default_context()
    if cfg["port"] == 465:
        server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=15, context=tls)
    else:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=15)
    with server:
        # Fuera de esta máquina, nunca mandar la contraseña sin cifrar
        if cfg["port"] != 465 and cfg["host"] not in ("127.0.0.1", "localhost"):
            server.starttls(context=tls)
        if cfg["user"] and cfg["password"]:
            server.login(cfg["user"], cfg["password"])
        server.send_message(msg)


def send_code(to: str, code: str, minutes: int) -> None:
    """Código de confirmación. Lanza OSError/smtplib.SMTPException si no se pudo enviar.

    No incluye el nombre que escribió la persona: cualquiera podría usar el formulario para
    mandar texto suyo a correos ajenos. Sin imágenes ni enlaces, que restan puntos en los filtros.
    """
    text = (
        f"Tu código de confirmación de CEPREMIX es: {code}\n\n"
        f"Escríbelo en la app para terminar de crear tu cuenta. Vale durante {minutes} minutos.\n\n"
        "Si no intentaste crear una cuenta, ignora este mensaje: no se creará nada.\n"
    )
    html = f"""<!DOCTYPE html>
<html lang="es"><body style="margin:0;padding:24px 12px;background:#f3f5f4;font-family:Arial,Helvetica,sans-serif;color:#17211c">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:460px;background:#ffffff;border-radius:16px">
<tr><td style="padding:32px 28px">
<p style="margin:0 0 20px;font-size:14px;font-weight:bold;letter-spacing:1px;color:#0b7a45">CEPREMIX</p>
<h1 style="margin:0 0 10px;font-size:22px">Confirma tu correo</h1>
<p style="margin:0 0 22px;font-size:15px;line-height:1.5">Escribe este código en la app para terminar de crear tu cuenta:</p>
<p style="margin:0 0 22px;padding:16px;background:#eef7f1;border-radius:12px;text-align:center;font-size:32px;font-weight:bold;letter-spacing:8px">{code}</p>
<p style="margin:0 0 8px;font-size:13px;line-height:1.5;color:#52605a">Vale durante {minutes} minutos.</p>
<p style="margin:0;font-size:13px;line-height:1.5;color:#52605a">Si no intentaste crear una cuenta, ignora este mensaje: no se creará nada.</p>
</td></tr></table></td></tr></table></body></html>"""
    _send(to, f"{code} es tu código de CEPREMIX", text, html)
