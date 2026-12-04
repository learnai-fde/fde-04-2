# syntax=docker/dockerfile:1

FROM python:3.11-slim AS builder
WORKDIR /app

COPY pyproject.toml ./
COPY src ./src

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --prefix=/install .

FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/install/lib/python3.11/site-packages \
    PATH="/install/bin:${PATH}" \
    PORT=8080 \
    SERVICE_NAME=northwind-triage \
    APP_ENV=production \
    READY_FLAG=true

WORKDIR /app

RUN groupadd --system --gid 10001 appgroup \
    && useradd --system --uid 10001 --gid 10001 --no-create-home appuser

COPY --from=builder /install /install
COPY src ./src

USER appuser
EXPOSE 8080

CMD ["python", "-m", "fde_04_2.service"]
