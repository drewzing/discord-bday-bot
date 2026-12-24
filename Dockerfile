FROM python:3.12-slim

LABEL org.opencontainers.image.source=https://github.com/drewzing/discord-bday-bot

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot/ ./bot/

CMD ["python", "-m", "bot.main"]
