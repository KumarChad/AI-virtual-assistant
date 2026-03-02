from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker


DATABASE_URL = "postgresql://postgres:chintu123@localhost:5432/alarm_db"

engine = create_engine(DATABASE_URL)

sessionlocal = sessionmaker(autocommit=False ,autoflush=False, bind=engine)

Base = declarative_base()
