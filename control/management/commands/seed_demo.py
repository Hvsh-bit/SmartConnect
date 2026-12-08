import os
import re
from hashlib import sha256

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from control.models import (
    Acceso, Autorizacion, CredencialRFID, Intento, Lector, Ocupacion,
    Persona, Terreno, VinculoTerreno, Vivienda,
)

CUENTAS = {
    "admin_demo": "Administradora Demo",
    "propietario_demo": "Propietario Demo",
    "residente_demo": "Residente Demo",
    "trabajador_demo": "Trabajador Demo",
    "operador_demo": "Operadora Demo",
    "externo_demo": "Administrador Externo Demo",
}


class Command(BaseCommand):
    help = "Prepara los maestros y escenarios de demostración de SmartConnect."

    def add_arguments(self, parser):
        parser.add_argument("--confirmar-demo", action="store_true", help="Confirma que la base remota es de demostración.")

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.PRODUCTION and not options["confirmar_demo"]:
            raise CommandError("Indica --confirmar-demo únicamente en una base de demostración.")

        password = os.getenv("DEMO_PASSWORD", "")
        clave = os.getenv("DEMO_READER_KEY", "")
        if len(password) < 12 or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", clave):
            raise CommandError("Configura DEMO_PASSWORD (12+ caracteres) y DEMO_READER_KEY (32-128 caracteres URL seguros).")

        personas = {usuario: self.cuenta(usuario, nombre, password) for usuario, nombre in CUENTAS.items()}
        self.usuario("super_demo", password, superusuario=True)
        terreno, _ = Terreno.objects.get_or_create(nombre="Condominio Demo", defaults={
            "administrador": personas["admin_demo"],
        })
        vivienda, _ = Vivienda.objects.get_or_create(terreno=terreno, nombre="Casa Demo 01")
        Vivienda.objects.get_or_create(terreno=terreno, nombre="Casa Demo 02")
        vehicular, _ = Acceso.objects.get_or_create(terreno=terreno, nombre="Portón vehicular")
        peatonal, _ = Acceso.objects.get_or_create(terreno=terreno, nombre="Puerta peatonal")

        self.escenarios(personas, terreno, vivienda, vehicular, peatonal, clave)
        self.maestros_adicionales(personas["externo_demo"])

        totales = ", ".join(
            f"{modelo._meta.verbose_name}={modelo.objects.count()}"
            for modelo in (Persona, Terreno, Vivienda, Acceso, Intento)
        )
        self.stdout.write(self.style.SUCCESS(f"Semillas verificadas. {totales}"))
        self.stdout.write(f"Accesos demo: vehicular={vehicular.pk}, peatonal={peatonal.pk}. Lector: lector-demo.")

    def usuario(self, username, password, superusuario=False):
        usuarios = get_user_model().objects
        usuario = usuarios.filter(username=username).first()
        if usuario is None:
            if superusuario:
                return usuarios.create_superuser(username=username, password=password)
            return usuarios.create_user(username=username, password=password)
        if usuario.is_superuser != superusuario:
            raise CommandError(f"La cuenta {username} ya existe con un tipo diferente.")
        return usuario

    def cuenta(self, username, nombre, password):
        usuario = self.usuario(username, password)
        persona, _ = Persona.objects.get_or_create(usuario=usuario, defaults={"nombre": nombre})
        return persona

    def escenarios(self, personas, terreno, vivienda, vehicular, peatonal, clave):
        for usuario, rol in (
            ("propietario_demo", "miembro"), ("residente_demo", "miembro"),
            ("trabajador_demo", "trabajador"), ("operador_demo", "operador"),
        ):
            VinculoTerreno.objects.get_or_create(persona=personas[usuario], terreno=terreno, defaults={"rol": rol})
        Ocupacion.objects.get_or_create(persona=personas["propietario_demo"], vivienda=vivienda, defaults={"rol": "propietario_admin"})
        Ocupacion.objects.get_or_create(persona=personas["residente_demo"], vivienda=vivienda, defaults={"rol": "arrendatario"})
        Autorizacion.objects.get_or_create(persona=personas["propietario_demo"], acceso=vehicular, defaults={"puede_invitar": True})
        Autorizacion.objects.get_or_create(persona=personas["residente_demo"], acceso=peatonal)
        trabajador = personas["trabajador_demo"]
        Autorizacion.objects.get_or_create(persona=trabajador, acceso=vehicular)
        CredencialRFID.objects.get_or_create(uid="DEMO-ACTIVA", defaults={"persona": trabajador})
        CredencialRFID.objects.get_or_create(uid="DEMO-BLOQUEADA", defaults={"persona": trabajador, "estado": "bloqueada"})
        lector, _ = Lector.objects.get_or_create(
            identificador="lector-demo", defaults={"acceso": vehicular, "clave_hash": sha256(clave.encode()).hexdigest()},
        )
        if lector.acceso_id != vehicular.pk or lector.clave_hash != sha256(clave.encode()).hexdigest():
            raise CommandError("lector-demo ya existe con otra clave o acceso. Conserva el .env usado al sembrar.")

        for numero in range(1, 26):
            Intento.objects.get_or_create(
                acceso=vehicular, persona=trabajador, medio="movil",
                motivo=f"Autorización vigente (semilla {numero:02d})",
                defaults={"resultado": "permitido"},
            )

    def maestros_adicionales(self, administrador):
        for numero in range(2, 101):
            terreno, _ = Terreno.objects.get_or_create(
                nombre=f"Terreno Demo {numero:03d}", defaults={"administrador": administrador},
            )
            vivienda, _ = Vivienda.objects.get_or_create(terreno=terreno, nombre=f"Vivienda Demo {numero:03d}")
            Acceso.objects.get_or_create(terreno=terreno, nombre=f"Portón Demo {numero:03d}")
            if numero <= 95:
                persona, _ = Persona.objects.get_or_create(
                    nombre=f"Habitante Demo {numero:03d}", usuario=None,
                )
                VinculoTerreno.objects.get_or_create(persona=persona, terreno=terreno, defaults={"rol": "miembro"})
                Ocupacion.objects.get_or_create(persona=persona, vivienda=vivienda, defaults={"rol": "propietario"})
