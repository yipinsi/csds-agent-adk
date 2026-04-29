FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (better layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Make the startup script executable
RUN chmod +x run_server.sh

EXPOSE 8080

# Use run_server.sh which starts sub-agent servers then the main server
CMD ["./run_server.sh"]