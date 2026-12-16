"""WSGI entry point, served by waitress:

    waitress-serve --listen=127.0.0.1:8091 config.wsgi:application
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()
