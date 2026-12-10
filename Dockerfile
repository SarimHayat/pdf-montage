FROM python:3.12-slim

# LibreOffice (Office -> PDF), Ghostscript (PDF/A), Chromium (HTML -> PDF) and fonts.
# fonts-crosextra-carlito = Calibri metric clone, fonts-liberation = Arial/Times,
# fonts-crosextra-caladea = Cambria clone.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-impress libreoffice-writer libreoffice-calc libreoffice-java-common default-jre-headless \
        ghostscript chromium \
        fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation \
        fonts-dejavu fonts-noto-core fonts-noto-cjk fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

# Run as non-root (Hugging Face Spaces run containers as user 1000)
RUN useradd -m -u 1000 runner
USER runner
ENV HOME=/home/runner \
    PORT=7860 \
    HTML_TOOL=off

EXPOSE 7860
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
