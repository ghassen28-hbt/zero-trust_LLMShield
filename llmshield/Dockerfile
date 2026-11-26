FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY requirements.lock ./
COPY llmshield ./llmshield
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.lock && pip install --no-deps . && useradd --uid 10001 --create-home shield && mkdir /data && chown shield:shield /data
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/ready', timeout=2)"
CMD ["uvicorn", "llmshield.api:app", "--host", "0.0.0.0", "--port", "8080"]
