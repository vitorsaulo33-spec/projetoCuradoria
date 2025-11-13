import os
import json
import random
from typing import Optional

from openai import OpenAI

# ================= Config IA (OpenAI) =================

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")

_client: Optional[OpenAI] = None
if OPENAI_API_KEY:
    _client = OpenAI(api_key=OPENAI_API_KEY)


# ================= Helpers =================

def br_money(v: float) -> str:
    """Formata float como moeda BR (1.234,56)."""
    try:
        s = f"{float(v):.2f}"
        inteiro, dec = s.split(".")
        inteiro = inteiro[::-1]
        grupos = ".".join([inteiro[i:i+3] for i in range(0, len(inteiro), 3)])[::-1]
        return f"{grupos},{dec}"
    except Exception:
        return f"{v}"


def calc_desconto(v_real: Optional[float], v_desc: float) -> float:
    if v_real and v_real > v_desc > 0:
        return round((1 - (v_desc / v_real)) * 100, 2)
    return 0.0


def enhance_title_ai(title: str, platform: Optional[str] = None) -> str:
    """
    Usa ChatGPT (OpenAI) para reescrever o título (curto e chamativo).
    Se não houver API Key ou der erro, retorna o título original.
    """
    if not _client:
        return title

    contexto = f" para {platform}" if platform else ""
    try:
        resp = _client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Você é um copywriter de afiliados. Gere títulos curtos, chamativos, "
                        "sem preço, em PT-BR, focados em alta taxa de clique."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Reescreva o título abaixo para uma oferta chamativa"
                        f"{contexto} (até ~80 caracteres), sem preço, clara e direta. "
                        "Responda APENAS com o novo título.\n\n"
                        f"Título: {title}"
                    ),
                },
            ],
        )
        new_title = resp.choices[0].message.content.strip()
        return " ".join(new_title.split())
    except Exception as e:
        print("[OpenAI][enhance_title_ai] erro:", e)
        return title


def build_store_line(platform: Optional[str], seller_note: Optional[str]) -> Optional[str]:
    """
    Monta linha 'LOJA: ML – LOJA OFICIAL BRITANIA' usando
    plataforma + vendedor (sellerNote).
    """
    plat = (platform or "").strip()
    seller = (seller_note or "").strip()

    if not plat and not seller:
        return None

    plat_fmt = plat.upper() if plat else ""
    if plat_fmt == "MERCADO LIVRE":
        plat_fmt = "ML"
    if plat_fmt == "MAGALU":
        plat_fmt = "MAGALU"
    if plat_fmt == "AMAZON":
        plat_fmt = "AMAZON"

    if plat_fmt and seller:
        return f"LOJA: {plat_fmt} – {seller}"
    if plat_fmt:
        return f"LOJA: {plat_fmt}"
    return f"LOJA: {seller}"


def pick_urgency_phrase() -> str:
    """
    Retorna uma frase de urgência para usar nas copies (WA/TG).
    """
    frases = [
        "⚠️ Oferta por tempo limitado, aproveite antes que acabe!",
        "⏰ Últimas unidades, corre garantir o seu!",
        "🔥 Não deixe para depois, pode esgotar a qualquer momento!",
        "🚨 Promoção sujeita à disponibilidade de estoque. Não vacile!",
    ]
    return random.choice(frases)


# CTA fixo para Instagram
CTA_IG_BIO = "👉 Entre para o nosso grupo VIP no Telegram, o link está na bio."


def build_wa_tg_copy(
    title: str,
    price_original: Optional[float],
    price_current: float,
    affiliate_url: str,
    coupon: Optional[str] = None,
    seller_note: Optional[str] = None,
    rating_stars: Optional[int] = None,
    is_full: Optional[bool] = False,
    platform: Optional[str] = None,
) -> str:
    """
    Texto estilo WhatsApp/Telegram com:
    - título + estrelas
    - preços (com riscado se tiver preço cheio)
    - envio Full (se marcado)
    - cupom
    - link
    - linha LOJA: [PLAT] – [Vendedor]
    - gatilho de urgência
    """
    linhas = []

    # Título + rating
    title_line = title
    if rating_stars and 1 <= rating_stars <= 5:
        title_line += "  " + ("⭐" * rating_stars)
    linhas.append(title_line)

    # Linha em branco
    linhas.append("")

    # Preços
    if price_original and price_original > price_current:
        linhas.append(f"~De R$ {br_money(price_original)}~")
    linhas.append(f"*Por R$ {br_money(price_current)}*")

    # Envio Full
    if is_full:
        linhas.append("")
        linhas.append("🚚 Envio Full (entrega rápida e segura)")

    # Cupom
    if coupon:
        linhas.append("")
        linhas.append(f"📌 Utilize o Cupom: *{coupon.strip()}*")

    # Link
    linhas.append("")
    linhas.append("🛒 Link do Produto 🌐")
    linhas.append(f"{affiliate_url}")

    # Gatilho de urgência
    linhas.append("")
    linhas.append(pick_urgency_phrase())

    # Linha LOJA
    store_line = build_store_line(platform, seller_note)
    if store_line:
        linhas.append("")
        linhas.append(store_line)

    return "\n".join(linhas).strip()


