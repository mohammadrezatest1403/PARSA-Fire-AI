"""API Gateway entrypoint for running PARSA AI server."""

import uvicorn
from parsa_core.app import create_app
from parsa_core.config import settings

app = create_app(settings)


if __name__ == "__main__":
    uvicorn.run(
        "services.api_gateway.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )