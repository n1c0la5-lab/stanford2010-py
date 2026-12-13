FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# [area] is installed so that `sfr area` and `sfr verify` work in the container (binary wheels exist for this base image)
RUN pip install --no-cache-dir ".[area]" \
    && useradd --create-home --uid 10001 sfr

USER sfr
WORKDIR /data
ENTRYPOINT ["sfr"]
CMD ["--help"]
