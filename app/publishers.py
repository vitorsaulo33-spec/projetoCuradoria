import os
import re
import requests
from typing import Optional


def _get_env() -> dict:
    """Lê as variáveis de ambiente no momento da chamada (garante que .env já foi carregado)."""
    return {
        "TELEGRAM_BOT_TOKEN": os.getenv("TELEGRAM_BOT_TOKEN", ""),
        "TELEGRAM_CHAT_ID": os.getenv("TELEGRAM_CHAT_ID", ""),
    }


def _wa_to_html(text: str) -> str:
    """
    Converte marcação estilo WhatsApp para HTML simples:
    *negrito* -> <b>negrito</b>
    ~riscado~ -> <s>riscado</s>

    NÃO faz escape de caracteres, porque nosso texto é simples
    (não tem < > & nem tags HTML).
    """
    if not text:
        return ""

    # *...* -> <b>...</b>
    text = re.sub(r"\*(.+?)\*", r"<b>\1</b>", text)

    # ~...~ -> <s>...</s>
    text = re.sub(r"~(.+?)~", r"<s>\1</s>", text)

    return text


def publish_telegram(
    texto: str,
    image_url: str | None = None,
    chat_id: Optional[str] = None,
) -> dict:
    """
    Envia mensagem ou foto para o Telegram.

    - Se chat_id for informado, usa esse ID.
    - Caso contrário, usa TELEGRAM_CHAT_ID do .env.

    Isso permite direcionar por categoria (cada categoria pode ter um chat_id
    próprio a partir do banco de dados).
    """
    env = _get_env()
    token = env["TELEGRAM_BOT_TOKEN"]
    default_chat_id = env["TELEGRAM_CHAT_ID"]

    final_chat_id = (chat_id or "").strip() or default_chat_id

    if not token or not final_chat_id:
        return {
            "ok": False,
            "error": "Configure TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID no .env ou informe chat_id da categoria.",
        }

    base = f"https://api.telegram.org/bot{token}"

    # Converte o texto estilo WhatsApp em HTML para o Telegram
    texto_html = _wa_to_html(texto)

    try:
        if image_url:
            r = requests.post(
                f"{base}/sendPhoto",
                data={
                    "chat_id": final_chat_id,
                    "photo": image_url,
                    "caption": texto_html,
                    "parse_mode": "HTML",
                },
                timeout=25,
            )
        else:
            r = requests.post(
                f"{base}/sendMessage",
                data={
                    "chat_id": final_chat_id,
                    "text": texto_html,
                    "parse_mode": "HTML",
                },
                timeout=25,
            )
        return r.json()
    except Exception as e:
        return {"ok": False, "error": str(e)}


def publish_facebook(texto: str, image_url: str | None = None) -> dict:
    # TODO: integrar com Graph API
    return {"ok": False, "info": "Stub Facebook (implementar Graph API)"}


def publish_instagram(texto: str, image_url: str | None = None) -> dict:
    # TODO: integrar com IG Content Publishing API
    return {"ok": False, "info": "Stub Instagram (implementar IG Publishing)"}


def send_whatsapp(texto: str) -> dict:
    # TODO: integrar com WhatsApp Cloud API (se desejar)
    return {"ok": False, "info": "Stub WhatsApp (implementar Cloud API)"}
