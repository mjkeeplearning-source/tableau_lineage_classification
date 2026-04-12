import yaml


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
