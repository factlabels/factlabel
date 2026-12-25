# From the root of the repository: docker build -f server/Dockerfile .
FROM python:3.12-slim

WORKDIR /app
COPY . .
RUN pip install --no-cache-dir "./packages/fmfactlabel[web]"

EXPOSE 5000
CMD [ "/bin/sh", "server/docker_init.sh" ]
