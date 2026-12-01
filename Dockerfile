FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY config ./config
COPY sql ./sql
COPY data ./data
# Mount real data over /app/data and collect /app/output:
#   docker run --rm -v $PWD/data:/app/data -v $PWD/output:/app/output bds
ENTRYPOINT ["bds", "--root", "/app"]
CMD ["run"]
