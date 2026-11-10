FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
COPY ticketing/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY ticketing /app/ticketing
ENV PYTHONPATH=/app/shared:/app/ticketing
EXPOSE 8001
CMD ["python", "ticketing/app.py"]
