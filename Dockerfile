FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install --no-cache-dir -e .
COPY fixtures/ ./fixtures/
COPY --from=frontend /build/dist ./frontend/dist
ENV DATA_DIR=/app/data
EXPOSE 8000
CMD ["sh", "-c", "exec grn-checker serve --host 0.0.0.0 --port ${PORT:-8000}"]
