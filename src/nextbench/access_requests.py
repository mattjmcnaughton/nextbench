"""Operator-only: list the emails left on the signed-out homepage.

Run in a trusted terminal with the production NEXTBENCH_DATABASE_URL. Prints one
JSON line per request, oldest first. To let someone in, add their email to
NEXTBENCH_ALLOWED_EMAILS and redeploy.
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime

from nextbench.config import Settings
from nextbench.db import make_engine
from nextbench.services.browser_auth import list_access_requests


async def main(settings):
    engine = make_engine(settings.database_url)
    try:
        rows = await list_access_requests(engine)
    finally:
        await engine.dispose()
    for email, created_at in rows:
        requested = datetime.fromtimestamp(created_at / 1000, UTC).isoformat()
        print(json.dumps({"email": email, "requested_at": requested}))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    asyncio.run(main(Settings()))
