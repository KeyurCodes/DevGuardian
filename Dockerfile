FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY devguardian ./devguardian
RUN pip install --no-cache-dir .
COPY runbooks ./runbooks
ENTRYPOINT ["devguardian"]
CMD ["--help"]
