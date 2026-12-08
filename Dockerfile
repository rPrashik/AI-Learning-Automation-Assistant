FROM python:3.12-slim-bookworm AS production

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ENABLE_XSRF_PROTECTION=true \
    LEADS_DB_PATH=/app/data/business_assistant.db

WORKDIR /app
RUN groupadd --gid 10001 nixia \
    && useradd --uid 10001 --gid nixia --create-home nixia \
    && install -d -o nixia -g nixia -m 0700 /app/data

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir "pip>=26.3,<27" \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY app.py config.py ./
COPY .streamlit/config.toml .streamlit/
COPY database/*.py database/
COPY pages/*.py pages/
COPY prompts/*.py prompts/
COPY services/*.py services/
COPY ui/*.py ui/*.css ui/
COPY utils/*.py utils/

USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.environ.get('PORT') or os.environ.get('STREAMLIT_SERVER_PORT') or '8501'; urllib.request.urlopen(f'http://127.0.0.1:{port}/_stcore/health', timeout=3).close()"]

CMD ["sh", "-c", "python -c 'from database.db import initialize; initialize()' && exec python -m streamlit run app.py --server.port=\"${PORT:-${STREAMLIT_SERVER_PORT:-8501}}\""]
