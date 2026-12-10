# Setup Guide

## Quick Start

1. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

2. **Create `.env` file:**
   ```powershell
   # Copy this to .env and configure:
   # Development only. The password below is the local default, not a secret;
   # never reuse it anywhere the service is reachable.
   DATABASE_URL=postgresql+psycopg://postgres:CHANGE_ME_LOCAL@localhost:5432/ocrdb
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   POPPLER_PATH=C:\tools\poppler-24.08.0\Library\bin
   MEDIA_DIR=./media
   # Read by the app as API_KEYS (plural). Format: "tenant:key,tenant:key".
   # Generate one with: python -c "import secrets;print(secrets.token_urlsafe(32))"
   API_KEYS=court-a:CHANGE_ME_DEV_KEY
   REDACT_DEFAULT=true
   REDACT_PATTERNS=aadhaar,pan,email,phone
   ```

3. **Initialize database:**
   ```powershell
   # Create database tables
   python -m app.core.init_db
   
   # Run SQL migrations (optional, but recommended)
   psql -U postgres -d ocdb -f migrations/init_schema.sql
   ```

4. **Start server:**
   ```powershell
   .\run.ps1
   # Or:
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8003 --reload
   ```

## Database Setup

1. **Create PostgreSQL database:**
   ```sql
   CREATE DATABASE ocdb;
   ```

2. **Run initialization script:**
   ```powershell
   python -m app.core.init_db
   ```

3. **Apply additional schema (for FTS):**
   ```sql
   -- Run migrations/init_schema.sql
   -- This adds JSONB columns and tsvector for full-text search
   ```

## Testing

```powershell
# Run tests
pytest tests/

# Run with coverage (if pytest-cov installed)
pytest tests/ --cov=app
```

## API Documentation

Once the server is running:
- Swagger UI: http://localhost:8003/docs
- ReDoc: http://localhost:8003/redoc

## Troubleshooting

### Tesseract not found
- Ensure Tesseract is installed and `TESSERACT_CMD` is set correctly in `.env`
- Or add Tesseract to PATH

### Poppler not found
- Ensure Poppler is installed and `POPPLER_PATH` is set correctly
- Or add Poppler to PATH

### Database connection errors
- Check `DATABASE_URL` in `.env`
- Ensure PostgreSQL is running
- Ensure database exists: `CREATE DATABASE ocdb;`

### Import errors
- Ensure virtual environment is activated
- Ensure all dependencies are installed: `pip install -r requirements.txt`

