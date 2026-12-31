FROM python:3.12-slim
WORKDIR /runner
COPY business/registry.py business/logistics.py business/actions.py business/sandbox.py ./business/
COPY sandbox_worker.py .
USER 65534:65534
ENTRYPOINT ["python", "-B", "-S", "/runner/sandbox_worker.py"]
