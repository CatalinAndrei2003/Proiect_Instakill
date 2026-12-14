
"""InstaKill MCP server."""

import os

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from typing import Annotated

from pydantic import Field
from mcp.types import ToolAnnotations
from mcp.server.mcpserver.exceptions import ToolError

from app.main import search_index

def get_transport_security() -> TransportSecuritySettings:
    """Configure allowed hosts for localhost and the public tunnel."""

    allowed_hosts = [
        "localhost:*",
        "127.0.0.1:*",
    ]

    # Hosts are separated by commas.
    extra_hosts = os.getenv("MCP_ALLOWED_HOSTS", "")

    for host in extra_hosts.split(","):
        host = host.strip()

        if host:
            allowed_hosts.append(host)
            allowed_hosts.append(f"{host}:*")

    return TransportSecuritySettings(
        allowed_hosts=allowed_hosts
    )


# Create the MCP server.
mcp = MCPServer("InstaKill")

@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        open_world_hint=False,
    )
)
def search_posts(
    query: Annotated[
        str,
        Field(min_length=1, max_length=500)
    ],
    limit: Annotated[
        int,
        Field(ge=1, le=20)
    ] = 10,
) -> dict:
    """
    Search InstaKill posts using semantic similarity.

    Args:
        query: Text describing the posts to search for.
        limit: Maximum number of results, between 1 and 20.

    Returns:
        The original query and matching posts.
    """

    query = query.strip()

    if not query:
        raise ToolError("Search query cannot be empty.")

    try:
        # The REST endpoint also rebuilds the index
        # when it has not been initialized.
        if not search_index.posts:
            search_index.rebuild()

        results = search_index.search(query, limit)

        return {
            "query": query,
            "results": results,
        }

    except ToolError:
        raise

    except Exception:
        raise ToolError(
            "Search is temporarily unavailable."
        ) from None


def main():
    """Start the InstaKill MCP server."""

    security = get_transport_security()

    print("Starting InstaKill MCP Server...")
    print("Address: http://127.0.0.1:8001/mcp")

    mcp.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=8001,
        streamable_http_path="/mcp",
        transport_security=security,
    )


if __name__ == "__main__":
    main()
