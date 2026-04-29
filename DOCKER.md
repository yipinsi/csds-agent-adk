# Docker Deployment Guide

Follow these steps to build and run the application locally using Docker.

## Prerequisites

1. **GCP credentials**: Run this on your host machine first (one-time):
   ```bash
   gcloud auth application-default login
   ```
   This opens a browser for you to click "Allow". The credentials are saved to `~/.config/gcloud/application_default_credentials.json`.

2. **Environment file**: Copy the template and fill in your values:
   ```bash
   cp .localenv.example .localenv
   # Edit .localenv with your project-specific values
   ```

## 🔨 Build the Image

```bash
docker build -t multi-agent-workbench .
```

> **Note:** `.localenv` is excluded from the image via `.dockerignore`. Secrets are never baked into images.

## 🚀 Run the Container

Mount your GCP credentials and pass env vars at runtime:

```bash
docker run -p 8080:8080 \
  --env-file .localenv \
  -v $HOME/.config/gcloud/application_default_credentials.json:/tmp/keys/creds.json \
  -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/keys/creds.json \
  multi-agent-workbench
```

## 🌐 Access the App

Once the container is running, open your browser to:
[http://localhost:8080](http://localhost:8080)

---

## 🚀 Deploy to Google Cloud Run

### One-command deploy

The `deploy.sh` script automatically converts your `.localenv` to the YAML format that Cloud Run expects, builds the image, and deploys — all env vars in one shot:

```bash
chmod +x deploy.sh
./deploy.sh                              # uses defaults (hd-datascience-np, us-central1)
./deploy.sh your-project-id us-central1  # or specify explicitly
```

This runs `gcloud run deploy --env-vars-file` under the hood, so you never have to copy vars one by one.

### Manual deploy (if preferred)

```bash
gcloud config set project {your-project-id}
gcloud builds submit --tag gcr.io/{your-project-id}/multi-agent-workbench

gcloud run deploy multi-agent-workbench \
  --image gcr.io/{your-project-id}/multi-agent-workbench \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 2 \
  --port 8080 \
  --env-vars-file .env-vars.yaml
```

### 3. Environment variables

The `deploy.sh` script handles this automatically. It converts your entire `.localenv` file into a YAML file and passes it via `--env-vars-file` — no need to set vars one by one.

> **GCP Auth**: On Cloud Run, authentication is automatic via the service account (ADC) — no browser login needed. Your `run_server.sh` detects this and skips the login step.
>
> Ensure the service account has the required IAM roles:
> - Vertex AI User
> - BigQuery Data Viewer / User
> - Secret Manager Secret Accessor
> - Cloud Storage Object Viewer (if needed)

---

## 📝 Troubleshooting

- **Logs**: Supervisor aggregates logs from both nginx and the backend processes. Check container output with `docker logs <container-id>`.
- **Port Conflict**: If port 8081 is already in use, change the mapping (e.g., `-p 9090:8080`).
- **Sub-agents**: The `run_server.sh` script starts 3 A2A sub-agent servers before the main server. If startup fails, check the logs for port binding issues.
