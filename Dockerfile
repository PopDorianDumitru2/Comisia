# Comisia — un singur serviciu: frontend static + API (stdlib only, fără pip).
# Cheile vin DOAR din variabilele de mediu ale platformei, niciodată în imagine.
FROM python:3.12-slim
WORKDIR /app
COPY src ./src
COPY frontend ./frontend
ENV PYTHONPATH=/app/src \
    COMISIA_HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1
# Platforma poate suprascrie portul prin PORT; local rămâne 8765.
EXPOSE 8765
CMD ["python3", "-m", "comisia_live.token_server"]
