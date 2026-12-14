
"""InstaKill MCP server."""

import os

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from typing import Annotated

from pydantic import Field
from mcp.types import ToolAnnotations
from mcp.server.mcpserver.exceptions import ToolError

from app.main import (
    search_index,
    feed,
    funnyfy as funnyfy_service,
)

from app.main import moderation as moderation_service
from app.main import social as social_service

from app.services.funnyfy_service import (
    FunnyfyUnavailable,
    FunnyfyInvalidToolCall,
)

from typing import Annotated, Literal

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

@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        open_world_hint=False,
    )
)
def get_feed(
    strategy: Annotated[
        Literal["for_you", "chronological", "learned"],
        Field(description="Feed ranking strategy.")
    ] = "for_you",
    limit: Annotated[
        int,
        Field(ge=1, le=50)
    ] = 20,
) -> dict:
    """
    Retrieve the InstaKill feed for the configured demo user.

    Args:
        strategy: Feed strategy: for_you, chronological or learned.
        limit: Maximum number of posts, between 1 and 50.

    Returns:
        The selected feed and its posts.
    """

    try:
        # The model cannot choose the user.
        demo_user_id = int(os.getenv("MCP_USER_ID", ""))

        if demo_user_id <= 0:
            raise ValueError("Invalid demo user ID.")

        return feed.get_feed(
            user_id=demo_user_id,
            limit=limit,
            strategy=strategy,
        )

    except (ValueError, LookupError):
        raise ToolError(
            "Feed is unavailable. Check the demo user and arguments."
        ) from None

    except Exception:
        raise ToolError(
            "Feed service is temporarily unavailable."
        ) from None


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        open_world_hint=False,
    )
)
def funnyfy(
    text: Annotated[
        str,
        Field(min_length=1, max_length=500)
    ],
) -> dict:
    """
    Rewrite a text to make it funnier using the local LLM.

    Args:
        text: Original text to rewrite, between 1 and 500 characters.

    Returns:
        Original text, funny rewrite, selected style and model name.
    """

    text = text.strip()

    if not text:
        raise ToolError("Text cannot be empty.")

    try:
        return funnyfy_service.rewrite(text)

    except FunnyfyUnavailable:
        raise ToolError(
            "Funnyfy is temporarily unavailable because the LLM server "
            "cannot be reached."
        ) from None

    except FunnyfyInvalidToolCall:
        raise ToolError(
            "The LLM could not generate a valid funny rewrite."
        ) from None

    except Exception:
        raise ToolError(
            "Funnyfy service is temporarily unavailable."
        ) from None

@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        open_world_hint=False,
    )
)
def check_spam(
    text: Annotated[str, Field(min_length=1, max_length=5000)],
) -> dict:
    """
    Check whether a text message is spam using both moderation filters.

    Args:
        text: The message to analyze, between 1 and 5000 characters.

    Returns:
        The spam detection results from the classifier and LLM filters.
    """
    text = text.strip()

    if not text:
        raise ToolError("Text cannot be empty.")

    try:
        return moderation_service.check(text)

    except Exception:
        raise ToolError(
            "Spam moderation is temporarily unavailable."
        ) from None

@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=False,
        open_world_hint=False,
    )
)
def create_post(
    content: Annotated[str, Field(min_length=1, max_length=5000)],
) -> dict:
    """
    Create a new post in InstaKill for the configured demo user.

    Args:
        content: The content of the post, between 1 and 5000 characters.

    Returns:
        The newly created post.
    """
    content = content.strip()

    if not content:
        raise ToolError("Post content cannot be empty.")

    try:
        demo_user_id = int(os.getenv("MCP_USER_ID", ""))

        if demo_user_id <= 0:
            raise ValueError("Invalid demo user ID.")

    except ValueError:
        raise ToolError(
            "A valid MCP_USER_ID must be configured."
        ) from None

    try:
        post = social_service.publish_post(
            demo_user_id,
            content,
        )

        # Keep the search index synchronized with the database.
        search_index.rebuild()

        return post.model_dump(mode="json")

    except LookupError:
        raise ToolError(
            "The configured demo user was not found."
        ) from None

    except Exception:
        raise ToolError(
            "The post could not be created."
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
