from pydantic import BaseSettings
from typing import Optional
import os


class Settings(BaseSettings):
    APP_NAME: str = "Fertilizer Management API"
    DEBUG: bool = True
    
    # Database - Use SQLite for development
    DATABASE_URL: str = "sqlite:///./fertilizer.db"
    # For PostgreSQL: "postgresql://postgres:postgres@localhost:5432/fertilizer_db"
    # For MySQL: "mysql+pymysql://user:password@localhost:3306/fertilizer_db"
    
    # JWT
    SECRET_KEY: str = "your-super-secret-key-change-in-production-min-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    
    # CORS
    CORS_ORIGINS: list = ["*"]
    
    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()