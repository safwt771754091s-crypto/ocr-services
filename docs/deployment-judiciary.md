# Judiciary deployment

This service is intended to be called server-to-server by the Yemeni Judiciary
backend. Do not expose OCR API credentials in browser code.

## Required production environment

Configure these values in the hosting platform's secret/environment settings:

- `APP_ENV=production`
- `API_KEYS=court-or-service-name:REPLACE_WITH_A_LONG_RANDOM_SECRET`
- `ALLOW_ANONYMOUS=false`
- `ENABLE_ARTIFACT_DOWNLOAD=false`
- `DEFAULT_LANGUAGES=ara+eng`

Generate a unique high-entropy API key outside this repository and store it in
the OCR host and the Judiciary backend's server-side secret store. Never commit
real credentials or paste them into issues or chat.

The process refuses to start in production if no usable API key is configured
or anonymous access is enabled. The API key maps the caller to a tenant; the
tenant identifier is not accepted from request data.

## Privacy and document retention

Uploads are read into memory and are not persisted as source documents.
Artifact downloads (hOCR and searchable PDF) are disabled by default. Keep
`ENABLE_ARTIFACT_DOWNLOAD=false` for judicial workloads unless there is an
approved operational requirement. If enabled, artifacts are short-lived,
stored with owner-only filesystem permissions, and bound to the authenticated
tenant; tokens cannot be used by another tenant.

The container runs as a non-root user. It includes Tesseract Arabic and English
language data and Poppler for PDF processing. No database is required for the
OCR request path.

## Health checks

- `GET /health`: process liveness.
- `GET /health/ready`: OCR engine, configured languages, authentication, and
  storage readiness.

A successful liveness check does not prove the OCR engine is ready. Check the
readiness response before routing court documents.
