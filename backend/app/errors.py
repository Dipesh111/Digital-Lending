"""Every error has the same shape: a stable code, a message for people, and the wrong fields if there are any."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .rules import inr

log = logging.getLogger("app")


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def not_found(what: str) -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} was not found.")


def answer(status: int, code: str, message: str, headers=None, **extra) -> JSONResponse:
    return JSONResponse({"code": code, "message": message, **extra}, status, headers=headers)


def field_message(e: dict) -> str:
    if e["type"] == "missing" or e["type"] == "string_too_short":
        return "This is needed."
    ctx = e.get("ctx", {})
    if e["type"] == "greater_than_equal":
        return f"Use {inr(ctx['ge'])[1:]} or more."
    if e["type"] == "less_than_equal":
        return f"Use {inr(ctx['le'])[1:]} or less."
    if e["type"] == "string_too_long":
        return f"Use {ctx['max_length']} characters or fewer."
    if e["type"].startswith("int"):
        return "Enter a whole number."
    if e["type"].startswith("date"):
        return "Enter a valid date."
    return e["msg"].removeprefix("Value error, ")


def install(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def known(_: Request, e: AppError):
        return answer(e.status, e.code, e.message, **e.extra)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError):
        fields = {}
        for x in e.errors():
            fields.setdefault(str(x["loc"][-1]), field_message(x))
        return answer(422, "VALIDATION_FAILED", "Check the highlighted fields.", fields=fields)

    @app.exception_handler(HTTPException)
    async def http(_: Request, e: HTTPException):
        codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        return answer(e.status_code, codes.get(e.status_code, "ERROR"), str(e.detail), headers=e.headers)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, e: Exception):
        log.error("Unexpected error", exc_info=e)
        return answer(500, "INTERNAL_ERROR", "Something went wrong on our side.")
