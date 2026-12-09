FROM ghcr.io/home-assistant/home-assistant:2026.12.1

RUN pip install --no-cache-dir pytest pytest-asyncio pytest-cov
