set shell := ["bash", "-uc"]

PY := "PYTHONPATH=src hv/bin/python"
TOKEN := "local-development-token-32-bytes"

default:
    @just --list

# Start MinIO + HydraDB. MinIO, not CLOUD_PROVIDER=local: on `local`, once the
# indexer publishes a generation, every later write to that cell fails forever.
up:
    mkdir -p .hydra/hydradb-data/cache .hydra/hydradb-data/icache .hydra/minio-data
    printf '%s\n' '{{TOKEN}}' > .hydra/hydradb-data/auth-token
    -docker network create hydranet
    -docker run -d --name minio --network hydranet -p 9000:9000 \
        -e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=minioadmin \
        -v "$PWD/.hydra/minio-data:/data" quay.io/minio/minio:latest server /data
    sleep 4
    -docker run --rm --network hydranet --entrypoint sh quay.io/minio/mc:latest -c \
        "mc alias set m http://minio:9000 minioadmin minioadmin && mc mb -p m/hydradb"
    -docker run -d --name hydradb --network hydranet --user "$(id -u):$(id -g)" \
        -p 7687:7687 -p 8443:8443 -p 9090:9090 -v "$PWD/.hydra/hydradb-data:/data" \
        -e CLOUD_PROVIDER=aws -e AWS_BUCKET=hydradb -e AWS_ENDPOINT=http://minio:9000 \
        -e AWS_REGION=us-east-1 -e AWS_ACCESS_KEY_ID=minioadmin \
        -e AWS_SECRET_ACCESS_KEY=minioadmin -e AWS_ALLOW_HTTP=true \
        -e GRAPH_NAMESPACE=default -e GRAPH_ID=default \
        -e GRAPH_CELL_ID=cell-0 -e GRAPH_CELLS=cell-0 -e GRAPH_NODE_ID=node-0 \
        -e GRAPH_BOLT_NODE_ADDRESSES=node-0=127.0.0.1:7687 \
        -e GRAPH_ADVERTISED_BOLT_ADDR=127.0.0.1:7687 \
        -e GRAPH_DATA_CACHE_DIR=/data/cache -e GRAPH_AUTH_TOKEN_FILE=/data/auth-token \
        -e GRAPH_ALLOW_PLAINTEXT=true -e RUST_MIN_STACK=33554432 \
        -e GRAPH_MAX_QUERY_RUNTIME_MS=120000 ghcr.io/hydra-db/hydradb:latest
    sleep 10
    curl -sS http://127.0.0.1:9090/readyz -w ' [%{http_code}]\n'

# Index generations are worth 8-15x on traversal. Start AFTER ingest.
index:
    -docker run -d --name hydradb-indexer --network hydranet --user "$(id -u):$(id -g)" \
        -v "$PWD/.hydra/hydradb-data:/data" \
        -e CLOUD_PROVIDER=aws -e AWS_BUCKET=hydradb -e AWS_ENDPOINT=http://minio:9000 \
        -e AWS_REGION=us-east-1 -e AWS_ACCESS_KEY_ID=minioadmin \
        -e AWS_SECRET_ACCESS_KEY=minioadmin -e AWS_ALLOW_HTTP=true \
        -e GRAPH_NAMESPACE=default -e GRAPH_ID=default -e GRAPH_CELLS=cell-0 \
        -e GRAPH_DATA_CACHE_DIR=/data/icache -e GRAPH_INDEXER_INTERVAL_MS=5000 \
        -e RUST_MIN_STACK=33554432 \
        --entrypoint /usr/local/bin/graph-indexer ghcr.io/hydra-db/hydradb:latest
    sleep 20
    @echo "generations published: $(docker logs hydradb-indexer 2>&1 | grep -c 'index generation published')"
    @echo "cycle failures (want 0): $(docker logs hydradb-indexer 2>&1 | grep -c 'index cycle failed')"

down:
    -docker rm -f hydradb hydradb-indexer minio
    -docker network rm hydranet

ingest:
    {{PY}} -m hyrev.ingest.load

# Retrieval evaluation on the frozen dev subset, plus the BM25 baseline.
# Create the venv and install dependencies (a clean checkout has no interpreter)
setup:
    uv venv --python 3.12 hv && uv pip install --python hv/bin/python -r requirements.txt

# Every number in README.md — retrieval, answers, end-to-end and abstention
eval:
    {{PY}} -m hyrev.eval.questions
    {{PY}} -m hyrev.eval.bm25
    {{PY}} -m hyrev.eval.run
    {{PY}} -m hyrev.eval.answers
    {{PY}} -m hyrev.eval.end_to_end
    {{PY}} -m hyrev.eval.abstention

# SUPERSEDES edges between releases — missing from the documented ingest sequence
versions:
    {{PY}} -m hyrev.resolve.versions

# End-to-end routed by classify(), not HERB's gold type field
eval-deployable:
    HYREV_CLASSIFY=1 {{PY}} -m hyrev.eval.end_to_end

# ER ablation (stage 3 is an ORACLE — a ceiling, not a shipped capability)
ablation:
    {{PY}} -m hyrev.resolve.ablation

bm25:
    {{PY}} -m hyrev.eval.bm25

align:
    {{PY}} -m hyrev.align.sssom

dev:
    {{PY}} -m uvicorn hyrev.api:app --reload --port 8000
