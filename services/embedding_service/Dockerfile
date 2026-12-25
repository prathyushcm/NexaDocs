FROM python:3.12-slim

ARG EMBEDDING_BACKEND=onnxruntime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EMBEDDING_BACKEND=${EMBEDDING_BACKEND} \
    EMBEDDING_MODEL_CACHE_DIR=/app/model_cache \
    EMBEDDING_MICRO_BATCH_SIZE=8 \
    EMBEDDING_MAX_SEQ_LENGTH=256 \
    EMBEDDING_INTRA_OP_THREADS=1 \
    EMBEDDING_INTER_OP_THREADS=1 \
    EMBEDDING_ORT_ENABLE_ARENA=false \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    PORT=7860

WORKDIR /app

COPY requirements-pytorch.txt requirements-onnx.txt download_onnx_model.py ./

RUN if [ "$EMBEDDING_BACKEND" = "onnxruntime" ]; then \
      pip install --no-cache-dir -r requirements-onnx.txt \
      && python download_onnx_model.py; \
    else \
      pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
      && pip install --no-cache-dir -r requirements-pytorch.txt; \
    fi

COPY main.py ./

# Run as non-root user (UID 1000 matches container platform conventions)
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; p = os.getenv('PORT', '7860'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=4).read()" || exit 1

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
