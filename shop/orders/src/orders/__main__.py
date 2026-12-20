"""Start the service: `python -m orders`. One process per pod, no --workers."""

import uvicorn

uvicorn.run("orders.app:main_app", host="0.0.0.0", port=8080, factory=True)
