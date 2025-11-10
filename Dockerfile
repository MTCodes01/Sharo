# Dockerfile for a Python REST API using uvicorn
FROM python:3.11-slim

WORKDIR /app

# Install dependencies (create requirements.txt with fastapi/uvicorn or your deps)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app source
COPY . .

EXPOSE 8000

# Command to run (as requested)
CMD ["uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000", "--reload"]