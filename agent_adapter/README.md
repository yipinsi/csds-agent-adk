build

```
gcloud builds submit --tag us-central1-docker.pkg.dev/np-contactctrapps-dev/adk-adapter-api/adk-adapter-api
``` 

Deploy
 
```
gcloud run deploy adk-adapter-api \
  --image us-central1-docker.pkg.dev/np-contactctrapps-dev/adk-adapter-api/adk-adapter-api \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --service-account ccx-agent-adapter-sa@np-contactctrapps-dev.iam.gserviceaccount.com  \
  --set-env-vars=GCP_PROJECT_ID=np-contactctrapps-dev,AGENT_LOCATION=us-central1,AGENT_RESOURCE_ID=546611210632560640
```
