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
from routers.org_chart_router import router as org_chart_router
from routers.roster_router import router as roster_router
from routers.collateral_router import router as collateral_router
from routers.hr_docs_router import router as hr_docs_router
from services import collateral_services, seed_services, upload_services
from utils.config import settings


app = FastAPI(title="Hotel Department Portal")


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
app.include_router(org_chart_router)
app.include_router(roster_router)
app.include_router(collateral_router)
app.include_router(hr_docs_router)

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
    # On-site collateral hub: first Dropbox sync now, then every COLLATERAL_SYNC_MINUTES (runs in the background)
    collateral_services.start_scheduler()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=settings.PORT)