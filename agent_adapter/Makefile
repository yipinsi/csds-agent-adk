.PHONY: install run test docs clean build deploy

# Install dependencies
install:
	pip install -r requirements.txt

# Run the application locally
run:
	python3 main.py

# Clean generated files
clean:
	rm -f openapi.json openapi.yaml
	rm -rf __pycache__
	rm -rf *.pyc

# Build container image
build:
	gcloud builds submit --tag us-central1-docker.pkg.dev/np-contactctrapps-dev/adk-adapter-api/adk-adapter-api

# Deploy to Cloud Run
deploy: build
	gcloud run deploy adk-adapter-api \
	  --image us-central1-docker.pkg.dev/np-contactctrapps-dev/adk-adapter-api/adk-adapter-api \
	  --platform managed \
	  --region us-central1 \
	  --allow-unauthenticated \
  	  --service-account ccx-agent-adapter-sa@np-contactctrapps-dev.iam.gserviceaccount.com  \	  
	  --set-env-vars=GCP_PROJECT_ID=np-contactctrapps-dev,AGENT_LOCATION=us-central1,AGENT_RESOURCE_ID=546611210632560640

# Development setup
dev-setup: install docs
	@echo "✅ Development environment ready!"
	@echo "Run 'make run' to start the server"
	@echo "Visit http://localhost:8080/docs/ for API documentation"

# Show help
help:
	@echo "Available commands:"
	@echo "  install     - Install dependencies"
	@echo "  run         - Run the application locally"
	@echo "  docs        - Generate OpenAPI specification"
	@echo "  test        - Run basic tests"
	@echo "  clean       - Clean generated files"
	@echo "  build       - Build container image"
	@echo "  deploy      - Deploy to Cloud Run"
	@echo "  dev-setup   - Complete development setup"
	@echo "  help        - Show this help message"