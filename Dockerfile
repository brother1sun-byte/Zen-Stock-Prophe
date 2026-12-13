FROM python:3.12-slim AS candidate-check
WORKDIR /verified
COPY Dockerfile .dockerignore requirements-render.txt package.json package-lock.json index.html vite.config.js ./
COPY scripts/abc_candidate.py ./scripts/
COPY backend ./backend
COPY public ./public
COPY src ./src
RUN python -B scripts/abc_candidate.py --check --staged

FROM node:22-alpine AS frontend-build

WORKDIR /app
COPY --from=candidate-check /verified/package.json /verified/package-lock.json ./
RUN npm ci
COPY --from=candidate-check /verified/index.html /verified/vite.config.js ./
COPY --from=candidate-check /verified/public ./public
COPY --from=candidate-check /verified/src ./src
RUN npm run build

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ZEN_API_HOST=0.0.0.0 \
    ZEN_DB_PATH=/tmp/simulator.db \
    ZEN_SCREEN_MAX_UNIVERSE=80

WORKDIR /app
COPY --from=candidate-check /verified/requirements-render.txt ./
RUN pip install --no-cache-dir -r requirements-render.txt

COPY --from=candidate-check /verified/backend ./backend
COPY --from=frontend-build /app/dist ./dist
RUN useradd --create-home --uid 10001 appuser && \
    chown -R appuser:appuser /app

USER appuser
EXPOSE 10000

CMD ["sh", "-c", "uvicorn backend.server:app --host 0.0.0.0 --port ${PORT:-10000}"]
