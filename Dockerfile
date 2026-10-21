# Imagen unica de CommunityLab: sirve la API (FastAPI) o el panel HITL (Streamlit)
# segun el comando de arranque (ver scripts/azure_deploy.ps1).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY api ./api
COPY app ./app
COPY .streamlit ./.streamlit
COPY src ./src
COPY data ./data
COPY main.py .

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# Por defecto: API HTTP. El panel Streamlit sobreescribe el comando.
EXPOSE 8000 8501
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
