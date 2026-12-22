FROM python:3.12-slim
LABEL org.opencontainers.image.title="INQORIS"
LABEL org.opencontainers.image.description="INQORIS — Collaborative Problem-Solving Infrastructure"
WORKDIR /app
COPY . /app
ENV PYTHONPATH=/app/src
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1
CMD ["python", "-m", "chaosmind", "serve", "--host", "0.0.0.0", "--port", "8000"]
