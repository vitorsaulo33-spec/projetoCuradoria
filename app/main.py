import os
from datetime import datetime, timedelta
from typing import Optional

from dotenv import load_dotenv

# Carrega variáveis de ambiente do .env
load_dotenv()

import traceback

from fastapi import FastAPI, Request, Form, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.models import init_db, SessionLocal, Offer, Category
from app.publishers import (
    publish_telegram,
    publish_facebook,
    publish_instagram,
    send_whatsapp,
)
from app.pipeline import calc_desconto, curar_com_gemini  # usa OpenAI por dentro

# Inicializa o banco de dados (cria tabelas se não existirem)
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

scheduler = AsyncIOScheduler()


# ============================================================
# Schemas Pydantic
# ============================================================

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
    category_id: Optional[int] = None  # FK para Category


class ScheduleIn(BaseModel):
    """
    Usado para agendar horário por item.
    - hour: formato "HH:MM" (ex: "09:00")
    - datetime_str: opcional, se quiser enviar uma data/hora exata
      (ex: "2025-11-13 09:00")
    """
    hour: Optional[str] = None
    datetime_str: Optional[str] = None


class CategoryIn(BaseModel):
    name: str
    telegram_chat_id: Optional[str] = None
    description: Optional[str] = None
    is_active: bool = True


# ============================================================
# Funções auxiliares
# ============================================================

def _now() -> datetime:
    # Simples: usa horário do servidor (em produção, o ideal é padronizar em UTC)
    return datetime.now()


def _next_datetime_from_hour(hour_str: str) -> datetime:
    """
    Converte uma hora "HH:MM" em um datetime "próximo horário".
    Regra simples:
      - se hoje HH:MM ainda não passou, agenda para hoje;
      - se já passou, agenda para amanhã nesse mesmo horário.
    """
    now = _now()
    try:
        h, m = map(int, hour_str.split(":"))
    except Exception:
        # fallback: daqui 5 minutos
        return now + timedelta(minutes=5)

    candidate = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if candidate <= now:
        candidate = candidate + timedelta(days=1)
    return candidate


def _resolve_telegram_chat_id_for_offer(offer: Offer) -> Optional[str]:
    """
    Se a oferta tiver categoria com telegram_chat_id, usa esse.
    Caso contrário, devolve None (para cair no padrão do .env via publish_telegram).
    """
    if offer and offer.category and offer.category.telegram_chat_id:
        return offer.category.telegram_chat_id
    return None


# ============================================================
# Rotas principais
# ============================================================

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """
    Página principal:
    - Formulário para curar nova oferta manualmente
    - Listagem das últimas ofertas + botões de agendamento por item
    """
    db = SessionLocal()
    try:
        offers = (
            db.query(Offer)
            .order_by(Offer.id.desc())
            .limit(50)
            .all()
        )
        categories = (
            db.query(Category)
            .filter(Category.is_active == True)
            .order_by(Category.name)
            .all()
        )
    finally:
        db.close()

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "offers": offers,
            "categories": categories,
        },
    )


