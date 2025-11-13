from sqlalchemy import create_engine, Column, Integer, String, Float, Text
from sqlalchemy.orm import declarative_base, sessionmaker

engine = create_engine("sqlite:///ofertas.db", echo=False)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
Base = declarative_base()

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

def init_db():
    Base.metadata.create_all(engine)