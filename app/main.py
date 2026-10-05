from fastapi import FastAPI

app = FastAPI(title="NextMic")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