# ================= IA (IG/FB/HTML) =================

def build_prompt_ig_fb_html(dto: dict) -> str:
    envio_txt = "Full (entrega rápida)" if dto.get("isFull") else "padrão"
    rating_txt = f"{dto.get('ratingStars')} estrelas" if dto.get("ratingStars") else "sem avaliação"

    store_line = build_store_line(dto.get("platform"), dto.get("sellerNote")) or ""

    return f"""
Você é um copywriter de afiliados especialista em e-commerce (Mercado Livre, Amazon, Magalu, etc.).

=== OBJETIVO ===
Gerar um JSON ÚNICO e VÁLIDO com:
- instagram (texto)
- facebook (texto)
- html_card (HTML)
- metadata (scores)
usando SEMPRE o título já otimizado e incluindo a informação de loja.

=== REGRAS IMPORTANTES ===
1. Use SEMPRE o título otimizado exatamente como recebido em "title_enhanced".
2. SEMPRE inclua no final dos textos (Instagram e Facebook) uma linha informando a loja:
   Exemplo:
   - "LOJA: ML – LOJA OFICIAL BRITANIA"
   - "LOJA: AMAZON – PHILCO STORE"
3. No HTML, inclua também essa informação de loja em um parágrafo discreto.
4. Instagram:
   - Texto mais detalhado, com bullets, emojis e hashtags.
   - Destaque desconto, envio ({envio_txt}) e avaliação ({rating_txt}).
   - SEMPRE finalize o texto com uma chamada clara dizendo que o link do grupo VIP no Telegram está na bio.
     Exemplo: "{CTA_IG_BIO}"
5. Facebook:
   - Texto intermediário, focado em benefícios e call-to-action.
6. html_card:
   - Um card HTML simples (sem CSS externo, apenas inline básico).
   - Deve conter: título, preço atual, preço original (se houver), desconto, avaliação (se houver),
     tipo de envio ({envio_txt}), link afiliado e a linha da loja.
   - NÃO inclua <script> nem recursos avançados; apenas HTML seguro.
7. SEMPRE inclua pelo menos UMA frase clara de URGÊNCIA em TODOS os textos (Instagram e Facebook),
   com estilo similar a:
   - "Oferta por tempo limitado"
   - "Últimas unidades"
   - "Corre garantir o seu"
   - "Pode esgotar a qualquer momento"

=== DADOS DA OFERTA ===
Título ORIGINAL: {dto['title']}
Título OTIMIZADO (title_enhanced): {dto['titleEnhanced']}
Plataforma: {dto.get('platform')}
Vendedor: {dto.get('sellerNote')}
Linha loja sugerida: "{store_line}"

Preço atual: R$ {dto['priceCurrent']:.2f}
Preço original: R$ {dto['priceOriginal']:.2f}
Desconto: {dto['discountPercentage']}%
Avaliação (estrelas): {rating_txt}
Envio: {envio_txt}
Cupom: {dto.get('coupon') or 'Nenhum'}
Link afiliado: {dto['affiliateUrl']}
Thumbnail: {dto.get('thumbnail') or ''}

=== SAÍDA OBRIGATÓRIA (JSON ÚNICO) ===
Retorne APENAS um objeto JSON, no formato:

{{
  "instagram": "...",
  "facebook": "...",
  "html_card": "...",
  "metadata": {{
     "overall_score": 0.0,
     "urgency_score": 0.0
  }}
}}
""".strip()


