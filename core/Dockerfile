FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
COPY core/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY core /app/core
ENV PYTHONPATH=/app/shared:/app/core
EXPOSE 8000
CMD ["python", "core/app.py"]
