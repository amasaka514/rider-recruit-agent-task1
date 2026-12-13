FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py *.csv *.jsonl ./
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0"]
