FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]>=3.2,<4" && useradd -m runner && mkdir /data && chown runner /data
COPY business/ business/
COPY sandbox.py operations.py improvement.py ./
COPY resource_center.py model_checks.py monthly.py document_analysis.py data_center.py document_reader.py sample_documents.py media_release.py media_replay.py media_acceptance.py media_planning.py production.py production_worker.py studio_render.cjs library.py media_probe.py employee.py model_policy.py file_tools.py csv_check.py file_provider.py delivery_queue.py execution_worker.py handoff.py execution_graph.py tool_gateway.py model_gateway.py quality.py triage.py decisions.py planning.py dashboard.py governance.py batches.py budget.py workspace.py jobqueue.py evidence.py workflows.py access.py runtime.py worker.py service.py api.py bridge.py desk.html ./
USER runner
ENV TASK_DB=/data/tasks.db
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8000"]
