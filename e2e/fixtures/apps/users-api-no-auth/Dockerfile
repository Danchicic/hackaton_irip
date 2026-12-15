FROM python:3.12-alpine
WORKDIR /srv
COPY app ./app
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python", "-m", "app.server"]
