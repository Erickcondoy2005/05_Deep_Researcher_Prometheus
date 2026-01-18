# PROMETHEUS v3.0 - Setup Script (PowerShell)
# Ejecutar desde: 02_Code\05_Deep_Researcher_Prometheus\
# USO: Para instalación inicial SOLO. Desarrollo debe usar Git Bash.

Write-Host "🔥 PROMETHEUS v3.0 - Setup Script (PowerShell)" -ForegroundColor Cyan
Write-Host "=" * 50

# Verificar ubicación
if (-not (Test-Path "pyproject.toml")) {
    Write-Host "❌ Error: Ejecuta este script desde 02_Code\05_Deep_Researcher_Prometheus\" -ForegroundColor Red
    exit 1
}

# 1. Crear entorno virtual
if (-not (Test-Path ".venv")) {
    Write-Host "📦 Creating virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
}
else {
    Write-Host "✅ Virtual environment exists" -ForegroundColor Green
}

# 2. Activar entorno
Write-Host "🔧 Activating virtual environment..." -ForegroundColor Yellow
& ".venv\Scripts\Activate.ps1"

# 3. Actualizar pip
Write-Host "⬆️ Upgrading pip..." -ForegroundColor Yellow
python -m pip install --upgrade pip

# 4. Instalar pip-tools
Write-Host "🛠️ Installing pip-tools..." -ForegroundColor Yellow
pip install pip-tools

# 5. Compilar requirements
Write-Host "📋 Compiling requirements..." -ForegroundColor Yellow
pip-compile requirements.in --output-file=requirements.txt --generate-hashes

# 6. Sincronizar dependencias
Write-Host "📥 Installing dependencies..." -ForegroundColor Yellow
pip-sync requirements.txt

# 7. Instalar proyecto
Write-Host "📦 Installing prometheus package..." -ForegroundColor Yellow
pip install -e .

# 8. Instalar playwright
Write-Host "🎭 Installing Playwright browsers..." -ForegroundColor Yellow
playwright install chromium

# 9. Setup pre-commit
Write-Host "🪝 Setting up pre-commit hooks..." -ForegroundColor Yellow
pip install pre-commit
pre-commit install
pre-commit install --hook-type commit-msg

# 10. Crear .env
if (-not (Test-Path ".env")) {
    Write-Host "⚙️ Creating .env from template..." -ForegroundColor Yellow
    Copy-Item ".env.template" ".env"
    Write-Host "⚠️ IMPORTANT: Edit .env with your configuration!" -ForegroundColor Yellow
}
else {
    Write-Host "✅ .env already exists" -ForegroundColor Green
}

# 11. Crear directorios
Write-Host "📁 Creating directories..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path "01_Data\01_Raw" | Out-Null
New-Item -ItemType Directory -Force -Path "01_Data\02_Intermediate" | Out-Null
New-Item -ItemType Directory -Force -Path "01_Data\03_Processed" | Out-Null
New-Item -ItemType Directory -Force -Path "03_Output" | Out-Null
New-Item -ItemType Directory -Force -Path "04_Tests" | Out-Null

# 12. Knowledge Base
Write-Host "📚 Creating Knowledge Base structure..." -ForegroundColor Yellow
$kbRoot = "d:\01_Capital_Workstation\06_Knowledge_Base\Reference"
New-Item -ItemType Directory -Force -Path "$kbRoot\Incoming" | Out-Null
New-Item -ItemType Directory -Force -Path "$kbRoot\Papers" | Out-Null
New-Item -ItemType Directory -Force -Path "$kbRoot\Books" | Out-Null
New-Item -ItemType Directory -Force -Path "$kbRoot\Intelligence" | Out-Null

# 13. Inicializar DB
Write-Host "🗄️ Initializing database..." -ForegroundColor Yellow
python -c @"
import asyncio
from prometheus import db_manager, setup_logging

async def init():
    setup_logging()
    await db_manager.initialize()
    print('✅ Database initialized')
    await db_manager.close()

asyncio.run(init())
"@

Write-Host ""
Write-Host "✅ Setup complete!" -ForegroundColor Green
Write-Host ""
Write-Host "📝 Next steps:" -ForegroundColor Cyan
Write-Host "   1. Edit .env with your configuration"
Write-Host "   2. Run example: python 02_Scripts\example_basic_download.py"
Write-Host "   3. View stats: python 02_Scripts\view_stats.py"
Write-Host ""
Write-Host "🔥 PROMETHEUS v3.0 is ready to hunt!" -ForegroundColor Cyan
