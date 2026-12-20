"""Start the worker: `python -m worker`."""

import asyncio

from worker.main import main

asyncio.run(main())
