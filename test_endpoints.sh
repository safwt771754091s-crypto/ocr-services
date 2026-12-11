#!/bin/bash
# OCR Service API Test Script
# Make sure your server is running at http://127.0.0.1:8003

BASE_URL="http://127.0.0.1:8003"
# API_KEYS holds "tenant:key" pairs; the header takes the key half only.
# The fallback is the documented local development value, never a real one.
API_KEYS="${API_KEYS:-court-a:dev-local-key}"
API_KEY="${API_KEYS%%,*}"   # first pair
API_KEY="${API_KEY##*:}"    # drop the tenant prefix

echo "=========================================="
echo "OCR Service API Test Suite"
echo "=========================================="
echo ""

# 1. Health Check
echo "1. Testing Health Check (GET /health)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/health" \
  -H "Content-Type: application/json" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s | jq '.' 2>/dev/null || cat
echo ""
echo "✅ Expected: {\"status\": \"healthy\"}"
echo ""

# 2. Root endpoint
echo "2. Testing Root Endpoint (GET /)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/" \
  -H "Content-Type: application/json" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s | jq '.' 2>/dev/null || cat
echo ""
echo ""

# 3. Upload a sample image for OCR processing
echo "3. Testing OCR Parse (POST /api/parse)..."
echo "----------------------------------------"
echo "Note: Replace 'sample.jpg' with your actual image file path"
echo ""

# Save document_id from response
PARSE_RESPONSE=$(curl -X POST "${BASE_URL}/api/parse" \
  -H "x-api-key: ${API_KEY}" \
  -F "file=@sample.jpg" \
  -F "languages=eng" \
  -F 'options={"detect_orientation":true,"deskew":true,"tables":"auto","kv":true,"return_hocr":true,"return_pdf":true,"dpi":300,"psm":6}' \
  -w "\nHTTP Status: %{http_code}\n" \
  -s)

echo "$PARSE_RESPONSE" | jq '.' 2>/dev/null || echo "$PARSE_RESPONSE"
echo ""

# Extract document_id (requires jq)
DOCUMENT_ID=$(echo "$PARSE_RESPONSE" | jq -r '.document_id' 2>/dev/null)

if [ -z "$DOCUMENT_ID" ] || [ "$DOCUMENT_ID" = "null" ]; then
  echo "⚠️  Could not extract document_id. Please set DOCUMENT_ID manually:"
  echo "   export DOCUMENT_ID=1"
  read -p "Enter document_id from above response: " DOCUMENT_ID
else
  echo "✅ Document ID extracted: $DOCUMENT_ID"
fi
echo ""

# 4. Retrieve processed document
echo "4. Testing Get Document (GET /api/documents/${DOCUMENT_ID})..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/api/documents/${DOCUMENT_ID}" \
  -H "Content-Type: application/json" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s | jq '.' 2>/dev/null || cat
echo ""
echo "✅ Expected: JSON with document metadata, pages, text, layout"
echo ""

# 5. Retrieve hOCR artifact
echo "5. Testing Get hOCR (GET /api/documents/${DOCUMENT_ID}/hocr)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/api/documents/${DOCUMENT_ID}/hocr" \
  -H "x-api-key: ${API_KEY}" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s -o "doc_${DOCUMENT_ID}.hocr" 2>&1 | head -1

if [ -f "doc_${DOCUMENT_ID}.hocr" ]; then
  echo "✅ hOCR file saved as: doc_${DOCUMENT_ID}.hocr"
  echo "   File size: $(wc -c < doc_${DOCUMENT_ID}.hocr) bytes"
else
  echo "⚠️  hOCR artifact not found (may not have been generated)"
fi
echo ""

# 6. Retrieve PDF artifact
echo "6. Testing Get PDF (GET /api/documents/${DOCUMENT_ID}/pdf)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/api/documents/${DOCUMENT_ID}/pdf" \
  -H "x-api-key: ${API_KEY}" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s -o "doc_${DOCUMENT_ID}.pdf" 2>&1 | head -1

if [ -f "doc_${DOCUMENT_ID}.pdf" ]; then
  echo "✅ PDF file saved as: doc_${DOCUMENT_ID}.pdf"
  echo "   File size: $(wc -c < doc_${DOCUMENT_ID}.pdf) bytes"
else
  echo "⚠️  PDF artifact not found (may not have been generated)"
fi
echo ""

# 7. Test Search
echo "7. Testing Search (GET /api/search?q=test)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/api/search?q=test" \
  -H "Content-Type: application/json" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s | jq '.' 2>/dev/null || cat
echo ""
echo "✅ Expected: JSON with search results array"
echo ""

# 8. Test Aadhaar extraction (optional)
echo "8. Testing Aadhaar Extraction (GET /api/documents/${DOCUMENT_ID}/aadhaar)..."
echo "----------------------------------------"
curl -X GET "${BASE_URL}/api/documents/${DOCUMENT_ID}/aadhaar" \
  -H "Content-Type: application/json" \
  -w "\nHTTP Status: %{http_code}\n" \
  -s | jq '.' 2>/dev/null || cat
echo ""
echo "✅ Expected: JSON with Aadhaar-specific extracted fields"
echo ""

echo "=========================================="
echo "Test Suite Complete!"
echo "=========================================="

