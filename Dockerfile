FROM python:3.11-slim-bookworm
WORKDIR /srv
COPY requirements.txt .
COPY .cache/wheels /wheels
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
