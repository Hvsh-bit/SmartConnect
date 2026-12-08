from pathlib import Path
from tempfile import TemporaryDirectory

from django.db import connections
from django.test.runner import DiscoverRunner


class PruebasConSQLiteEnDisco(DiscoverRunner):
    def run_tests(self, test_labels, **kwargs):
        base = connections["default"]
        if base.vendor != "sqlite" or base.settings_dict["TEST"]["NAME"]:
            return super().run_tests(test_labels, **kwargs)

        # La caché compartida del modo en memoria no usa el mismo timeout de escritura.
        with TemporaryDirectory(prefix="smartconnect-tests-") as carpeta:
            base.settings_dict["TEST"]["NAME"] = str(Path(carpeta) / "pruebas.sqlite3")
            try:
                return super().run_tests(test_labels, **kwargs)
            finally:
                base.settings_dict["TEST"]["NAME"] = None
