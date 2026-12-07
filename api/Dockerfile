FROM python:3.11.9-slim@sha256:8fb099199b9f2d70342674bd9dbccd3ed03a258f26bbd1d556822c6dfc60c317
WORKDIR /app
COPY orchestrator/requirements.txt orchestrator/requirements.txt
COPY api/requirements.txt api/requirements.txt
COPY api/constraints-linux.txt api/constraints-linux.txt
RUN pip install --no-cache-dir -r api/requirements.txt -c api/constraints-linux.txt && pip check
COPY common/ ./common/
COPY orchestrator/ ./orchestrator/
COPY api/*.py api/docs_live.html ./api/
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
