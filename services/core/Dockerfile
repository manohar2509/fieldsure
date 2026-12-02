FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir .
COPY services ./services
CMD ["uvicorn", "services.core.app.main:app", "--host", "0.0.0.0", "--port", "8080"]
