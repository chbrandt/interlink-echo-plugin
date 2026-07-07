FROM python:3.11-slim

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application package
COPY interlink_echo_plugin/ ./interlink_echo_plugin/

# Expose the plugin port
EXPOSE 4000

# Run the plugin
CMD ["uvicorn", "interlink_echo_plugin:app", "--host", "0.0.0.0", "--port", "4000"]
