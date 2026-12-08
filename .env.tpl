# Template for the local .env. Names only: never put values here.
# Setup: cp .env.tpl .env && chmod 600 .env, then fill in the values in .env.
# A pre-commit hook (scripts/check_env_tpl.sh) rejects values in this file.

# Azure OpenAI: fill these in .env only
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_DEPLOYMENT=

# Non-secret settings (values allowed)
LLM_MODE=live

STORAGE_BACKEND=
BLOB_LOCAL_DIR=
AZURE_STORAGE_ACCOUNT_URL=

LLM_PROVIDER=
GEMINI_MODEL=
GEMINI_API_KEY=
LLM_MAX_OUTPUT_TOKENS=