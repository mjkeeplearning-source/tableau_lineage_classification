import yaml
from urllib.parse import urlparse


def load_config(path: str = "config.yaml") -> dict:
    """Load and return config from YAML file."""
    with open(path) as f:
        return yaml.safe_load(f)


def active_sites(config: dict) -> list[dict]:
    """Return list of (env_name, server, site) dicts for all active environments."""
    active = set(config.get("active_environments", []))
    result = []
    for env in config.get("environments", []):
        if env["name"] not in active:
            continue
        for site in env.get("sites", []):
            result.append({
                "env_name": env["name"],
                "server": env["server"],
                "site_id": site.get("site_id", ""),
                "token_name": site["token_name"],
                "token_value": site["token_value"],
                "lineage_only": env.get("lineage_only", False),
            })
    return result


def find_env_by_server(config: dict, server_url: str, site_id: str) -> dict:
    """Return credentials for the environment matching server_url and site_id."""
    host = urlparse(server_url).netloc
    for env in config.get("environments", []):
        if urlparse(env["server"]).netloc != host:
            continue
        for site in env.get("sites", []):
            if site.get("site_id", "") == site_id:
                return {
                    "env_name": env["name"],
                    "server": env["server"],
                    "site_id": site.get("site_id", ""),
                    "token_name": site["token_name"],
                    "token_value": site["token_value"],
                }
    raise ValueError(f"No environment found for server {server_url!r} site {site_id!r}")


def find_deployment_target(config: dict) -> dict:
    """Return credentials for the configured deployment target environment."""
    deployment = config.get("deployment", {})
    target_env = deployment.get("target_env")
    if not target_env:
        raise ValueError("deployment.target_env not set in config.yaml")
    target_site_id = deployment.get("target_site_id", "")
    for env in config.get("environments", []):
        if env["name"] != target_env:
            continue
        for site in env.get("sites", []):
            if site.get("site_id", "") == target_site_id:
                return {
                    "env_name": env["name"],
                    "server": env["server"],
                    "site_id": site.get("site_id", ""),
                    "token_name": site["token_name"],
                    "token_value": site["token_value"],
                }
    raise ValueError(f"Deployment target env={target_env!r} site={target_site_id!r} not found in config")
