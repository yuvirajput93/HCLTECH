"""Support Ticket Similarity Assistant for Solari Analytics."""


def main() -> None:
    """`uv run hcltech`: start the server on $PORT (default 8000)."""
    import os

    import uvicorn

    uvicorn.run(
        "hcltech.app:create_app",
        factory=True,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
    )
