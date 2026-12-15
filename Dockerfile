FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DASHBOARD_BIND=0.0.0.0 DASHBOARD_PORT=8766 POST_DATA=/data \
    OLLAMA_URL=http://host.docker.internal:11434
COPY *.py dashboard.html ./
COPY agents/ ./agents/
COPY preprocessing/ ./preprocessing/
COPY --chown=10001:10001 settings.json draft.txt evidence.json /data/
RUN mkdir /data/agents && cp -r agents/* /data/agents/ && \
    find /data/agents -type f ! -name '*.json' -delete && chown -R 10001:10001 /data
USER 10001:10001
EXPOSE 8766
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['DASHBOARD_PORT']+'/state',timeout=3)"
CMD ["python","dashboard.py"]
