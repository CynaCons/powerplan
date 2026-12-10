"""python -m powerplan: the MCP server on stdio; ``python -m powerplan web`` the editor."""

from powerplan.server import run_sync

if __name__ == "__main__":
    run_sync()
