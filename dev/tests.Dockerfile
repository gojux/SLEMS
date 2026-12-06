FROM ghcr.io/home-assistant/home-assistant:2026.12.0

RUN pip install --no-cache-dir pytest pytest-asyncio pytest-cov