@app.get("/agendamentos", response_class=HTMLResponse)
def view_agendamentos(
    request: Request,
    start: Optional[str] = Query(None, description="Data inicial no formato YYYY-MM-DD"),
    end: Optional[str] = Query(None, description="Data final no formato YYYY-MM-DD"),
):
    """
    Tela específica de agendamentos, com filtro por data.

    - Se não informar datas, traz agendamentos do dia atual.
    - Usa somente ofertas com scheduled_time preenchido.
    """
    db = SessionLocal()
    try:
        today = _now().date()

        def parse_date(s: Optional[str], default):
            if not s:
                return default
            try:
                return datetime.strptime(s, "%Y-%m-%d").date()
            except ValueError:
                return default

        if not start and not end:
            start_date = today
            end_date = today
        else:
            start_date = parse_date(start, today)
            end_date = parse_date(end, start_date)

        start_dt = datetime.combine(start_date, datetime.min.time())
        end_dt = datetime.combine(end_date, datetime.max.time())

        offers = (
            db.query(Offer)
            .filter(
                Offer.scheduled_time.isnot(None),
                Offer.scheduled_time >= start_dt,
                Offer.scheduled_time <= end_dt,
            )
            .order_by(Offer.scheduled_time.asc())
            .all()
        )
    finally:
        db.close()

    return templates.TemplateResponse(
        "agendamentos.html",
        {
            "request": request,
            "offers": offers,
            "start_date": start_date.strftime("%Y-%m-%d"),
            "end_date": end_date.strftime("%Y-%m-%d"),
        },
    )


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
    """
    Recebe os dados de uma oferta manualmente, passa pelo pipeline de IA
    (curar_com_gemini) e salva no banco, incluindo categoria (se enviada).
    """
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
        try:
            off = Offer(
                title=out.get("titleEnhanced", dto["title"]),
                price_original=price_original,
                price_current=dto["priceCurrent"],
                discount_pct=discount_pct,
                permalink=affiliate_url,
                thumbnail=dto["thumbnail"] or "",
                copy_telegram=out.get("wa_tg", ""),      # aqui é o texto que você usa também como WhatsApp
                copy_instagram=out.get("instagram", ""),
                copy_facebook=out.get("facebook", ""),
                html_card=out.get("html_card", ""),
                category_id=oferta.category_id,
                # Quando criada via form, ainda não está agendada
                scheduled_time=None,
                sent_at=None,
            )
            db.add(off)
            db.commit()
            db.refresh(off)
        finally:
            db.close()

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


# ============================================================
# Rotas de Categoria (simples, via JSON)
# ============================================================

@app.get("/api/categories")
def list_categories():
    db = SessionLocal()
    try:
        cats = (
            db.query(Category)
            .order_by(Category.name)
            .all()
        )
        return [
            {
                "id": c.id,
                "name": c.name,
                "telegram_chat_id": c.telegram_chat_id,
                "description": c.description,
                "is_active": c.is_active,
            }
            for c in cats
        ]
    finally:
        db.close()


@app.post("/api/categories")
def create_category(cat: CategoryIn):
    db = SessionLocal()
    try:
        c = Category(
            name=cat.name,
            telegram_chat_id=(cat.telegram_chat_id or "").strip() or None,
            description=cat.description,
            is_active=cat.is_active,
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return {
            "id": c.id,
            "name": c.name,
            "telegram_chat_id": c.telegram_chat_id,
            "description": c.description,
            "is_active": c.is_active,
        }
    finally:
        db.close()


# ============================================================
# Agendamento por item (Oferta)
# ============================================================

@app.post("/api/ofertas/{offer_id}/agendar")
async def api_agendar_oferta(offer_id: int, payload: ScheduleIn):
    """
    Define/agenda horário de envio para uma oferta específica.

    Regras:
    - Se payload.datetime_str vier preenchido, tenta parsear diretamente.
    - Caso contrário, usa payload.hour (HH:MM) para gerar o "próximo horário"
      (hoje ou amanhã).
    """
    db = SessionLocal()
    try:
        offer = db.query(Offer).get(offer_id)
        if not offer:
            return JSONResponse(
                status_code=404,
                content={"detail": "Oferta não encontrada."},
            )

        scheduled_time: Optional[datetime] = None

        if payload.datetime_str:
            try:
                # formato simples "YYYY-MM-DD HH:MM"
                scheduled_time = datetime.strptime(payload.datetime_str, "%Y-%m-%d %H:%M")
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "datetime_str inválido. Use formato 'YYYY-MM-DD HH:MM'."},
                )
        elif payload.hour:
            scheduled_time = _next_datetime_from_hour(payload.hour)
        else:
            return JSONResponse(
                status_code=400,
                content={"detail": "Informe pelo menos 'hour' ou 'datetime_str'."},
            )

        offer.scheduled_time = scheduled_time
        # sempre que re-agenda, zera o "sent_at" para poder enviar de novo
        offer.sent_at = None

        db.add(offer)
        db.commit()
        db.refresh(offer)

        human = offer.scheduled_time.strftime("%d/%m %H:%M") if offer.scheduled_time else None

        return {
            "ok": True,
            "offer_id": offer.id,
            "scheduled_time_iso": offer.scheduled_time.isoformat() if offer.scheduled_time else None,
            "scheduled_time_human": human,
        }

    finally:
        db.close()


