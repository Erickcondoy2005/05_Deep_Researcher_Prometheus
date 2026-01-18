# PROMETHEUS v3.0 - Quick Reference Card

> **One-page cheat sheet for daily operations**

---

## 🚀 Quick Start

```bash
# Setup (first time only)
cd d:/01_Capital_Workstation/02_Code/05_Deep_Researcher_Prometheus
bash setup.sh

# Activate environment
source .venv/Scripts/activate

# Run example
python 02_Scripts/example_basic_download.py

# View stats
python 02_Scripts/view_stats.py

# Run tests
python 04_Tests/test_smoke.py
```

---

## 📝 Configuration (.env)

```bash
# Essential settings
MAX_DOWNLOADS_PER_DAY=50
MAX_CONCURRENT_DOWNLOADS=5
CIRCUIT_BREAKER_FAILURE_THRESHOLD=3
SCIHUB_ENABLED=false  # Only enable if necessary
```

---

## 🐍 Python API

### Basic Download

```python
import asyncio
from prometheus import setup_logging, db_manager, hunter, DownloadTarget, SourceType

async def download_paper(url: str, doi: str = None):
    setup_logging()
    await db_manager.initialize()
    
    target = DownloadTarget(url=url, doi=doi, source_type=SourceType.ARXIV)
    result = await hunter.hunt(target)
    
    await db_manager.close()
    return result

# Usage
asyncio.run(download_paper("https://arxiv.org/pdf/2401.12345.pdf"))
```

### Batch Download

```python
targets = [
    DownloadTarget(url="https://arxiv.org/pdf/2401.00001.pdf"),
    DownloadTarget(url="https://arxiv.org/pdf/2401.00002.pdf"),
]

tasks = [hunter.hunt(t) for t in targets]
results = await asyncio.gather(*tasks)
```

### Check Stats

```python
stats = await db_manager.get_stats()
print(f"Success Rate: {stats['success_rate']}%")
```

---

## 🗄️ Database Queries

### Direct SQL (for advanced users)

```python
from sqlalchemy import select
from prometheus.models import HuntingLog

async with db_manager.session() as session:
    result = await session.execute(
        select(HuntingLog).where(HuntingLog.status == "SUCCESS")
    )
    logs = result.scalars().all()
```

---

## 🔍 Troubleshooting

### Issue: Database locked
**Solution:** Close all connections first
```python
await db_manager.close()
```

### Issue: Circuit breaker stuck open
**Solution:** Manual reset
```python
await db_manager.record_circuit_success("source_name")
```

### Issue: Quota exceeded
**Solution:** Check reset time or increase limit in `.env`
```python
quota = await db_manager.get_today_quota()
print(quota.downloads_count, quota.date)
```

---

## 📊 Monitoring

### Check Logs
```bash
tail -f d:/01_Capital_Workstation/03_Logs/05_Deep_Researcher/prometheus.log
```

### Check Database
```bash
sqlite3 01_Data/03_Processed/hunting_log.sqlite

sqlite> SELECT COUNT(*) FROM hunting_log WHERE status='SUCCESS';
sqlite> SELECT * FROM circuit_breaker_state;
sqlite> SELECT * FROM daily_quota ORDER BY date DESC LIMIT 1;
```

---

## 🔧 Maintenance

### Update Dependencies
```bash
pip-compile requirements.in --upgrade --output-file=requirements.txt --generate-hashes
pip-sync requirements.txt
```

### Backup Database
```bash
cp 01_Data/03_Processed/hunting_log.sqlite "01_Data/03_Processed/hunting_log_$(date +%Y%m%d).sqlite"
```

### Clean Old Logs
```bash
find d:/01_Capital_Workstation/03_Logs/05_Deep_Researcher -name "*.log" -mtime +30 -delete
```

---

## 🎯 Common Tasks

### Download from arXiv
```python
target = DownloadTarget(
    url="https://arxiv.org/pdf/2401.12345.pdf",
    doi="10.48550/arXiv.2401.12345",
    source_type=SourceType.ARXIV
)
```

### Download with metadata
```python
target = DownloadTarget(
    url="https://example.com/paper.pdf",
    doi="10.1234/example",
    title="Example Paper",
    source_type=SourceType.DIRECT,
    metadata={
        "authors": ["John Doe"],
        "publication_date": "2024-01-15"
    }
)
```

---

## 📁 Directory Structure

```
02_Code/05_Deep_Researcher_Prometheus/
├── prometheus/          # Core package
├── 01_Data/
│   └── 03_Processed/
│       └── hunting_log.sqlite  # Main DB
├── 02_Scripts/          # Examples
└── 04_Tests/            # Test suite

06_Knowledge_Base/Reference/
├── Incoming/            # Quarantine
├── Papers/              # Validated PDFs
├── Books/               # Technical books
└── Intelligence/        # Markdown articles
```

---

## 🔐 Security Reminders

- ❌ **NEVER** commit `.env` file
- ❌ **NEVER** commit `01_Data/` directory
- ✅ **ALWAYS** use `.env.template` for sharing config
- ✅ **ALWAYS** run `detect-secrets` before commit

---

## 📚 Full Documentation

- Main README: `README.md`
- Delivery Report: `d:/01_Capital_Workstation/05_Docs/PROMETHEUS_PHASE1_DELIVERY_20260118.md`
- Master Plan: `d:/01_Capital_Workstation/00_Admin/02_Plans/PLAN_DEEP_RESEARCHER.md`

---

**Version:** 3.0.0 (Phase 1)  
**Last Updated:** 2026-01-18
