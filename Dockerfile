FROM python:3.11-slim

# Create a non-root user (id 1000) for Hugging Face
RUN useradd -m -u 1000 user

WORKDIR /app

# Install system dependencies (must be done as root)
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy the entire project to preserve directory structure
# (.dockerignore will skip frontend, .git, etc.)
COPY --chown=user . .

# requirements.txt lives at the repo root
RUN pip install --no-cache-dir -r /app/requirements.txt
WORKDIR /app/backend

# Default port 7860 (Hugging Face convention). Render and most other
# hosts inject their own $PORT, which the CMD below honours.
ENV PORT=7860
EXPOSE 7860

# Switch to the non-root user for security
USER user

# main.py is in the current WORKDIR (/app/backend).
# Shell form so $PORT is expanded at runtime.
CMD uvicorn main:app --host 0.0.0.0 --port $PORT
