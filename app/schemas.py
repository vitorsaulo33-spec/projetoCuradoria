from pydantic import BaseModel, HttpUrl, field_validator
from typing import Optional

class OfertaIn(BaseModel):
    title: str
    priceCurrent: float
    priceOriginal: Optional[float] = None
    permalink: HttpUrl
    thumbnail: Optional[HttpUrl] = None

    @field_validator("priceCurrent")
    @classmethod
    def _valida_price(cls, v):
        if v <= 0:
            raise ValueError("Preço atual inválido")
        return v