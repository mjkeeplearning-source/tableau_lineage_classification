import pytest
from config import find_deployment_target, find_env_by_server

_CONFIG = {
    "deployment": {"target_env": "prod", "target_site_id": ""},
    "environments": [
        {
            "name": "dev",
            "server": "https://tableau-dev.company.com",
            "sites": [
                {"site_id": "", "token_name": "dev-tok", "token_value": "dev-val"},
                {"site_id": "sales", "token_name": "dev-tok2", "token_value": "dev-val2"},
            ],
        },
        {
            "name": "prod",
            "server": "https://tableau.company.com",
            "sites": [
                {"site_id": "", "token_name": "prod-tok", "token_value": "prod-val"},
            ],
        },
    ],
}


def test_find_env_by_server_default_site():
    result = find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "")
    assert result["env_name"] == "dev"
    assert result["token_name"] == "dev-tok"
    assert result["site_id"] == ""


def test_find_env_by_server_named_site():
    result = find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "sales")
    assert result["env_name"] == "dev"
    assert result["token_name"] == "dev-tok2"
    assert result["site_id"] == "sales"


def test_find_env_by_server_not_found():
    with pytest.raises(ValueError, match="No environment found"):
        find_env_by_server(_CONFIG, "https://unknown.company.com", "")


def test_find_env_by_server_site_not_found():
    with pytest.raises(ValueError, match="No environment found"):
        find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "nonexistent")


def test_find_deployment_target():
    result = find_deployment_target(_CONFIG)
    assert result["env_name"] == "prod"
    assert result["server"] == "https://tableau.company.com"
    assert result["token_name"] == "prod-tok"


def test_find_deployment_target_missing_key():
    with pytest.raises(ValueError, match="deployment.target_env not set"):
        find_deployment_target({})


def test_find_deployment_target_env_not_found():
    config = {
        "deployment": {"target_env": "staging", "target_site_id": ""},
        "environments": [{"name": "prod", "server": "https://x.com", "sites": []}],
    }
    with pytest.raises(ValueError, match="not found in config"):
        find_deployment_target(config)
