"""Temporal workflow. History contains opaque references and step names only."""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy


@workflow.defn
class Checkout:
    @workflow.run
    async def run(self, sale: str, generation: int, step: str) -> str:
        for _ in range(12):
            result = await workflow.execute_activity(
                "relay.transition",
                args=[sale, generation, step],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(seconds=1),
                    maximum_interval=timedelta(seconds=20),
                    maximum_attempts=5,
                ),
            )
            if result["state"] != "PROCESSING" or result["generation"] != generation:
                return result["state"]
            step = result["step"]
        raise RuntimeError("Invalid execution cycle")
