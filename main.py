import uvicorn

# Expose the FastAPI app at module level so ASGI servers can load `main:app`.
from app.app import app

__all__ = ["app"]


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
