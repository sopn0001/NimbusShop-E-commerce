import os
import urllib.parse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

load_dotenv()

def build_connection_string() -> str:
    server   = os.getenv("SQL_SERVER")
    database = os.getenv("SQL_DATABASE")
    username = os.getenv("SQL_USERNAME")
    password = os.getenv("SQL_PASSWORD")

    if not all([server, database, username, password]):
        raise RuntimeError("Missing SQL environment variables (SQL_SERVER/SQL_DATABASE/SQL_USERNAME/SQL_PASSWORD).")

    odbc = (
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{server},1433;"
        f"Database={database};"
        f"Uid={username};"
        f"Pwd={password};"
        "Encrypt=yes;"
        "TrustServerCertificate=no;"
        "Connection Timeout=30;"
    )

    odbc_encoded = os.environ.get("SQLALCHEMY_ODBC") or urllib.parse.quote_plus(odbc)
    return "mssql+pyodbc:///?odbc_connect=" + odbc_encoded

engine = create_engine(build_connection_string(), pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
