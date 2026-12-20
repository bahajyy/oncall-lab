"""Start the service: `python -m provider`. One process per pod, no --workers."""

import uvicorn

uvicorn.run("provider.app:app", host="0.0.0.0", port=8080, factory=False)
