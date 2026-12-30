"""Start the order execution worker using its original module command."""

import asyncio

from relay.order_execution.worker import main

if __name__ == "__main__":
    asyncio.run(main())
