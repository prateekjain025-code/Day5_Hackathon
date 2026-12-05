FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 HF_HOME=/opt/hf PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt
# bake the embedding model into the image (no cold download in Azure Container Apps)
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-base-en-v1.5')"
COPY src ./src
COPY data/make_sample.py ./data/make_sample.py
COPY eval ./eval
COPY docs ./docs
COPY tests/red_team ./tests/red_team
# build corpus + graph snapshots at image build time (local blob store); swap to AzureBlobStore via env in prod
RUN python data/make_sample.py && python -m src.ingestion.run
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request as u;u.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
