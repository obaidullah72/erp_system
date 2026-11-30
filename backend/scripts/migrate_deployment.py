"""Deployment-only migration and runtime-role provisioning entry point."""

from alembic import command
from alembic.config import Config
from scripts.provision_runtime import main as provision

if __name__ == "__main__":
    command.upgrade(Config("alembic.ini"), "head")
    provision()
