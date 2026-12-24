FROM python:3.12-slim

ENV PORT=8080 \
    K3I_DB_PATH=/var/data/konstruksi.sqlite3 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY server.py index.html ./
RUN mkdir -p /var/data && useradd --system --uid 10001 app && chown -R app:app /app /var/data
USER 10001:10001
EXPOSE 8080
CMD ["python", "server.py"]
