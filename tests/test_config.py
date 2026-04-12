import pytest
from config import active_sites


def _base_config(lineage_only=None):
    env = {
        "name": "prod",
        "server": "https://tableau.example.com",
        "sites": [
            {"site_id": "", "token_name": "tok", "token_value": "val"},
        ],
    }
    if lineage_only is not None:
        env["lineage_only"] = lineage_only
    return {
        "active_environments": ["prod"],
        "environments": [env],
    }


def test_active_sites_lineage_only_true():
    config = _base_config(lineage_only=True)
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is True


def test_active_sites_lineage_only_false():
    config = _base_config(lineage_only=False)
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is False


def test_active_sites_lineage_only_defaults_to_false():
    config = _base_config()  # no lineage_only key
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is False
