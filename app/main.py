from fastapi import FastAPI

from app.api import auth, tasks


def create_app() -> FastAPI:
    app = FastAPI(title="Subscription Cancellation Agent")
    app.include_router(auth.router)
    app.include_router(tasks.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
