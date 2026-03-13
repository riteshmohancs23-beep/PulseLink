from sqlalchemy import create_engine, Column, String, Integer, Float, DateTime, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import uuid
 
engine = create_engine(
    "sqlite:///rescuemesh.db",
    connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()
 
 
class Message(Base):
    __tablename__ = "messages"
 
    id         = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    type       = Column(String, default="general")   # sos / resource / broadcast / general / ai_match
    priority   = Column(Integer, default=4)           # 1=medical, 2=rescue, 3=resource, 4=general
    content    = Column(Text, default="")
    sender     = Column(String, default="unknown")
    sender_name= Column(String, default="Anonymous")
    lat        = Column(Float, default=0.0)
    lng        = Column(Float, default=0.0)
    relay_path = Column(String, default="")           # "deviceA->deviceB->deviceC"
    timestamp  = Column(DateTime, default=datetime.utcnow)
    is_expired = Column(Integer, default=0)           # 0=active, 1=expired
 
 
class Resource(Base):
    __tablename__ = "resources"
 
    id        = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    have      = Column(String, default="")            # what this person has
    need      = Column(String, default="")            # what this person needs
    sender    = Column(String, default="unknown")
    sender_name=Column(String, default="Anonymous")
    lat       = Column(Float, default=0.0)
    lng       = Column(Float, default=0.0)
    timestamp = Column(DateTime, default=datetime.utcnow)
 
 
class Node(Base):
    __tablename__ = "nodes"
 
    device_id   = Column(String, primary_key=True)
    name        = Column(String, default="Unknown device")
    last_seen   = Column(DateTime, default=datetime.utcnow)
    lat         = Column(Float, default=0.0)
    lng         = Column(Float, default=0.0)
    battery     = Column(Integer, default=100)        # battery percentage
    is_online   = Column(Integer, default=1)
 
 
# Create all tables
Base.metadata.create_all(engine)
 
 
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()