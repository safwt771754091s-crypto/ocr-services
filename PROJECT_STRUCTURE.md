# OCR Service - Complete Project Structure Explanation

This document explains every file in the OCR Service project and how they work together.

---

## 📁 Project Overview

This is a **privacy-first OCR microservice** built with FastAPI that:
- Processes images and PDFs using Tesseract OCR
- Extracts structured text, layout, tables, and key-value pairs
- Applies PII redaction (Aadhaar, PAN, email, phone)
- Stores results in PostgreSQL with full-text search
- Supports multiple languages (English, Telugu, Hindi, etc.)

---

## 🗂️ Directory Structure

```
ocr_service/
├── app/                    # Main application code
│   ├── main.py            # FastAPI app entry point
│   ├── core/              # Core infrastructure (DB, config, models)
│   ├── routes/            # API endpoints
│   ├── vision/            # OCR pipeline and image processing
│   ├── storage/           # File management
│   └── tasks/             # Background tasks (placeholder)
├── tests/                 # Unit tests
├── docs/                  # Documentation
├── media/                 # Uploaded files and artifacts
├── migrations/            # Database migration scripts
└── [config files]        # requirements.txt, .env, etc.
```

---

## 📄 File-by-File Explanation

### 🚀 **Application Entry Point**

#### `app/main.py`
**Purpose:** FastAPI application entry point and router registration

**What it does:**
- Creates the FastAPI application instance
- Configures CORS middleware (allows cross-origin requests)
- Registers all API routers (OCR routes, Aadhaar routes)
- Defines root (`/`) and health check (`/health`) endpoints
- Can be run directly with `uvicorn app.main:app`

**Key Components:**
- `app = FastAPI(...)` - Main application
- `app.include_router()` - Registers route modules
- CORS middleware for API access

---

### 🔧 **Core Module** (`app/core/`)

#### `app/core/config.py`
**Purpose:** Configuration management using Pydantic settings

**What it does:**
- Loads configuration from `.env` file
- Manages database URL, Tesseract paths, API keys
- Sets up TESSDATA_PREFIX environment variable for Tesseract
- Creates media directories (uploads, artifacts)
- Validates and converts paths

**Key Settings:**
- `DATABASE_URL` - PostgreSQL connection string
- `TESSERACT_CMD` - Path to Tesseract executable
- `POPPLER_PATH` - Path to Poppler (for PDF conversion)
- `API_KEYS` - comma-separated `tenant:key` pairs; the tenant comes from the key
- `REDACT_DEFAULT` - Enable redaction by default
- `REDACT_PATTERNS` - Which PII types to redact

**Important:** Sets `TESSDATA_PREFIX` to point to tessdata directory for language files

---

#### `app/core/db.py`
**Purpose:** Database connection and session management

**What it does:**
- Creates SQLAlchemy engine for PostgreSQL
- Creates session factory (`SessionLocal`)
- Defines `Base` class for ORM models
- Provides `get_db()` dependency for FastAPI (auto-closes sessions)

**Key Components:**
- `engine` - SQLAlchemy database engine
- `SessionLocal` - Session factory
- `Base` - Base class for all models
- `get_db()` - FastAPI dependency for database sessions

---

#### `app/core/models.py`
**Purpose:** SQLAlchemy ORM models (database tables)

**What it does:**
- Defines database schema as Python classes
- Maps to PostgreSQL tables: `documents`, `ocr_pages`, `ocr_jobs`
- Defines relationships between tables
- Uses PostgreSQL-specific types (JSONB, TSVECTOR)

**Models:**

1. **`JobStatus` Enum:**
   - Defines job status values: PENDING, PROCESSING, DONE, FAILED
   - Matches database enum type

2. **`Document` Model:**
   - Stores document metadata
   - Fields: id, filename, content_type, language_hint, entities (JSONB)
   - Relationships: has many `OCRPage` and `OCRJob` records

3. **`OCRPage` Model:**
   - Stores OCR results per page
   - Fields: id, document_id, page_number, text (redacted), page_layout (JSONB), text_tsv (for FTS)
   - `text_tsv` is auto-generated tsvector for full-text search

4. **`OCRJob` Model:**
   - Tracks OCR job status
   - Fields: id, document_id, status (enum), error, timestamps
   - Used for async processing (future enhancement)

---

#### `app/core/schemas.py`
**Purpose:** Pydantic models for API request/response validation

**What it does:**
- Defines data structures for API input/output
- Validates request data
- Serializes response data
- Provides type safety

**Key Schemas:**

1. **Request Schemas:**
   - `ParseOptions` - Options for `/parse` endpoint (detect_orientation, deskew, tables, kv, etc.)

