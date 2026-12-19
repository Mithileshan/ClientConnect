FROM python:3.10-slim
WORKDIR /srv
COPY requirements.lock .
RUN pip install --no-cache-dir -c requirements.lock fastapi uvicorn sqlalchemy alembic "psycopg[binary]" pydantic httpx
COPY app app
COPY mock_services mock_services
COPY migrations migrations
COPY alembic.ini .
COPY dashboard dashboard
USER 10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
