FROM python:3.11-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src /app/src
EXPOSE 22080
CMD ["python3", "-m", "rotorcue", "--host", "0.0.0.0", "--port", "22080", "serve"]
