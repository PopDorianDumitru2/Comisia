# Comisia — un singur serviciu: frontend static + API (stdlib only, fără pip).
# Cheile vin DOAR din variabilele de mediu ale platformei, niciodată în imagine.
FROM python:3.12-slim
RUN useradd --system --no-create-home comisia
WORKDIR /app
COPY requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt
COPY src ./src
COPY frontend ./frontend
COPY tools/give_sessions.py ./tools/give_sessions.py
ENV PYTHONPATH=/app/src \
    COMISIA_HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1
# Platforma poate suprascrie portul prin PORT; local rămâne 8765.
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD ["python3", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.getenv('PORT') or os.getenv('COMISIA_TOKEN_PORT') or '8765') + '/api/health', timeout=4)"]
# Discurile platformelor aparțin lui root: îi dăm registrul utilizatorului „comisia”,
# apoi serverul rulează fără drepturi de root. exec = primește direct SIGTERM.
CMD ["sh", "-ec", "if [ \"$(id -u)\" != 0 ]; then exec python3 -m comisia_live.token_server; fi; if [ -n \"$COMISIA_DATA_DIR\" ]; then mkdir -p \"$COMISIA_DATA_DIR\" && chown -R comisia:comisia \"$COMISIA_DATA_DIR\"; fi; exec setpriv --reuid=comisia --regid=comisia --clear-groups python3 -m comisia_live.token_server"]
