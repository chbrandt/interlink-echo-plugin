FROM python:3.11-slim

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application package and example config
COPY interlink_echo_plugin/ ./interlink_echo_plugin/
COPY EchoConfig.yaml /etc/interlink/EchoConfig.yaml

# Persisted state directory (mount a volume here in production)
RUN mkdir -p /data
VOLUME /data

# Point the plugin at the baked-in config and the persisted state dir
ENV ECHOCONFIGPATH=/etc/interlink/EchoConfig.yaml
ENV DATAROOTFOLDER=/data

# Expose the plugin port (matches SidecarPort in EchoConfig.yaml)
EXPOSE 4000

# Run via the package entrypoint so it honors EchoConfig.yaml (SidecarPort, ...)
CMD ["python", "-m", "interlink_echo_plugin"]
