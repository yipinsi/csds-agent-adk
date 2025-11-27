# Deployment Scripts

This directory contains helper scripts for deploying the agent engine.

## `generate_env_secret.py`

Converts a `.env` file to a base64 encoded JSON secret for GitHub Actions.

### Usage

```bash
# Generate from default .env file
python3 scripts/generate_env_secret.py

# Generate from specific file
python3 scripts/generate_env_secret.py --env-file .env.production

# Output as JSON (for verification)
python3 scripts/generate_env_secret.py --output json
```

### Output

The script will:
1. Parse your `.env` file
2. Convert it to JSON
3. Base64 encode the JSON
4. Display the result with instructions

### Example

```bash
$ python3 scripts/generate_env_secret.py --env-file .env

✅ Parsed 18 environment variables from .env

Variables found:
  - GOOGLE_API_KEY: ****
  - GOOGLE_CLOUD_PROJECT: hd-contactctr-dev
  - OCC_BASE_URL: https://thdivr-order-webhook...
  ...

================================================================================

🔐 Base64 encoded secret for GitHub Actions:

eyJHT09HTEVfR0VOQUlfVVNFX1ZFUlRFWEFJIjogIlRydWUiLCAi...

================================================================================

📝 Next steps:
1. Go to your GitHub repository Settings → Secrets and variables → Actions
2. Click 'New repository secret'
3. Name: AGENT_ENV_VARS_B64
4. Value: Copy the base64 string above
5. Click 'Add secret'
```

### Adding to GitHub

1. Copy the base64 string from the output
2. Go to your repository's Settings → Secrets and variables → Actions
3. Click "New repository secret"
4. Name: `AGENT_ENV_VARS_B64`
5. Paste the base64 string as the value
6. Save

### Environment-Specific Secrets

For multiple environments, create separate `.env` files and secrets:

```bash
# Development
python3 scripts/generate_env_secret.py --env-file .env.dev
# Add as: AGENT_ENV_VARS_B64_DV

# Staging
python3 scripts/generate_env_secret.py --env-file .env.staging
# Add as: AGENT_ENV_VARS_B64_ST

# Production
python3 scripts/generate_env_secret.py --env-file .env.prod
# Add as: AGENT_ENV_VARS_B64_PR
```

### Verifying the Secret

To verify the base64 string decodes correctly:

```bash
# Decode and pretty-print the JSON
echo "YOUR_BASE64_STRING" | base64 -d | python3 -m json.tool
```

## Security Notes

⚠️ **Important:**
- Never commit `.env` files to the repository
- Never share base64 strings in plain text (Slack, email, etc.)
- Store base64 strings as GitHub Secrets, not Variables
- Rotate secrets regularly
- Use environment-specific secrets for different deployment stages

## See Also

- [Deployment Environment Setup Guide](../docs/DEPLOYMENT_ENV_SETUP.md) - Complete setup instructions
- [GitHub Actions Workflow](../.github/workflows/deploy.yml) - Deployment workflow configuration
