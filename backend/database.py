"""
database.py
===========
Production-ready SQLAlchemy Database Engine and Session Management for Atlas Assurance.
Supports:
- PostgreSQL (Supabase / AWS RDS / Neon / Local PostgreSQL) via psycopg v3 (`postgresql+psycopg://...`)
- Local SQLite fallback for isolated development & test execution
- Connection pooling with pre-ping, recycling, and timeout configuration
- Context-managed transactions with automatic rollback on unhandled exceptions
"""

from __future__ import annotations

import os
import logging
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base, Session
from sqlalchemy.pool import QueuePool, NullPool

log = logging.getLogger("atlas.database")

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./atlas_assurance.db")

# Normalize postgres:// to postgresql+psycopg:// for SQLAlchemy 2.0 + psycopg v3
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

IS_SQLITE = DATABASE_URL.startswith("sqlite")

if IS_SQLITE:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=NullPool,
    )
    # Enable SQLite foreign key constraint enforcement
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    engine = create_engine(
        DATABASE_URL,
        poolclass=QueuePool,
        pool_size=int(os.environ.get("DB_POOL_SIZE", "10")),
        max_overflow=int(os.environ.get("DB_MAX_OVERFLOW", "20")),
        pool_timeout=float(os.environ.get("DB_POOL_TIMEOUT", "30.0")),
        pool_recycle=int(os.environ.get("DB_POOL_RECYCLE", "1800")),
        pool_pre_ping=True,
    )

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)

Base = declarative_base()

def get_db():
    """FastAPI Dependency for request-scoped database session with auto-rollback."""
    db: Session = SessionLocal()
    try:
        yield db
    except Exception as exc:
        db.rollback()
        log.error("Database session rollback due to error: %s", exc)
        raise
    finally:
        db.close()

@contextmanager
def db_transaction():
    """Context manager for standalone atomic transactions."""
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception as exc:
        db.rollback()
        log.error("Database transaction rolled back: %s", exc)
        raise
    finally:
        db.close()
