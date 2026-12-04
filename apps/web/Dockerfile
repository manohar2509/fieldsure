# Static web app behind nginx. Build from the repository root:
#   docker build -f apps/web/Dockerfile -t fieldsure-web .
# Stage 1 writes Core's OpenAPI so the generated TypeScript types match the Core in this tree.
# At run time nginx serves the files and forwards /v1 (REST, SSE and the voice socket) to
# CORE_HOST, so the browser sees one origin and the refresh cookie stays first party.
FROM python:3.12-slim AS api
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir .
COPY services ./services
RUN python -c "import json; from services.core.app.main import create_app; print(json.dumps(create_app().openapi()))" > /openapi.json

FROM node:20-slim AS build
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web ./
COPY --from=api /openapi.json /openapi.json
RUN npx openapi-typescript /openapi.json -o src/api/schema.gen.ts && npm run build

FROM nginx:1.27-alpine
ENV PORT=8080
COPY apps/web/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
