FROM python:3.12-alpine
WORKDIR /srv
COPY app ./app
ENV PYTHONUNBUFFERED=1
# Control fixture of story 2: the image build fails, so the project never starts (a deploy failure,
# not a violated requirement).
RUN python -c "import app.settings"
EXPOSE 8000
CMD ["python", "-m", "app.server"]
