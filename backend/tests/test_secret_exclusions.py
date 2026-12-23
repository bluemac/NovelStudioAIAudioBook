"""Repository and Docker build contexts exclude local secrets and large models."""
from pathlib import Path


def test_local_environment_and_piper_models_are_excluded():
    root=Path(__file__).resolve().parents[2]
    git=(root/'.gitignore').read_text().splitlines()
    docker=(root/'.dockerignore').read_text().splitlines()
    assert '.env' in git and '.env.*' in git and '!.env.example' in git
    assert '.env' in docker and '.env.*' in docker and 'models/piper' in docker
