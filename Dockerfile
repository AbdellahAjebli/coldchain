FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN addgroup --system app \
    && adduser --system --ingroup app app \
    && mkdir -p /data /app/staticfiles \
    && DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && chown -R app:app /app /data

USER app

EXPOSE 8000

# Service "web" : migrations au démarrage puis gunicorn.
# Le service "mqtt" du docker-compose remplace cette commande par mqtt_subscriber.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn projet.wsgi:application --bind 0.0.0.0:8000 --workers 2 --access-logfile -"]