def _mock_ig_fb_html(dto: dict, title_enh: str, wa_tg: str, source: str) -> dict:
    """Fallback quando não tem IA ou deu erro."""
    rating_txt = ""
    if dto.get("ratingStars"):
        rating_txt = "Avaliação: " + ("⭐" * int(dto["ratingStars"]))

    envio_txt = ""
    if dto.get("isFull"):
        envio_txt = "🚚 Envio Full (entrega rápida e segura)"

    store_line = build_store_line(dto.get("platform"), dto.get("sellerNote")) or ""
    urg = pick_urgency_phrase()

    insta = (
        f"🔥 {title_enh}\n"
        f"{rating_txt}\n"
        f"{envio_txt}\n\n"
        f"De R$ {br_money(dto['priceOriginal'])} por *R$ {br_money(dto['priceCurrent'])}* "
        f"({dto['discountPercentage']}% OFF)\n\n"
        f"{urg}\n\n"
        f"• Oferta por tempo limitado\n"
        f"• Estoque limitado\n\n"
        f"👉 {dto['affiliateUrl']}\n\n"
        f"{store_line}\n\n"
        f"#oferta #promo #desconto"
    )

    # Garante CTA de link na bio no Instagram
    if CTA_IG_BIO not in insta:
        insta = insta.rstrip() + "\n\n" + CTA_IG_BIO

    face = (
        f"{title_enh}\n\n"
        f"{rating_txt}\n"
        f"{envio_txt}\n\n"
        f"De R$ {br_money(dto['priceOriginal'])} por R$ {br_money(dto['priceCurrent'])} "
        f"({dto['discountPercentage']}% OFF)\n\n"
        f"{urg}\n"
        f"Aproveite antes que acabe!\n{dto['affiliateUrl']}\n\n"
        f"{store_line}"
    )

    html_card = f"""<div style="font-family:Arial;padding:16px;border:1px solid #eee;border-radius:12px">
  <h2 style="margin:0 0 8px">{title_enh}</h2>
  <p><b>R$ {br_money(dto['priceCurrent'])}</b> ({dto['discountPercentage']}% OFF)</p>
  {"<p>" + rating_txt + "</p>" if rating_txt else ""}
  {"<p>" + envio_txt + "</p>" if envio_txt else ""}
  <p style="margin:8px 0 4px; color:#c00;">{urg}</p>
  <p><a href="{dto['affiliateUrl']}" target="_blank">Ver oferta</a></p>
  {"<p style='color:#555;font-size:12px;margin-top:8px'>" + store_line + "</p>" if store_line else ""}
</div>"""

    base_meta = {"overall_score": 8.5, "urgency_score": 8.5}

    return {
        "wa_tg": wa_tg,
        "instagram": insta,
        "facebook": face,
        "html_card": html_card,
        "metadata": base_meta,
        "source": source,
        "titleEnhanced": title_enh,
    }


def curar_com_gemini(dto: dict) -> dict:
    """
    Mantive o nome da função para não mexer no restante do código,
    mas aqui dentro já estamos usando ChatGPT (OpenAI) quando houver chave.

    Retorna:
      {
        "wa_tg": "<texto WA/TG>",
        "instagram": "...",
        "facebook": "...",
        "html_card": "...",
        "metadata": {...},
        "source": "openai" | "mock",
        "titleEnhanced": "<titulo IA ou original>"
      }
    """
    # 1) Título turbinado pela IA (ou original)
    title_enh = enhance_title_ai(dto["title"], platform=dto.get("platform"))
    dto["titleEnhanced"] = title_enh  # salva no DTO

    # 2) Copy WA/TG (sempre gerada localmente)
    wa_tg = build_wa_tg_copy(
        title=title_enh,
        price_original=dto["priceOriginal"],
        price_current=dto["priceCurrent"],
        affiliate_url=dto["affiliateUrl"],
        coupon=dto.get("coupon"),
        seller_note=dto.get("sellerNote"),
        rating_stars=dto.get("ratingStars"),
        is_full=dto.get("isFull"),
        platform=dto.get("platform"),
    )

    # 3) Se não tiver OpenAI, volta mock
    if not _client:
        return _mock_ig_fb_html(dto, title_enh, wa_tg, source="mock")

    # 4) Tenta gerar Instagram/Facebook/HTML via OpenAI
    try:
        prompt = build_prompt_ig_fb_html(dto)
        resp = _client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "Você é um copywriter de afiliados especialista em Mercado Livre e social media.",
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        json_text = resp.choices[0].message.content
        out = json.loads(json_text)

        insta = out.get("instagram", "") or ""
        # Garante CTA no Instagram, independente do que a IA retornar
        if CTA_IG_BIO not in insta:
            insta = insta.rstrip() + "\n\n" + CTA_IG_BIO
        out["instagram"] = insta

        return {
            "wa_tg": wa_tg,
            "instagram": out.get("instagram", ""),
            "facebook": out.get("facebook", ""),
            "html_card": out.get("html_card", ""),
            "metadata": out.get("metadata", {}),
            "source": "openai",
            "titleEnhanced": title_enh,
        }

    except Exception as e:
        print("[OpenAI][curar_com_gemini] erro, usando mock:", e)
        return _mock_ig_fb_html(dto, title_enh, wa_tg, source="mock")
