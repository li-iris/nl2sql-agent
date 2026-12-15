FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py semantic.yaml fewshot_pool.yaml ./
RUN mkdir -p logs
ENV PGUSER=nl2sql_ro
EXPOSE 8000
CMD ["uvicorn", "api:api", "--host", "0.0.0.0", "--port", "8000"]
