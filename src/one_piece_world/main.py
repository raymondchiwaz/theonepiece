import asyncio

import uvicorn

from .api import app
from .bots import run_bots
from .db import init_db


async def serve():
    await init_db()
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info"))
    await asyncio.gather(server.serve(), run_bots(), return_exceptions=True)


def main():
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
