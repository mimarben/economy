from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response as FastAPIResponse

from utils.i18n import _, is_message_key
# Setup logging
from services.logs.logger_service import setup_logger


_VALIDATION_MESSAGE_KEYS = {
    "missing": "VALIDATION_REQUIRED",
    "string_too_short": "VALIDATION_TOO_SHORT",
    "string_too_long": "VALIDATION_TOO_LONG",
    "value_error.email": "VALIDATION_INVALID_EMAIL",
    "int_parsing": "VALIDATION_INVALID_TYPE",
    "float_parsing": "VALIDATION_INVALID_TYPE",
    "bool_parsing": "VALIDATION_INVALID_TYPE",
    "string_type": "VALIDATION_INVALID_TYPE",
    "int_type": "VALIDATION_INVALID_TYPE",
    "float_type": "VALIDATION_INVALID_TYPE",
    "bool_type": "VALIDATION_INVALID_TYPE",
    "greater_than": "VALIDATION_OUT_OF_RANGE",
    "greater_than_equal": "VALIDATION_OUT_OF_RANGE",
    "less_than": "VALIDATION_OUT_OF_RANGE",
    "less_than_equal": "VALIDATION_OUT_OF_RANGE",
    "extra_forbidden": "VALIDATION_EXTRA_FIELD",
    "json_invalid": "VALIDATION_INVALID_JSON",
}


class Response:
    @staticmethod
    def _message_key(message, fallback_key: str) -> str:
        key = getattr(message, "key", message)
        return key if isinstance(key, str) and is_message_key(key) else fallback_key

    @staticmethod
    def _message(message, fallback_key: str) -> dict:
        result = {"message": Response._message_key(message, fallback_key)}
        if result["message"] == getattr(message, "key", None) and (params := getattr(message, "params", None)):
            result["message_params"] = params
        return result

    @staticmethod
    def _message_text(message, fallback_key: str) -> str:
        if isinstance(message, str):
            message_key = getattr(message, "key", message)
            if is_message_key(message_key):
                return str(message) if hasattr(message, "key") else _(message_key)
        return _(fallback_key)

    @staticmethod
    def _validation_errors(errors: list) -> list[dict[str, str]]:
        messages = []
        for error in errors:
            location = error.get("loc", ())
            field = ".".join(str(part) for part in location if part not in {"body", "query", "path", "header", "cookie"})
            message_key = _VALIDATION_MESSAGE_KEYS.get(error.get("type"), "VALIDATION_INVALID")
            messages.append({"field": field, "message": message_key})
        return messages

    @staticmethod
    def _json(payload: dict, status_code: int, headers: dict | None = None):
        if status_code == 204:
            return FastAPIResponse(status_code=status_code, headers=headers)
        return JSONResponse(
            content=jsonable_encoder(payload),
            status_code=status_code,
            headers=headers,
        )

    @staticmethod
    def error(error: str, details, status_code: int, name: str = None, headers: dict | None = None):
        logger = setup_logger(name or "default_error_source")  # Use a default if name is None
        error_key = Response._message_key(error, "INTERNAL_ERROR")
        logger.error("Error: %s", _(error_key))

        # Server errors: log the raw cause, never leak it to the client.
        if status_code >= 500:
            logger.error("Internal error details: %r", details)
            details = _(error_key)
            return Response._json({
                "response": error_key,
                "details": details,
                "message": error_key,
            }, status_code, headers)

        validation = None
        if isinstance(details, list):
            validation = Response._validation_errors(details)
            message = {"message": error_key}
            details = "\n".join(
                f'{item["field"]}: {_(item["message"])}' if item["field"] else str(_(item["message"]))
                for item in validation
            ) or _("VALIDATION_ERROR")
        else:
            source = details if Response._message_key(details, "NONE") != "NONE" else error
            message = Response._message(source, error_key)
            details = Response._message_text(details, error_key)
        return Response._json({
            "response": error_key,
            "details": details,
            **message,
            **({"validation": validation} if validation else {}),
        }, status_code, headers)

    @staticmethod
    def ok(response, details: str, status_code: int, name: str = None):
        logger = setup_logger(name or "default_ok_source")  # Use a default if name is None
        localized_details = Response._message_text(details, "UNEXPECTED_ERROR")
        logger.info("Response: %s", localized_details)
        return Response._json({
            "response": response,
            "details": localized_details,
            **Response._message(details, "UNEXPECTED_ERROR"),
        }, status_code)

    @staticmethod
    def ok_data(response: str, details: str, status_code: int, name: str = None):
        """Alias of Response.ok, kept for backwards compatibility with existing callers."""
        return Response.ok(response, details, status_code, name)

    @staticmethod
    def ok_message(details: str, status_code: int, name: str = None):
        return Response.ok(None, details, status_code, name or "default_message_source")
