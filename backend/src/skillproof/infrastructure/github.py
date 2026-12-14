import httpx
import structlog

from skillproof.application.interfaces.code_hosting import CodeHostingChecker

logger = structlog.get_logger()


class GitHubChecker(CodeHostingChecker):
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def is_public_repository(self, owner: str, repo: str) -> bool | None:
        try:
            response = await self._client.get(
                f"https://api.github.com/repos/{owner}/{repo}",
                headers={"Accept": "application/vnd.github+json", "User-Agent": "skillproof-backend"},
                timeout=5.0,
            )
        except httpx.HTTPError as exc:
            logger.warning("github_check_unavailable", error_type=type(exc).__name__)
            return None
        if response.status_code == 404:
            return False
        if response.status_code != 200:
            logger.warning("github_check_unexpected_status", status=response.status_code)
            return None
        return not bool(response.json().get("private", False))
