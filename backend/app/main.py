from app.env_bootstrap import load_repo_dotenv

load_repo_dotenv()

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.core.config import get_settings, mask_secret
from app.core.store import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    s = get_settings()
    base = s.openai_base_url or "(default OpenAI)"
    print(f"[agent] data_dir={s.data_dir}")
    print(f"[agent] openai_base_url={base}")
    print(f"[agent] openai_api_key={mask_secret(s.openai_api_key)}")
    print(f"[agent] default_model={s.default_model} enable_tools={s.enable_tools}")
    yield


app = FastAPI(title="Agent Platform", lifespan=lifespan)
s = get_settings()
origins = [o.strip() for o in s.cors_origins.split(",") if o.strip()]
if origins == ["*"]:
    allow_all = True
    origins = ["*"]
else:
    allow_all = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if not allow_all else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