2. **Response Schemas:**
   - `BoundingBox` - Coordinates (x, y, width, height)
   - `Word` - Word with bbox and confidence
   - `Line` - Line containing words
   - `Block` - Text block containing lines
   - `TableCell` - Table cell with position
   - `Table` - Detected table structure
   - `KeyValuePair` - Extracted key-value pairs
   - `PageLayout` - Complete page layout (blocks, tables, kv_pairs)
   - `PageResult` - OCR result for one page
   - `ParseResponse` - Response from `/parse` endpoint
   - `DocumentResponse` - Response from `/documents/{id}`
   - `SearchResponse` - Response from `/search`
   - `AadhaarExtract` - Aadhaar-specific fields
   - `AadhaarResponse` - Aadhaar extraction response

---

#### `app/core/crud.py`
**Purpose:** Database CRUD (Create, Read, Update, Delete) operations

**What it does:**
- Provides functions to interact with database
- Abstracts SQLAlchemy queries
- Handles database transactions

**Key Functions:**
- `create_document()` - Create new document record
- `create_ocr_page()` - Create OCR page record
- `create_ocr_job()` - Create job tracking record
- `get_document()` - Get document by ID
- `get_document_with_pages()` - Get document with all pages
- `search_documents()` - Full-text search using PostgreSQL FTS
- `update_job_status()` - Update job status (PENDING → PROCESSING → DONE/FAILED)

**Important:** `search_documents()` uses PostgreSQL `tsvector` for fast full-text search

---

#### `app/core/utils.py`
**Purpose:** Utility functions (hashing, logging)

**What it does:**
- Provides helper functions used across the application
- Configures logging
- File hashing utilities

**Functions:**
- `compute_file_hash()` - Calculate SHA256 hash of file
- `get_logger()` - Get logger instance for a module

---

#### `app/core/init_db.py`
**Purpose:** Database initialization script

**What it does:**
- Creates all database tables using SQLAlchemy
- Can be run standalone: `python -m app.core.init_db`

**Usage:** Run once to create tables, then use migrations for schema changes

---

### 🛣️ **Routes Module** (`app/routes/`)

#### `app/routes/ocr_routes.py`
**Purpose:** Main OCR API endpoints

**What it does:**
- Defines all OCR-related HTTP endpoints
- Handles file uploads and processing
- Manages API authentication
- Coordinates OCR pipeline execution

**Endpoints:**

1. **`POST /api/parse`**
   - Upload and parse image/PDF
   - Accepts: file, languages, options (JSON)
   - Returns: document_id, pages with text/layout, artifact URLs
   - Flow:
     1. Verify API key
     2. Parse options JSON
     3. Save uploaded file
     4. Create document and job records
     5. Process file (image or PDF)
     6. Apply redaction
     7. Save pages to database
     8. Generate artifacts (hOCR/PDF) if requested
     9. Update job status
     10. Return response

2. **`GET /api/documents/{document_id}`**
   - Get document with all pages
   - Returns: metadata, pages, artifact URLs

3. **`GET /api/search?q={query}`**
   - Full-text search across documents
   - Uses PostgreSQL FTS
   - Returns: document_id, page_number, snippet

4. **`GET /api/documents/{document_id}/hocr`**
   - Download hOCR artifact
   - Returns: XML file

5. **`GET /api/documents/{document_id}/pdf`**
   - Download searchable PDF artifact
   - Returns: PDF file

**Key Features:**
- API key authentication (optional)
- Error handling with full traceback logging
- Transaction management (rollback on errors)

---

#### `app/routes/aadhaar_routes.py`
**Purpose:** Aadhaar-specific extraction endpoint (optional)

**What it does:**
- Extracts Aadhaar-specific fields from documents
- Uses regex patterns to find masked Aadhaar, name, DOB, gender
- Returns structured Aadhaar data

**Endpoint:**
- `GET /api/documents/{document_id}/aadhaar` - Extract Aadhaar fields

**Note:** This is a simplified extraction - could be enhanced with ML models

---

### 👁️ **Vision Module** (`app/vision/`) - OCR Pipeline

#### `app/vision/pipeline.py`
**Purpose:** Main OCR pipeline orchestrator

**What it does:**
- Coordinates the entire OCR processing flow
- Calls preprocessing, OCR, layout extraction, table detection, KV extraction, redaction
- Handles both images and PDFs

**Key Functions:**

