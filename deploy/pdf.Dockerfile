FROM python:3.12-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS dependencies
WORKDIR /app
COPY deploy/pdf-requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-deps --only-binary=:all: --require-hashes --no-cache-dir --target /opt/pdf -r /tmp/requirements.txt

FROM python:3.12-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
RUN apk upgrade --no-cache \
    && addgroup -g 10001 worker \
    && adduser -D -H -u 10001 -G worker worker \
    && install -d -m 0770 -o worker -g worker /run/pdf-worker \
    && touch /run/pdf-worker/.volume \
    && chown worker:worker /run/pdf-worker/.volume \
    && rm -rf /usr/local/lib/python3.12/site-packages/pip* /usr/local/bin/pip*
WORKDIR /app
COPY --from=dependencies /opt/pdf /opt/pdf
COPY src/nextmove_ai/profile/pdf.py src/nextmove_ai/profile/pdf_transport.py src/nextmove_ai/profile/pdf_worker.py /app/nextmove_ai/profile/
ENV PYTHONPATH=/opt/pdf:/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NEXTMOVE_PDF_SOCKET=/run/pdf-worker/worker.sock NEXTMOVE_PDF_REQUIRE_ISOLATION=true
USER 10001:10001
CMD ["python", "-m", "nextmove_ai.profile.pdf_worker"]
