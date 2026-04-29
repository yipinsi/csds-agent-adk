#!/usr/bin/env bash
# deploy.sh — Deploy to Cloud Run with all .localenv vars
# Usage: ./deploy.sh [project-id] [region]
set -e

PROJECT="${1:-hd-datascience-np}"
REGION="${2:-us-central1}"
SERVICE="multi-agent-workbench"
IMAGE="gcr.io/${PROJECT}/${SERVICE}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOCALENV="$SCRIPT_DIR/.localenv"
ENV_YAML="$SCRIPT_DIR/.env-vars.yaml"

if [[ ! -f "$LOCALENV" ]]; then
  echo "❌ .localenv not found. Copy .localenv.example and fill in your values."
  exit 1
fi

# ── Convert .localenv to YAML format for --env-vars-file ──────────────────
echo "▶ Converting .localenv → .env-vars.yaml ..."
awk -F= '
  /^[[:space:]]*#/ { next }          # skip comments
  /^[[:space:]]*$/ { next }          # skip blank lines
  {
    key = $1
    sub(/^[[:space:]]+/, "", key)     # trim leading whitespace
    sub(/[[:space:]]+$/, "", key)     # trim trailing whitespace
    val = substr($0, index($0, "=") + 1)
    # Quote the value to handle special chars
    printf "%s: \"%s\"\n", key, val
  }
' "$LOCALENV" > "$ENV_YAML"

echo "  ✓ Generated $ENV_YAML with $(wc -l < "$ENV_YAML" | tr -d ' ') vars"

# ── Override ENV for Cloud Run ────────────────────────────────────────────
sed -i.bak 's/^ENV: .*/ENV: "CLOUD_RUN"/' "$ENV_YAML" && rm -f "${ENV_YAML}.bak"

# ── Build & Submit ────────────────────────────────────────────────────────
echo ""
echo "▶ Building image: $IMAGE ..."
# Note: gcloud builds submit may exit non-zero due to VPC-SC log streaming
# restrictions even when the build succeeds. We check the actual build status.
gcloud builds submit "$SCRIPT_DIR" --tag "$IMAGE" --project "$PROJECT" --quiet || true

# Verify the build actually succeeded
BUILD_STATUS=$(gcloud builds list --project="$PROJECT" --limit=1 --format="value(status)")
if [[ "$BUILD_STATUS" != "SUCCESS" ]]; then
  echo "❌ Cloud Build failed (status: $BUILD_STATUS). Check the Cloud Console for logs."
  rm -f "$ENV_YAML"
  exit 1
fi
echo "  ✓ Build succeeded"

# ── Deploy ────────────────────────────────────────────────────────────────
echo ""
echo "▶ Deploying to Cloud Run ..."
gcloud run deploy "$SERVICE" \
  --image "$IMAGE" \
  --platform managed \
  --region "$REGION" \
  --project "$PROJECT" \
  --memory 2Gi \
  --cpu 2 \
  --port 8080 \
  --timeout 60 \
  --env-vars-file "$ENV_YAML"

# ── Cleanup ───────────────────────────────────────────────────────────────
rm -f "$ENV_YAML"

echo ""
echo "✅ Deployed! URL:"
gcloud run services describe "$SERVICE" --region "$REGION" --project "$PROJECT" --format='value(status.url)'
