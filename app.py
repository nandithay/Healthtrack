"""Flask CLI entry point: ``flask --app app run``."""

from healthtrack.web import create_app

app = create_app()
