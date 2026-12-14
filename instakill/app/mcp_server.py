
"""InstaKill MCP server."""

import os

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings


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
