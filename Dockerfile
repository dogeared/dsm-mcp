FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml dsm_client.py config.py server.py version.py ./

RUN useradd -m app && chown -R app /app
USER app

EXPOSE 8788
CMD ["python", "server.py"]
