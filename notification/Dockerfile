FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
COPY contracts /app/contracts
COPY notification/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY notification /app/notification
ENV PYTHONPATH=/app/shared:/app/notification
EXPOSE 8002
CMD ["python", "notification/app.py"]
