"""
Uvicorn server startup script with custom configuration for large file uploads.
"""
import uvicorn

if __name__ == "__main__":
    # Configure Uvicorn to allow 5GB uploads
    config = uvicorn.Config(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        timeout_keep_alive=600,
        # Set max request body size to 5GB (in bytes)
        limit_max_requests=0,  # No limit on number of requests
        h11_max_incomplete_event_size=5 * 1024 * 1024 * 1024,  # 5GB
    )
    server = uvicorn.Server(config)
    server.run()