1. **`parse_image(image, options, patterns)`**
   - Processes a single image
   - Flow:
     1. Preprocess image (orientation, deskew, denoise, threshold)
     2. Run OCR (TSV extraction, text extraction)
     3. Build layout structure (blocks/lines/words)
     4. Detect tables (if enabled)
     5. Extract key-value pairs (if enabled)
     6. Apply redaction (if enabled)
     7. Return PageResult

2. **`parse_pdf(pdf_path, options, patterns)`**
   - Processes PDF file
   - Checks if PDF has text layer
   - If text layer exists: extract text directly (faster)
   - If no text layer: convert to images and OCR each page

---

#### `app/vision/preproc.py`
**Purpose:** Image preprocessing functions

**What it does:**
- Prepares images for better OCR accuracy
- Applies various image enhancement techniques

**Functions:**

1. **`detect_orientation(image)`**
   - Uses Tesseract OSD (Orientation and Script Detection)
   - Returns rotation angle (0, 90, 180, 270)

2. **`rotate_image(image, angle)`**
   - Rotates image to correct orientation

3. **`deskew_image(image)`**
   - Corrects skewed/scanned documents
   - Uses Hough transform to detect lines
   - Calculates skew angle and rotates

4. **`denoise_image(image)`**
   - Removes noise using Non-local Means denoising
   - Improves OCR accuracy on noisy images

5. **`adaptive_threshold(image)`**
   - Converts to binary (black/white)
   - Uses adaptive thresholding for better text contrast

6. **`preprocess_image(image, ...)`**
   - Main preprocessing pipeline
   - Applies all preprocessing steps in sequence

---

#### `app/vision/ocr_engine.py`
**Purpose:** PyTesseract wrapper functions

**What it does:**
- Wraps PyTesseract calls
- Configures Tesseract path and TESSDATA_PREFIX
- Provides clean interface for OCR operations

**Functions:**

1. **`image_to_tsv(image, lang, psm)`**
   - Extracts TSV (Tab-Separated Values) data
   - Returns structured data with word positions, confidence scores
   - Used for layout extraction

2. **`image_to_hocr(image, lang, psm)`**
   - Generates hOCR XML
   - Preserves layout information in HTML format

3. **`image_to_pdf(image, lang, psm)`**
   - Generates searchable PDF
   - Embeds OCR text as invisible layer

4. **`image_to_text(image, lang, psm)`**
   - Extracts plain text
   - Simple text extraction without structure

**Configuration:**
- Auto-detects Tesseract in common Windows locations
- Sets TESSDATA_PREFIX for language files
- Handles missing Tesseract gracefully

---

#### `app/vision/layout.py`
**Purpose:** Converts TSV data to structured layout

**What it does:**
- Groups TSV entries into hierarchical structure
- Creates blocks → lines → words hierarchy
- Calculates bounding boxes for each level

**Function:**
- `tsv_to_layout(tsv_data)` - Converts TSV to PageLayout structure

**Output Structure:**
```
PageLayout
  ├── blocks[] (text blocks)
  │   ├── lines[] (text lines)
  │   │   ├── words[] (individual words)
  │   │   │   ├── text
  │   │   │   ├── bbox (x, y, width, height)
  │   │   │   └── confidence
  │   │   └── bbox (line bounding box)
  │   └── bbox (block bounding box)
  ├── tables[] (detected tables)
  └── kv_pairs[] (key-value pairs)
```

---

#### `app/vision/table_detector.py`
**Purpose:** Table detection using OpenCV

**What it does:**
- Detects table structures in images
- Uses morphological operations and Hough transform
- Identifies grid lines and cells

**Function:**
- `detect_tables(image)` - Returns list of Table objects with cells

**Note:** Currently simplified - cell text extraction would need per-cell OCR

---

#### `app/vision/kv_extractor.py`
**Purpose:** Key-value pair extraction

**What it does:**
- Extracts structured key-value pairs from text
- Uses heuristics (colon-separated, next-line patterns)
- Identifies common patterns (Name:, Email:, etc.)

**Function:**
- `extract_kv_pairs(tsv_data, layout)` - Returns list of KeyValuePair objects

**Strategies:**
1. Same-line pairs: "Name: John Doe"
2. Next-line pairs: "Name:" on one line, "John Doe" on next

---

#### `app/vision/redaction.py`
**Purpose:** PII redaction/masking

**What it does:**
- Masks sensitive information before storage
- Supports multiple PII types
- Uses regex patterns and validation

**Functions:**

1. **`verhoeff_check(digits)`**
   - Validates Aadhaar numbers using Verhoeff algorithm
   - Ensures only valid Aadhaar numbers are masked

2. **`mask_aadhaar(text)`**
   - Masks Aadhaar: `1234-5678-9012` → `XXXX-XXXX-9012`
   - Preserves last 4 digits for validation

