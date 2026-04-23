import os
from typing import Optional
from datetime import datetime, timezone
import logging
import logging.config
from uvicorn.config import LOGGING_CONFIG
import sys
from com.homedepot.magic_apron_assistant.constants import Constants
from com.homedepot.magic_apron_assistant.logging.LoggingMiddleWare import trace_id_var


class TraceIdFilter(logging.Filter):
    """Filter that adds traceId (mcvisId) to every log record globally."""

    def filter(self, record):
        record.traceId = trace_id_var.get()  # Get traceId from thread-local storage
        return True


# This will be used to disable Uvicorn's default access logging
class NoAccessFilter(logging.Filter):
    """Filter out access logs from Uvicorn's default logger"""
    def filter(self, record):
        # If this is a log from our middleware, let it through
        if getattr(record, 'custom_middleware_log', False):
            return True
        # If this is a standard Uvicorn access log, filter it out
        return False


class CustomAccessFormatter(logging.Formatter):
    """Formatter for access logs that preserves our middleware format"""

    def format(self, record: logging.LogRecord) -> str:
        # If the message is pre-formatted from our middleware, return it as is
        if isinstance(record.msg, str) and " - - - [" in record.msg and "HTTP/1.1" in record.msg:
            return record.msg

        # Otherwise format with a basic pattern (this shouldn't happen with our filter)
        return super().format(record)


class CustomAppFormatter(logging.Formatter):
    def formatTime(self, record, datefmt: Optional[str] = None) -> str:
        """Formats the time in the desired format."""
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
        return dt.strftime('%d/%b/%Y:%H:%M:%S +0000')

    def format(self, record: logging.LogRecord) -> str:
        """Formats the log record using the specified format string."""
        record.asctime = self.formatTime(record)

        # Retrieve traceId from extra fields
        trace_id = getattr(record, "traceId", record.__dict__.get("traceId", "UNKNOWN_TRACE_ID"))

        log_fmt = (
            f"Service: magic-apron-assistant | TraceId: {trace_id} | Severity: %(levelname)s | "
            f"[%(asctime)s] %(levelname)s %(name)s - %(message)s"
        )

        return logging.Formatter(log_fmt).format(record)

class LoggingConfig:
    @staticmethod
    def get_logging_configuration():
        config = LOGGING_CONFIG.copy()

        # Add our custom filters
        config["filters"] = {
            "no_access_filter": {
                "()": NoAccessFilter,
            },
            "trace_id_filter": {
                "()": TraceIdFilter,  # Inject traceId into logs
            }
        }

        # Override the default application formatter
        config["formatters"]["default"] = {
            "()": CustomAppFormatter
        }

        # Set the access formatter
        config["formatters"]["access"] = {
            "()": CustomAccessFormatter,
            "format": "%(message)s"
        }

        # Define log handlers
        if os.getenv("ENV") == "LOCAL":
            logging.info("Local configuration")
            root_path = "log/"
        else:
            logging.info("Non-Local configuration")
            root_path = "/var/log/"

        config["handlers"]["app"] = {
            "class": "logging.FileHandler",
            "formatter": "default",
            "filename": f"{root_path}magic-apron-assistant-app.log",
            "filters": ["trace_id_filter"],  # Add filter to inject traceId
        }

        config["handlers"]["access"] = {
            "class": "logging.FileHandler",
            "formatter": "access",
            "filename": f"{root_path}magic-apron-assistant-access.log",
            "filters": ["no_access_filter"],
        }

        config["handlers"]["console"] = {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "stream": sys.stdout,
            "filters": ["trace_id_filter"],  # Add filter to inject traceId
        }

        # Configure loggers
        config["loggers"] = {
            "uvicorn": {
                "handlers": ["console", "app"],
                "level": "INFO",
                "propagate": False
            },
            "uvicorn.access": {
                "handlers": ["access"],
                "level": "INFO",
                "propagate": False
            },
            "uvicorn.error": {
                "handlers": ["console", "app"],
                "level": "INFO",
                "propagate": False
            },
            # Add root logger so main script logs to application log
            "": {
                "handlers": ["console", "app"],
                "level": "INFO",
                "propagate": False
            }
        }

        config["disable_existing_loggers"] = False

        return config
