
FROM python:3.12-slim

# Upgrade system packages to address vulnerabilities
RUN apt-get update && apt-get upgrade -y && apt-get clean

# Set working directory
WORKDIR /app

# Install Poetry
RUN pip3 install poetry

# Configure Poetry to use in-project virtualenv
RUN poetry config virtualenvs.create false

# Copy dependency files and install dependencies
COPY pyproject.toml poetry.lock ./

RUN poetry install --no-root \
	&& ls -l /app

# Copy the rest of the code
COPY . .

# Set the virtual environment in the PATH
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8080

CMD ["poetry", "run", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]