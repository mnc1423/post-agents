FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# Keep the optimizer independent of dashboard code, drafts and agent configuration.
FROM base AS optimizer
COPY preprocessing/ ./preprocessing/
USER 10001:10001
EXPOSE 8767
HEALTHCHECK --interval=10s --timeout=5s --start-period=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8767/health',timeout=3)"
CMD ["python", "-m", "preprocessing.server"]

FROM base AS dashboard
ENV DASHBOARD_BIND=0.0.0.0 DASHBOARD_PORT=8766 POST_DATA=/data
COPY dashboard.py dashboard.html chain.py generation.py llm.py review.py ./
COPY agents/ ./agents/
COPY preprocessing/__init__.py preprocessing/settings.py preprocessing/client.py ./preprocessing/
COPY preprocessing/context_optimizer/config.json ./preprocessing/context_optimizer/
COPY preprocessing/dictionary_summary/config.json ./preprocessing/dictionary_summary/
COPY preprocessing/sliding_window/config.json ./preprocessing/sliding_window/
COPY --chown=10001:10001 settings.json draft.txt evidence.json /data/
RUN mkdir /data/agents && cp -r agents/* /data/agents/ && \
    find /data/agents -type f ! -name '*.json' -delete && chown -R 10001:10001 /data
USER 10001:10001
EXPOSE 8766
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['DASHBOARD_PORT']+'/state',timeout=3)"
CMD ["python","dashboard.py"]

FROM dashboard AS standalone
COPY preprocessing/ ./preprocessing/

# Models run on a separate server, set with LOCAL_BASE_URL.
FROM base AS memory-lab
ENV MEMORY_BIND=0.0.0.0
COPY *.py memory_dashboard.html settings.json model_settings.json ./
COPY agents/ ./agents/
COPY preprocessing/ ./preprocessing/
COPY tests/*.txt tests/extended_demo_questions.json ./tests/
COPY memory_benchmark/ ./memory_benchmark/
USER 10001:10001
EXPOSE 8768
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.getenv('MEMORY_PORT','8768')+'/downloads',timeout=3)"
CMD ["python","memory_dashboard.py"]
