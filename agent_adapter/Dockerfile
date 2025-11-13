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

# Use gunicorn with proper configuration for Cloud Run
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 60 --access-logfile - --error-logfile - main:app