@app.post("/ofertas/{offer_id}/categoria", response_class=HTMLResponse)
def set_offer_category(
    request: Request,
    offer_id: int = Form(...),
    category_id: Optional[int] = Form(None),
):
    """
    Permite atualizar a categoria de uma oferta a partir do formulário
    na tabela da index.
    """
    db = SessionLocal()
    try:
        offer = db.query(Offer).get(offer_id)
        if not offer:
            return HTMLResponse(
                "<h2>Oferta não encontrada</h2>",
                status_code=404,
            )

        if category_id:
            offer.category_id = category_id
        else:
            offer.category_id = None

        db.add(offer)
        db.commit()
    finally:
        db.close()

    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/", status_code=303)


# ============================================================
# Publicações
# ============================================================

@app.post("/api/publicar/telegram", response_class=HTMLResponse)
def api_publicar_telegram(
    id: int = Form(...),
    texto: str = Form(...),
    image_url: Optional[str] = Form(None),
):
    """
    Publicação manual via botão "Postar no Telegram" da interface.
    Respeita a categoria da oferta (se tiver), usando o telegram_chat_id da categoria.
    Também marca sent_at quando o envio é bem-sucedido.
    """
    db = SessionLocal()
    try:
        offer = db.query(Offer).get(id)
        chat_id = _resolve_telegram_chat_id_for_offer(offer)

        res = publish_telegram(texto, image_url or None, chat_id=chat_id)

        if res.get("ok"):
            if offer:
                offer.sent_at = _now()
                db.add(offer)
                db.commit()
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
    finally:
        db.close()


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


# ============================================================
# Scheduler (APScheduler) — envio automático
# ============================================================

def send_scheduled_offers_job():
    """
    Job que roda a cada minuto:
    - Busca ofertas com scheduled_time <= agora e sent_at is NULL.
    - Envia para o Telegram (respeitando categoria/chat).
    - Marca sent_at com o horário de envio.
    """
    db = SessionLocal()
    try:
        now = _now()
        offers = (
            db.query(Offer)
            .filter(
                Offer.scheduled_time.isnot(None),
                Offer.scheduled_time <= now,
                Offer.sent_at.is_(None),
            )
            .all()
        )

        for offer in offers:
            if not offer.copy_telegram:
                # Sem texto para enviar, pula
                continue

            chat_id = _resolve_telegram_chat_id_for_offer(offer)
            res = publish_telegram(offer.copy_telegram, offer.thumbnail or None, chat_id=chat_id)

            # Em caso de sucesso, marca sent_at
            if res.get("ok"):
                offer.sent_at = now
                db.add(offer)

        db.commit()

    except Exception as e:
        print("[Scheduler] Erro ao enviar ofertas agendadas:", e)
        traceback.print_exc()
    finally:
        db.close()


@app.on_event("startup")
async def start_scheduler():
    """
    Inicia o scheduler assim que o FastAPI sobe.
    Roda o job a cada 60 segundos.
    """
    scheduler.add_job(
        send_scheduled_offers_job,
        "interval",
        minutes=1,
        id="send_scheduled_offers_job",
        replace_existing=True,
    )
    scheduler.start()
    print("[Scheduler] Iniciado com job de envio de ofertas.")


@app.on_event("shutdown")
async def shutdown_scheduler():
    scheduler.shutdown(wait=False)
    print("[Scheduler] Finalizado.")
