# Dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY main.py .

# Expose port
EXPOSE 8080

# Use uvicorn with proper configuration for Cloud Run
CMD exec uvicorn main:app --host 0.0.0.0 --port $PORT --timeout-keep-alive 60 --log-level info