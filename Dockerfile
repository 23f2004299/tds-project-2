FROM mcr.microsoft.com/playwright/python:v1.44.0-jammy

# UID 1000 already exists in this base image. We will use it.
# Set working directory
WORKDIR /app

# Copy files and set ownership to UID 1000 (standard for HF Spaces)
COPY --chown=1000:1000 . /app

# Install requirements
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Install Playwright browsers (as root, so they are available globally)
RUN playwright install chromium

# Switch to the existing user (UID 1000)
USER 1000

# Set HOME to /app so local binaries/cache are accessible
ENV HOME=/app \
    PATH=/app/.local/bin:$PATH

# Expose the port
EXPOSE 7860

# Command to run the application
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7860"]
