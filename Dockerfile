FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY . .
ENV PORT=8090
EXPOSE 8090
CMD ["sh", "-c", "python3 backend/bot.py & exec python3 -m uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8090}"]
