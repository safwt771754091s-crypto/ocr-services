# PowerShell script to update Tesseract path in .env file
# Run this script to set the correct Tesseract path

$tesseractPath = "C:\Users\Sarvani.Guttikonda\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"

# Check if path exists
if (Test-Path $tesseractPath) {
    Write-Host "✅ Tesseract found at: $tesseractPath" -ForegroundColor Green
    
    # Read .env file if it exists
    $envFile = ".env"
    if (Test-Path $envFile) {
        Write-Host "Updating .env file..." -ForegroundColor Yellow
        
        # Read current content
        $content = Get-Content $envFile -Raw
        
        # Escape backslashes for .env file
        $escapedPath = $tesseractPath -replace '\\', '\\'
        
        # Update or add TESSERACT_CMD
        if ($content -match "TESSERACT_CMD=") {
            # Replace existing line
            $content = $content -replace "TESSERACT_CMD=.*", "TESSERACT_CMD=$tesseractPath"
            Write-Host "✅ Updated existing TESSERACT_CMD" -ForegroundColor Green
        } else {
            # Add new line
            $content += "`nTESSERACT_CMD=$tesseractPath`n"
            Write-Host "✅ Added TESSERACT_CMD" -ForegroundColor Green
        }
        
        # Write back to file
        Set-Content -Path $envFile -Value $content -NoNewline
        Write-Host "✅ .env file updated successfully!" -ForegroundColor Green
    } else {
        Write-Host "⚠️  .env file not found. Creating new one..." -ForegroundColor Yellow
        
        # Create new .env file with Tesseract path
        $envContent = @"
# Database Configuration
DATABASE_URL=postgresql+psycopg://postgres:CHANGE_ME_LOCAL@localhost:5432/ocrdb

# OCR Engine Paths (Windows)
TESSERACT_CMD=$tesseractPath

# Poppler Path (for PDF to image conversion)
POPPLER_PATH=C:\tools\poppler-24.08.0\Library\bin

# Storage Directory
MEDIA_DIR=./media

# Security - API Key (Optional)
API_KEY=CHANGE_ME_DEV_KEY

# Redaction Settings
REDACT_DEFAULT=true
REDACT_PATTERNS=aadhaar,pan,email,phone
"@
        Set-Content -Path $envFile -Value $envContent
        Write-Host "✅ Created .env file with Tesseract path!" -ForegroundColor Green
    }
} else {
    Write-Host "❌ Tesseract not found at: $tesseractPath" -ForegroundColor Red
    Write-Host "Please check the path and update it in this script." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "1. Restart your FastAPI server" -ForegroundColor White
Write-Host "2. Test the API again" -ForegroundColor White

