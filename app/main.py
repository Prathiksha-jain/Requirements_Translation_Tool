"""Local engineering translation prototype."""
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from app.api.pdf import router as pdf_router
from app.documents.jobs import PdfJobManager
from app.api.prototype import router as prototype_router
from app.web.prototype import PrototypeTranslator
from app.domain.enums import LANGUAGE_NAMES

from app.api.translation import router as translation_router
from app.config import PROJECT_ROOT, Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else get_settings()
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.pdf_jobs.start()
        try:
            yield
        finally:
            application.state.pdf_jobs.close()
    application = FastAPI(
        title=settings.app_name, debug=settings.debug, docs_url=None, redoc_url=None, lifespan=lifespan
    )
    templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))
    application.state.prototype = PrototypeTranslator(settings)
    application.state.pdf_jobs = PdfJobManager(settings, application.state.prototype)
    application.mount("/static", StaticFiles(directory=str(PROJECT_ROOT / "static")), name="static")

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "application": settings.app_name}

    @application.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"application_name": settings.app_name, "languages": LANGUAGE_NAMES},
        )

    application.include_router(translation_router)
    application.include_router(prototype_router)
    application.include_router(pdf_router)
    return application


app = create_app()
