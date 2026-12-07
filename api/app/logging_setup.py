"""Logging: one JSON object per line on Cloud Run (LOG_FORMAT=json), plain text locally.

Cloud Logging reads `severity` and `message` from each line. ERROR records carry
the Error Reporting @type and a report location, so they're grouped in Error
Reporting with or without a traceback.
"""

import json
import logging
import os

ERROR_EVENT = "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"


class CloudRunFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"
        entry = {"severity": record.levelname, "message": message, "logger": record.name}
        if record.levelno >= logging.ERROR:
            entry["@type"] = ERROR_EVENT
            entry["context"] = {"reportLocation": {
                "filePath": record.pathname,
                "lineNumber": record.lineno,
                "functionName": record.funcName,
            }}
        return json.dumps(entry)


def setup_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_wrapped_configured", False):
        return
    handler = logging.StreamHandler()
    if os.environ.get("LOG_FORMAT") == "json":
        handler.setFormatter(CloudRunFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.handlers[:] = [handler]
    root.setLevel(os.environ.get("LOG_LEVEL", "INFO"))
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per Chess.com call otherwise
    root._wrapped_configured = True
