from sqlalchemy import Column, Integer, String, TIMESTAMP, ForeignKey,Text, func
from database import Base
import uuid
   
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    email = Column(String(100), unique=True, nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())

class Alarm(Base):
    __tablename__ = "alarms"

    id = Column(Integer, primary_key=True, index=True)
    time = Column(String(10), nullable=False)
    label = Column(String(100), nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'))

class USessions(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'))
    session_token = Column(Text, nullable=False)
    created_at = Column(TIMESTAMP, server_default=func.now())
