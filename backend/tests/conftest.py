"""pytest 公共配置：在导入 app 之前提供最小可用的环境变量（不连接真实服务）。"""
import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://allroad:allroad@127.0.0.1:5432/allroad_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-0123456789abcdef")
os.environ.setdefault("JWT_REFRESH_SECRET", "test-jwt-refresh-secret-0123456789")
os.environ.setdefault("ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
