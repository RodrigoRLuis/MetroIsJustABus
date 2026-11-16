FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
COPY notification/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY notification /app/notification
ENV PYTHONPATH=/app:/app/shared
EXPOSE 8002
# Migrations run before the service starts; the worker service overrides the command.
CMD ["sh", "-c", "python -m notification.migrate && exec python -m notification.app"]
