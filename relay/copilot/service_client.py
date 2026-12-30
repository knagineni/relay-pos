"""Commerce client for the private Copilot service."""

import httpx

from .contracts import GEMMA_PATH, RECENT_RUNS_PATH, RUN_LOOKUP_PATH, RUNS_PATH, RunLookup, RunRequest


class CopilotClient:
    def __init__(self, url, token):
        self.url = url.rstrip("/")
        self.headers = {"Authorization": "Bearer " + token}

    def gemma_status(self):
        response = httpx.get(self.url + GEMMA_PATH, headers=self.headers, timeout=2.5, trust_env=False)
        response.raise_for_status()
        return response.json()

    def recent_runs(self, scope):
        return self._post(RECENT_RUNS_PATH, scope.model_dump(exclude={"verification"}))

    def lookup_run(self, scope, run):
        body = RunLookup(scope=scope, run=run).model_dump(exclude={"scope": {"verification"}})
        return self._post(RUN_LOOKUP_PATH, body)

    def _post(self, path, body):
        response = httpx.post(
            self.url + path, json=body, headers=self.headers, timeout=2.5, trust_env=False,
        )
        response.raise_for_status()
        return response.json()

    async def assist(self, scope, question):
        body = RunRequest(scope=scope, question=question).model_dump()
        async with httpx.AsyncClient(headers=self.headers, timeout=34, trust_env=False) as client:
            response = await client.post(self.url + RUNS_PATH, json=body)
            response.raise_for_status()
            return response.json()
