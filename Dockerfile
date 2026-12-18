FROM node:22-alpine AS web-builder
WORKDIR /app/web
COPY web/package.json ./
RUN npm install
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/
COPY examples/ ./examples/
COPY --from=web-builder /app/web/dist ./web/dist
RUN pip install --no-cache-dir .

EXPOSE 8800
CMD ["evalgate", "serve", "--host", "0.0.0.0", "--port", "8800"]
