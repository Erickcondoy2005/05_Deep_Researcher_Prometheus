#!/bin/bash
# PROMETHEUS v3.0 - Setup Script (Git Bash)
# Ejecutar desde: 02_Code/05_Deep_Researcher_Prometheus/

set -e  # Exit on error

echo "🔥 PROMETHEUS v3.0 - Setup Script"
echo "=================================="

# Verificar que estamos en el directorio correcto
if [ ! -f "pyproject.toml" ]; then
    echo "❌ Error: Ejecuta este script desde 02_Code/05_Deep_Researcher_Prometheus/"
    exit 1
fi

# 1. Crear entorno virtual si no existe
if [ ! -d ".venv" ]; then
    echo "📦 Creating virtual environment..."
    python -m venv .venv
else
    echo "✅ Virtual environment already exists"
fi

# 2. Activar entorno
echo "🔧 Activating virtual environment..."
source .venv/Scripts/activate

# 3. Actualizar pip
echo "⬆️ Upgrading pip..."
python -m pip install --upgrade pip

# 4. Instalar pip-tools
echo "🛠️ Installing pip-tools..."
pip install pip-tools

# 5. Compilar requirements
echo "📋 Compiling requirements..."
pip-compile requirements.in --output-file=requirements.txt --generate-hashes

# 6. Sincronizar dependencias
echo "📥 Installing dependencies..."
pip-sync requirements.txt

# 7. Instalar proyecto en modo editable
echo "📦 Installing prometheus package..."
pip install -e .

# 8. Instalar playwright
echo "🎭 Installing Playwright browsers..."
playwright install chromium

# 9. Setup pre-commit hooks
echo "🪝 Setting up pre-commit hooks..."
pip install pre-commit
pre-commit install
pre-commit install --hook-type commit-msg

# 10. Generar .env si no existe
if [ ! -f ".env" ]; then
    echo "⚙️ Creating .env from template..."
    cp .env.template .env
    echo "⚠️ IMPORTANT: Edit .env with your configuration!"
else
    echo "✅ .env already exists"
fi

# 11. Crear directorios necesarios
echo "📁 Creating directories..."
mkdir -p 01_Data/01_Raw
mkdir -p 01_Data/02_Intermediate
mkdir -p 01_Data/03_Processed
mkdir -p 03_Output
mkdir -p 04_Tests

# 12. Crear estructura en Knowledge Base
echo "📚 Creating Knowledge Base structure..."
mkdir -p "d:/01_Capital_Workstation/06_Knowledge_Base/Reference/Incoming"
mkdir -p "d:/01_Capital_Workstation/06_Knowledge_Base/Reference/Papers"
mkdir -p "d:/01_Capital_Workstation/06_Knowledge_Base/Reference/Books"
mkdir -p "d:/01_Capital_Workstation/06_Knowledge_Base/Reference/Intelligence"

# 13. Inicializar base de datos
echo "🗄️ Initializing database..."
python -c "
import asyncio
from prometheus import db_manager, setup_logging

async def init():
    setup_logging()
    await db_manager.initialize()
    print('✅ Database initialized')
    await db_manager.close()

asyncio.run(init())
"

echo ""
echo "✅ Setup complete!"
echo ""
echo "📝 Next steps:"
echo "   1. Edit .env with your configuration"
echo "   2. Run example: python 02_Scripts/example_basic_download.py"
echo "   3. View stats: python 02_Scripts/view_stats.py"
echo ""
echo "🔥 PROMETHEUS v3.0 is ready to hunt!"
