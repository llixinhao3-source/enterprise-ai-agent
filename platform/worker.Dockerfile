FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.2,<4" "redis>=5,<7" && useradd -m runner
COPY business/ business/
COPY experiments/economics/results.json experiments/economics/
COPY experiments/strategy/results.json experiments/strategy/
COPY sandbox.py ./
COPY strategy.py route_guard.py report_worker.py sample_documents.py data_center.py document_reader.py document_analysis.py monthly.py resource_center.py model_checks.py model_gateway.py workspace.py model_policy.py governance.py evidence.py budget.py quality.py tool_gateway.py triage.py ./
USER runner
CMD ["python","report_worker.py"]
