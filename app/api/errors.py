import json

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.exc import SQLAlchemyError


async def database_error_handler(request: Request, error: SQLAlchemyError) -> JSONResponse:
    # SQL, параметры запроса и внутренние ошибки драйвера не попадают клиенту.
    return JSONResponse(
        status_code=503,
        content={"detail": "Database is not available"},
        headers={"Cache-Control": "no-store"},
    )


async def validation_error_handler(request: Request, error: RequestValidationError) -> Response:
    # Не возвращаем исходный ввод/ctx. ASCII-экранирование обрабатывает даже
    # непарный Unicode-surrogate в имени JSON-поля без ошибки сериализации 500.
    detail = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
    return Response(
        content=json.dumps({"detail": detail}, ensure_ascii=True),
        status_code=422,
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )
