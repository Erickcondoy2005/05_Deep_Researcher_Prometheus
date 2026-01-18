"""
PROMETHEUS v3.0 - Basic Smoke Test
Validar que todos los componentes core funcionan correctamente
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from prometheus import (
    DownloadStatus,
    config,
    db_manager,
    get_logger,
    setup_logging,
)

logger = get_logger(__name__)


async def test_database_init():
    """Test 1: Database initialization."""
    logger.info("TEST 1: Database Initialization")

    try:
        await db_manager.initialize()
        logger.info("✅ Database initialized successfully")
        return True
    except Exception as e:
        logger.error("❌ Database initialization failed", error=str(e))
        return False


async def test_hunting_log_crud():
    """Test 2: CRUD operations on hunting_log."""
    logger.info("TEST 2: Hunting Log CRUD")

    try:
        # Create
        log_entry = await db_manager.create_hunt_log(
            url="https://example.com/test.pdf", doi="10.1234/test.001", title="Test Paper"
        )
        assert log_entry.id is not None
        logger.info("✅ Created log entry", log_id=log_entry.id)

        # Read
        fetched = await db_manager.get_hunt_log(log_entry.id)
        assert fetched is not None
        assert fetched.url == "https://example.com/test.pdf"
        logger.info("✅ Read log entry", log_id=fetched.id)

        # Update
        await db_manager.update_hunt_log(log_entry.id, status=DownloadStatus.SUCCESS, file_path="/test/path.pdf")
        updated = await db_manager.get_hunt_log(log_entry.id)
        assert updated.status == DownloadStatus.SUCCESS
        logger.info("✅ Updated log entry", log_id=updated.id)

        return True
    except Exception as e:
        logger.error("❌ Hunting log CRUD failed", error=str(e), exc_info=True)
        return False


async def test_circuit_breaker():
    """Test 3: Circuit breaker logic."""
    logger.info("TEST 3: Circuit Breaker")

    try:
        source = "test_source"

        # Record successes (should keep circuit closed)
        await db_manager.record_circuit_success(source)
        state = await db_manager.get_circuit_state(source)
        assert state.is_open is False
        logger.info("✅ Circuit closed after success")

        # Record failures
        for i in range(config.circuit_breaker_failure_threshold):
            await db_manager.record_circuit_failure(source)

        state = await db_manager.get_circuit_state(source)
        assert state.is_open is True
        logger.info("✅ Circuit opened after threshold failures")

        # Reset
        await db_manager.record_circuit_success(source)
        state = await db_manager.get_circuit_state(source)
        assert state.is_open is False
        logger.info("✅ Circuit closed after manual reset")

        return True
    except Exception as e:
        logger.error("❌ Circuit breaker test failed", error=str(e), exc_info=True)
        return False


async def test_daily_quota():
    """Test 4: Daily quota management."""
    logger.info("TEST 4: Daily Quota")

    try:
        # Get today's quota
        quota = await db_manager.get_today_quota()
        initial_count = quota.downloads_count
        logger.info("✅ Fetched today's quota", count=initial_count)

        # Increment
        success = await db_manager.increment_daily_quota()
        assert success is True

        quota = await db_manager.get_today_quota()
        assert quota.downloads_count == initial_count + 1
        logger.info("✅ Quota incremented", new_count=quota.downloads_count)

        return True
    except Exception as e:
        logger.error("❌ Daily quota test failed", error=str(e), exc_info=True)
        return False


async def test_stats():
    """Test 5: Stats generation."""
    logger.info("TEST 5: Stats Generation")

    try:
        stats = await db_manager.get_stats()

        assert "total_downloads" in stats
        assert "success_rate" in stats
        assert "today_quota_used" in stats

        logger.info("✅ Stats generated successfully", **stats)
        return True
    except Exception as e:
        logger.error("❌ Stats generation failed", error=str(e), exc_info=True)
        return False


async def test_config():
    """Test 6: Configuration validation."""
    logger.info("TEST 6: Configuration Validation")

    try:
        # Verify critical configs
        assert config.max_downloads_per_day > 0
        assert config.max_concurrent_downloads > 0
        assert config.circuit_breaker_failure_threshold > 0
        assert len(config.supported_languages) > 0

        # Verify paths
        assert config.incoming_dir.parent.exists()

        logger.info(
            "✅ Configuration valid",
            max_downloads=config.max_downloads_per_day,
            max_concurrent=config.max_concurrent_downloads,
        )
        return True
    except Exception as e:
        logger.error("❌ Configuration validation failed", error=str(e), exc_info=True)
        return False


async def main():
    """Run all tests."""

    print("\n" + "=" * 60)
    print("🔥 PROMETHEUS v3.0 - SMOKE TEST SUITE")
    print("=" * 60 + "\n")

    setup_logging()
    config.ensure_directories()

    tests = [
        ("Database Init", test_database_init),
        ("Hunting Log CRUD", test_hunting_log_crud),
        ("Circuit Breaker", test_circuit_breaker),
        ("Daily Quota", test_daily_quota),
        ("Stats Generation", test_stats),
        ("Configuration", test_config),
    ]

    results = []

    for test_name, test_func in tests:
        try:
            result = await test_func()
            results.append((test_name, result))
        except Exception as e:
            logger.error(f"Test '{test_name}' crashed", error=str(e), exc_info=True)
            results.append((test_name, False))

        print()  # Blank line between tests

    # Cleanup
    await db_manager.close()

    # Summary
    print("\n" + "=" * 60)
    print("📊 TEST SUMMARY")
    print("=" * 60)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status:10} | {test_name}")

    print("-" * 60)
    print(f"TOTAL: {passed}/{total} passed ({passed / total * 100:.1f}%)")
    print("=" * 60 + "\n")

    if passed == total:
        print("🎉 ALL TESTS PASSED - PROMETHEUS IS READY!")
        return 0
    else:
        print("⚠️ SOME TESTS FAILED - CHECK LOGS")
        return 1


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n⚠️ Tests interrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        sys.exit(1)
