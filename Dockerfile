FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ALTYN_DB=/data/altyn.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 altyn && mkdir /data && chown altyn /data
COPY altyn ./altyn
USER 10001
EXPOSE 8000
CMD ["python","-m","uvicorn","altyn.main:app","--host","0.0.0.0","--port","8000"]
