from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from routers.auth_router import router as auth_router
from routers.department_router import router as department_router
from routers.service_router import router as service_router
from routers.admin_user_router import router as admin_user_router
from routers.admin_department_router import router as admin_department_router
from routers.admin_service_router import router as admin_service_router
from routers.upload_router import router as upload_router
from routers.admin_credential_router import router as admin_credential_router
from routers.admin_activity_router import router as admin_activity_router
from services import seed_services, upload_services
from utils.config import settings


app = FastAPI(title="Hotel Department Portal")

from fastapi import Request
from fastapi.responses import JSONResponse
import traceback

@app.exception_handler(Exception)
async def show_error(request: Request, exc: Exception):
    # TEMPORARY: shows the real error. Remove after fixing.
    traceback.print_exc()
    return JSONResponse(status_code=500, content={
        "error": f"{type(exc).__name__}: {exc}",
        "where": traceback.format_exc().strip().splitlines()[-6:],
    })


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth_router)
app.include_router(department_router)
app.include_router(service_router)
app.include_router(admin_user_router)
app.include_router(admin_department_router)
app.include_router(admin_service_router)
app.include_router(upload_router)
app.include_router(admin_credential_router)
app.include_router(admin_activity_router)

# Card pictures uploaded by the admin (department + service cards)
upload_services.ensure_dir()
app.mount(settings.UPLOAD_URL_PREFIX, StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}


@app.on_event("startup")
def startup():
    # tables + first admin + the 10 departments + example services; safe to run every start
    seed_services.run()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=settings.PORT)