3. **`mask_pan(text)`**
   - Masks PAN: `ABCDE1234F` → `ABCDE####F`

4. **`mask_email(text)`**
   - Masks email: `user@example.com` → `u***@e***.com`

5. **`mask_phone(text)`**
   - Masks phone: `9876543210` → `9****43210`

6. **`redact_text(text, patterns)`**
   - Applies all specified redaction patterns

7. **`redact_layout(layout, patterns)`**
   - Redacts text in layout structure (recursively)

**Important:** Redaction happens BEFORE database storage - PII never stored in plain text

---

#### `app/vision/pdf_utils.py`
**Purpose:** PDF handling utilities

**What it does:**
- Detects if PDF has text layer
- Extracts text from PDFs with text layer
- Converts PDFs to images for OCR

**Functions:**

1. **`has_text_layer(pdf_path)`**
   - Checks if PDF has embedded text
   - Uses PyMuPDF (fitz) to check
   - Returns True if text layer exists

2. **`extract_text_from_pdf(pdf_path)`**
   - Extracts text directly from PDF
   - Returns list of strings (one per page)
   - Much faster than OCR

3. **`pdf_to_images(pdf_path, dpi)`**
   - Converts PDF pages to PIL Images
   - Uses pdf2image library
   - Requires Poppler

4. **`get_pdf_page_count(pdf_path)`**
   - Gets number of pages in PDF

**Strategy:**
- If PDF has text layer → extract directly (fast)
- If no text layer → convert to images → OCR (slower but accurate)

---

### 💾 **Storage Module** (`app/storage/`)

#### `app/storage/file_manager.py`
**Purpose:** File management for uploads and artifacts

**What it does:**
- Manages file storage in `media/` directory
- Handles uploads and generated artifacts
- Provides cleanup utilities

**Functions:**

1. **`save_upload(file_content, filename)`**
   - Saves uploaded file to `media/uploads/`
   - Generates unique filename to avoid collisions
   - Returns file path

2. **`save_artifact(file_content, artifact_type, document_id, page_number)`**
   - Saves artifacts (hOCR, PDF) to `media/artifacts/`
   - Naming: `doc_{id}_{type}` or `doc_{id}_page_{num}_{type}`
   - Returns file path

3. **`get_artifact_path(document_id, artifact_type, page_number)`**
   - Gets path to artifact if it exists
   - Returns None if not found

4. **`cleanup_upload(file_path)`**
   - Deletes uploaded file (after processing)

5. **`cleanup_artifacts(document_id)`**
   - Deletes all artifacts for a document

---

### 🔄 **Tasks Module** (`app/tasks/`)

#### `app/tasks/background.py`
**Purpose:** Placeholder for background task processing

**What it does:**
- Currently empty/placeholder
- Future: Will integrate Celery or RQ for async processing
- Currently all processing is synchronous

**Future Enhancement:**
- Move OCR processing to background workers
- Support job queuing
- Handle long-running tasks

---

### 🧪 **Tests** (`tests/`)

#### `tests/test_parse_api.py`
**Purpose:** API endpoint tests

**What it does:**
- Tests FastAPI endpoints
- Uses TestClient for HTTP testing
- Tests happy paths and error cases

#### `tests/test_redaction.py`
**Purpose:** Redaction functionality tests

**What it does:**
- Tests PII masking functions
- Verifies Aadhaar, PAN, email, phone redaction
- Tests Verhoeff algorithm

#### `tests/test_pdf_utils.py`
**Purpose:** PDF utility tests

**What it does:**
- Tests PDF text layer detection
- Tests PDF to image conversion
- Tests text extraction

---

### 📚 **Documentation** (`docs/`)

#### `docs/API.md`
**Purpose:** API documentation

**What it contains:**
- Endpoint descriptions
- Request/response examples
- Error codes
- Usage examples

#### `docs/ARCHITECTURE.md`
**Purpose:** Architecture documentation

**What it contains:**
- System architecture diagrams
- Component descriptions
- Data flow
- Design decisions

---

### 📦 **Configuration Files**

#### `requirements.txt`
**Purpose:** Python dependencies

**Key Dependencies:**
- `fastapi` - Web framework
- `uvicorn` - ASGI server
- `SQLAlchemy` - ORM
- `psycopg` - PostgreSQL driver
- `pytesseract` - Tesseract OCR wrapper
- `Pillow` - Image processing
- `opencv-python` - Computer vision
- `pdf2image` - PDF to image conversion
- `PyMuPDF` - PDF text extraction
- `pydantic` - Data validation

