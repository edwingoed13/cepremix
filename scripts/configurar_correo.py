"""Configura el Gmail que envía los códigos de CEPREMIX y manda un correo de prueba.

Uso:  env\\Scripts\\python.exe scripts\\configurar_correo.py
La contraseña de aplicación (no la normal) se crea en https://myaccount.google.com/apppasswords
y se guarda solo en cepremix.env, que no se sube al repo.
"""
import getpass
import os
import smtplib
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import mailer


def save(values: dict) -> None:
    lines = []
    if os.path.exists(mailer.ENV_FILE):
        with open(mailer.ENV_FILE, encoding="utf-8-sig") as f:
            lines = [l for l in f.read().splitlines() if l.partition("=")[0].strip() not in values]
    lines += [f"{k}={v}" for k, v in values.items()]
    with open(mailer.ENV_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(mailer.ENV_FILE, 0o600)  # solo para el dueño


def main() -> int:
    user = input("Correo de Gmail que enviará los códigos: ").strip().lower()
    password = getpass.getpass("Contraseña de aplicación (16 letras, no se ve al escribir): ").replace(" ", "")
    if "@" not in user or len(password) != 16:
        print("Revisa los datos: hace falta el correo completo y la contraseña de aplicación de 16 letras.")
        return 1
    values = {
        "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_USER": user,
        "SMTP_PASSWORD": password, "MAIL_FROM": user, "MAIL_FROM_NAME": "CEPREMIX",
    }
    os.environ.update(values)
    to = input(f"¿A qué correo mando la prueba? [{user}]: ").strip() or user
    try:
        mailer.send_code(to, "123456", 15)
    except smtplib.SMTPAuthenticationError:
        print("Gmail rechazó los datos. Usa una contraseña de aplicación, con la verificación en dos pasos activada.")
        return 1
    except (OSError, smtplib.SMTPException) as e:
        print(f"No se pudo enviar: {type(e).__name__}: {e}")
        return 1
    save(values)
    print(f"Enviado y guardado en {mailer.ENV_FILE}. Reinicia el servidor de CEPREMIX para activarlo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
