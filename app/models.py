import os
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

# ============================================================
# Configuração do Banco de Dados
# ============================================================
# Prioriza PostgreSQL via DATABASE_URL.
# Exemplo de DATABASE_URL:
# postgresql+psycopg2://usuario:senha@host:5432/nome_banco
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///ofertas.db")

engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

Base = declarative_base()


# ============================================================
# Modelos
# ============================================================

class Category(Base):
    """
    Categoria de oferta — usada principalmente para direcionar
    o envio para um chat específico do Telegram.
    """
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    telegram_chat_id = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True)

    offers = relationship("Offer", back_populates="category")

    def __repr__(self) -> str:
        return f"<Category id={self.id} name={self.name!r}>"


class Offer(Base):
    __tablename__ = "offers"

    id = Column(Integer, primary_key=True)
    title = Column(String(255))
    price_original = Column(Float)
    price_current = Column(Float)
    discount_pct = Column(Float)
    permalink = Column(Text)
    thumbnail = Column(Text)
    copy_telegram = Column(Text)
    copy_instagram = Column(Text)
    copy_facebook = Column(Text)
    html_card = Column(Text)

    # --------------------------------------------------------
    # Relacionamento com Category
    # --------------------------------------------------------
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    category = relationship("Category", back_populates="offers")

    # --------------------------------------------------------
    # Agendamento
    # --------------------------------------------------------
    # scheduled_time: quando a oferta deve ser enviada
    # sent_at: quando de fato foi enviada (preenchido após envio)
    scheduled_time = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)

    def __repr__(self) -> str:
        return f"<Offer id={self.id} title={self.title!r}>"


def init_db():
    """
    Cria as tabelas no banco, caso ainda não existam.
    Em produção, o ideal é usar migrações (Alembic), mas isso garante
    que o ambiente suba sem erro em dev/teste.
    """
    Base.metadata.create_all(engine)
