FROM python:3.12-slim
WORKDIR /app
COPY shared /app/shared
# The worker (add-core-event-consumer TD-002) and platform_common.events (#102) validate events
# against contracts/.
COPY contracts /app/contracts
COPY notification/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY notification /app/notification
# /app on the path lets the app import its own package (notification.subscriptions), as core does.
ENV PYTHONPATH=/app/shared:/app
EXPOSE 8002
CMD ["python", "-m", "notification.app"]
