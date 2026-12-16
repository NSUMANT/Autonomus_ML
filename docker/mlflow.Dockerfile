FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir "mlflow==3.5.0" "SQLAlchemy>=2.0,<2.1" "psycopg[binary]>=3.2,<4"
EXPOSE 5000
