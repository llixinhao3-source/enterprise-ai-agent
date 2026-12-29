FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m runner && mkdir /data && chown runner /data
COPY business/ business/
COPY evidence.py workflows.py access.py runtime.py worker.py service.py api.py bridge.py desk.html ./
USER runner
ENV TASK_DB=/data/tasks.db
CMD ["uvicorn","api:app","--host","0.0.0.0","--port","8000"]
