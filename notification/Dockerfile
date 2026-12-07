FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
COPY notification/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY notification /app/notification
# The worker validates every event against its contract (add-core-event-consumer TD-002).
COPY contracts/events /app/contracts/events
COPY contracts/schemas /app/contracts/schemas
# /app on the path lets the app import its own package (notification.subscriptions), as core does.
ENV PYTHONPATH=/app/shared:/app
EXPOSE 8002
CMD ["python", "-m", "notification.app"]