#### `.env` (not in repo)
**Purpose:** Environment variables

**Contains:**
- Database connection string
- Tesseract path
- API keys
- Configuration settings

#### `run.ps1`
**Purpose:** Windows startup script

**What it does:**
- Activates virtual environment
- Checks for .env file
- Starts FastAPI server on port 8003

---

### 🔧 **Utility Scripts**

#### `migrations/init_schema.sql`
**Purpose:** Database schema initialization

**What it does:**
- Adds JSONB columns for page_layout and entities
- Creates tsvector column for full-text search
- Creates indexes for performance

#### `install_telugu_tessdata.ps1`
**Purpose:** Install Telugu language data

**What it does:**
- Downloads tel.traineddata from GitHub
- Saves to tessdata directory
- Verifies installation

#### `verify_tesseract_setup.ps1`
**Purpose:** Verify Tesseract configuration

**What it does:**
- Checks Tesseract installation
- Verifies language files
- Tests language detection

#### `test_endpoints.ps1` / `test_endpoints.sh`
**Purpose:** API testing scripts

**What it does:**
- Tests all API endpoints
- Provides curl commands
- Verifies responses

---

## 🔄 **Data Flow**

### Request Flow (POST /api/parse):

```
1. Client uploads file
   ↓
2. ocr_routes.py receives request
   ↓
3. Verify API key
   ↓
4. Save file to media/uploads/
   ↓
5. Create Document and OCRJob records
   ↓
6. pipeline.py processes file
   ├── If PDF: pdf_utils.py checks text layer
   │   ├── Has text: extract directly
   │   └── No text: convert to images
   └── preproc.py preprocesses image
       ├── detect_orientation()
       ├── deskew_image()
       ├── denoise_image()
       └── adaptive_threshold()
   ↓
7. ocr_engine.py runs OCR
   ├── image_to_tsv() - structured data
   └── image_to_text() - plain text
   ↓
8. layout.py builds structure
   ├── tsv_to_layout() - blocks/lines/words
   ├── table_detector.py - tables (if enabled)
   └── kv_extractor.py - key-value pairs (if enabled)
   ↓
9. redaction.py masks PII
   ├── redact_text() - mask text
   └── redact_layout() - mask layout
   ↓
10. crud.py saves to database
    ├── create_ocr_page() - save each page
    └── update_job_status() - mark as DONE
    ↓
11. Generate artifacts (if requested)
    ├── image_to_hocr() - hOCR XML
    └── image_to_pdf() - searchable PDF
    ↓
12. Return response to client
```

---

## 🗄️ **Database Schema**

### Tables:

1. **`documents`**
   - Stores document metadata
   - Has JSONB `entities` column for extracted entities

2. **`ocr_pages`**
   - Stores OCR results per page
   - Has JSONB `page_layout` column for structure
   - Has `text_tsv` tsvector column (auto-generated) for FTS

3. **`ocr_jobs`**
   - Tracks job status
   - Uses enum type for status

---

## 🔐 **Security Features**

1. **PII Redaction:**
   - All PII masked before database storage
   - Configurable patterns
   - Verhoeff validation for Aadhaar

2. **API Key Authentication:**
   - Optional API key check
   - Header: `x-api-key`

3. **File Management:**
   - Uploads stored temporarily
   - Artifacts stored securely
   - Cleanup utilities available

---

## 🚀 **How to Use**

1. **Start Server:**
   ```powershell
   .\run.ps1
   # Or:
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8003
   ```

2. **Parse Document:**
   ```powershell
   curl -X POST http://127.0.0.1:8003/api/parse \
     -H "x-api-key: dev-local-key" \
     -F "file=@document.pdf" \
     -F "languages=eng+tel" \
     -F 'options={"tables":"auto","kv":true}'
   ```

3. **Get Document:**
   ```powershell
   curl http://127.0.0.1:8003/api/documents/1
   ```

4. **Search:**
   ```powershell
   curl http://127.0.0.1:8003/api/search?q=search+term
   ```

---

## 📝 **Summary**

This OCR service is a **complete, production-ready microservice** that:
- ✅ Processes images and PDFs
- ✅ Extracts structured data (text, layout, tables, KV pairs)
- ✅ Applies privacy-first redaction
- ✅ Stores results in PostgreSQL
- ✅ Provides full-text search
- ✅ Supports multiple languages
- ✅ Generates artifacts (hOCR, PDF)
- ✅ Has comprehensive error handling
- ✅ Includes tests and documentation

The architecture is **modular, maintainable, and extensible** - each module has a clear responsibility and can be enhanced independently.


