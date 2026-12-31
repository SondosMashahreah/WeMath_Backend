FROM python:3.12-slim
WORKDIR /service
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ops/runtime.lock ./
RUN python -m pip install --no-cache-dir --no-deps -r requirements.txt -r runtime.lock && python -m pip check
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY ops ./ops
USER 10001:10001
EXPOSE 10000
HEALTHCHECK --interval=30s --timeout=6s --start-period=60s --retries=3 CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('PORT','10000')+'/api/db-health', timeout=4)"
CMD ["sh","ops/start.sh"]
