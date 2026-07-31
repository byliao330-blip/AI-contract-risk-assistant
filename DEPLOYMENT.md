# Deployment Notes

## Runtime

Render Web Service

## Start Command

uvicorn app.main:app --host 0.0.0.0 --port $PORT


## Environment Variables

INFIN_API_URL=
INFIN_API_KEY=
INFIN_KNOWLEDGE_BASES=


## Common Issues

### INFIN_KNOWLEDGE_BASES parsing error

Cause:
Pydantic List[str] cannot directly parse Render env string.

Solution:
Use str type and split manually.