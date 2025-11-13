import os
from dotenv import load_dotenv

# Carrega variáveis de ambiente do .env
load_dotenv()

import traceback
from typing import Optional

from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl

from app.models import init_db, SessionLocal, Offer
from app.publishers import (
    publish_telegram,
    publish_facebook,
    publish_instagram,
    send_whatsapp,
)
from app.pipeline import calc_desconto, curar_com_gemini  # usa OpenAI por dentro

# Inicializa o banco de dados (SQLite)
init_db()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

templates = Jinja2Templates(directory="app/templates")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


class OfertaIn(BaseModel):
    title: str
    priceCurrent: float
    priceOriginal: Optional[float] = None
    permalink: HttpUrl
    thumbnail: Optional[HttpUrl] = None
    coupon: Optional[str] = None
    sellerNote: Optional[str] = None  # Nome da loja / observação de vendedor
    ratingStars: Optional[int] = None  # 1..5
    isFull: Optional[bool] = False     # Envio Full
    platform: Optional[str] = None     # Mercado Livre, Amazon, Magalu, etc.


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/health")
def health():
    return {
        "openai_key_loaded": bool(OPENAI_API_KEY),
        "openai_model": OPENAI_MODEL,
        "telegram_token_loaded": bool(os.getenv("TELEGRAM_BOT_TOKEN")),
        "telegram_chat_loaded": bool(os.getenv("TELEGRAM_CHAT_ID")),
    }


@app.post("/api/curar")
def api_curar(oferta: OfertaIn):
    try:
        price_original = oferta.priceOriginal or oferta.priceCurrent
        discount_pct = calc_desconto(price_original, oferta.priceCurrent)
        affiliate_url = str(oferta.permalink)

        # DTO que vai para o pipeline / IA
        dto = {
            "title": oferta.title.strip(),
            "priceCurrent": oferta.priceCurrent,
            "priceOriginal": price_original,
            "discountPercentage": discount_pct,
            "affiliateUrl": affiliate_url,
            "thumbnail": str(oferta.thumbnail) if oferta.thumbnail else None,
            "coupon": oferta.coupon,
            "sellerNote": oferta.sellerNote,
            "ratingStars": oferta.ratingStars,
            "isFull": oferta.isFull,
            "platform": oferta.platform,
        }

        out = curar_com_gemini(dto)

        # Salva no banco (histórico)
        db = SessionLocal()
        off = Offer(
            title=out.get("titleEnhanced", dto["title"]),
            price_original=price_original,
            price_current=dto["priceCurrent"],
            discount_pct=discount_pct,
            permalink=affiliate_url,
            thumbnail=dto["thumbnail"] or "",
            copy_telegram=out.get("wa_tg", ""),
            copy_instagram=out.get("instagram", ""),
            copy_facebook=out.get("facebook", ""),
            html_card=out.get("html_card", ""),
        )
        db.add(off)
        db.commit()
        db.refresh(off)

        return {
            "id": off.id,
            "source": out.get("source", "unknown"),
            "titleEnhanced": out.get("titleEnhanced", dto["title"]),
            "wa_tg": out.get("wa_tg", ""),
            "instagram": out.get("instagram", ""),
            "facebook": out.get("facebook", ""),
            "html_card": out.get("html_card", ""),
            "calc": {
                "title": dto["title"],
                "priceCurrent": dto["priceCurrent"],
                "priceOriginal": dto["priceOriginal"],
                "discountPercentage": discount_pct,
                "affiliateUrl": affiliate_url,
                "thumbnail": dto["thumbnail"],
                "coupon": dto["coupon"],
                "sellerNote": dto["sellerNote"],
                "ratingStars": dto["ratingStars"],
                "isFull": dto["isFull"],
                "platform": dto["platform"],
            },
        }

    except Exception as e:
        print("=== /api/curar ERROR ===")
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={"detail": f"{type(e).__name__}: {e}"},
        )


@app.post("/api/publicar/telegram", response_class=HTMLResponse)
def api_publicar_telegram(
    id: int = Form(...),
    texto: str = Form(...),
    image_url: Optional[str] = Form(None),
):
    res = publish_telegram(texto, image_url or None)

    if res.get("ok"):
        return HTMLResponse(
            "<h2>✅ Mensagem enviada para o Telegram com sucesso.</h2>"
            "<p>Pode conferir no seu app do Telegram 😉</p>",
            status_code=200,
        )
    else:
        return HTMLResponse(
            f"<h2>❌ Erro ao enviar pro Telegram</h2><pre>{res}</pre>",
            status_code=500,
        )


@app.post("/api/publicar/facebook", response_class=HTMLResponse)
def api_publicar_facebook(
    id: int = Form(...),
    texto: str = Form(...),
    image_url: Optional[str] = Form(None),
):
    res = publish_facebook(texto, image_url or None)
    return HTMLResponse(f"<pre>{res}</pre>")


@app.post("/api/publicar/instagram", response_class=HTMLResponse)
def api_publicar_instagram(
    id: int = Form(...),
    texto: str = Form(...),
    image_url: Optional[str] = Form(None),
):
    res = publish_instagram(texto, image_url or None)
    return HTMLResponse(f"<pre>{res}</pre>")


@app.post("/api/publicar/whatsapp", response_class=HTMLResponse)
def api_publicar_whatsapp(
    id: int = Form(...),
    texto: str = Form(...),
):
    res = send_whatsapp(texto)
    return HTMLResponse(f"<pre>{res}</pre>")
