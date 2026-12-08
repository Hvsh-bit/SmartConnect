from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import close_old_connections, connections
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from .models import (
    Acceso, Autorizacion, CambioDuracion, CredencialRFID, Intento, Invitacion,
    Lector, Ocupacion, Persona, Terreno, VinculoTerreno, Vivienda,
)



@override_settings(DEBUG=False)
class PublicApiTests(APITestCase):
    def test_root_redirects_to_public_info(self):
        response = self.client.get("/")
        self.assertRedirects(response, "/api/info/")

    def test_info_is_public_json_object(self):
        response = self.client.get("/api/info/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/json; charset=utf-8")
        self.assertIn("Programación Back End".encode("utf-8"), response.content)
        self.assertEqual(response.json()["proyecto"], "SmartConnect")
        self.assertEqual(response.json()["asignatura"], "Programación Back End")
        self.assertIsInstance(response.json()["autor"], list)

    def test_unknown_url_uses_json_404(self):
        response = self.client.get("/api/no-existe/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Ruta no encontrada."})



def fixture():
    personas = {}
    for nombre in ("admin", "dueño", "residente", "trabajador", "externo", "operador"):
        usuario = get_user_model().objects.create_user(nombre, password="prueba-local-smartconnect")
        personas[nombre] = Persona.objects.create(nombre=nombre.capitalize(), usuario=usuario)

    terreno = Terreno.objects.create(nombre="Condominio Sol", administrador=personas["admin"])
    otro = Terreno.objects.create(nombre="Condominio Mar", administrador=personas["externo"])
    puerta = Acceso.objects.create(nombre="Portón principal", terreno=terreno)
    peatonal = Acceso.objects.create(nombre="Puerta peatonal", terreno=terreno)
    ajena = Acceso.objects.create(nombre="Portón externo", terreno=otro)
    vivienda = Vivienda.objects.create(nombre="Casa 1", terreno=terreno)
    otra_vivienda = Vivienda.objects.create(nombre="Casa 2", terreno=terreno)
    for persona, rol in [("dueño", "miembro"), ("residente", "miembro"), ("trabajador", "trabajador"), ("operador", "operador")]:
        VinculoTerreno.objects.create(persona=personas[persona], terreno=terreno, rol=rol)
    Ocupacion.objects.create(persona=personas["dueño"], vivienda=vivienda, rol="propietario_admin")
    Ocupacion.objects.create(persona=personas["residente"], vivienda=vivienda, rol="arrendatario")
    Autorizacion.objects.create(persona=personas["dueño"], acceso=puerta, puede_invitar=True)
    Autorizacion.objects.create(persona=personas["trabajador"], acceso=puerta)
    CredencialRFID.objects.create(persona=personas["trabajador"], uid="UID-ACTIVA")
    CredencialRFID.objects.create(persona=personas["trabajador"], uid="UID-BLOQUEADA", estado="bloqueada")
    Lector.objects.create(
        identificador="demo",
        clave_hash=sha256(b"secreto-lector-para-pruebas").hexdigest(),
        acceso=puerta,
    )
    return personas, terreno, otro, puerta, peatonal, ajena, vivienda, otra_vivienda


class ApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        (cls.personas, cls.terreno, cls.otro, cls.puerta, cls.peatonal,
         cls.ajena, cls.vivienda, cls.otra_vivienda) = fixture()
        cls.root = get_user_model().objects.create_superuser(
            "root", password="prueba-local-smartconnect",
        )

    def setUp(self):
        cache.clear()

    def as_user(self, nombre):
        self.client.force_authenticate(self.personas[nombre].usuario)

    def respuesta(self, response, status):
        self.assertEqual(response.status_code, status, response.content)
        return response.json() if status != 204 else None

    def invitar(self):
        self.as_user("dueño")
        return self.respuesta(self.client.post("/api/invitaciones/", {
            "nombre_invitado": "Camila Soto", "acceso": self.puerta.pk,
        }), 201)

    def canje(self, codigo, acceso=None):
        return self.respuesta(APIClient().post("/api/accesos/invitacion/", {
            "codigo_qr": codigo, "acceso": acceso or self.puerta.pk,
        }), 201)

    def test_jwt_login_renovacion_y_ruta_protegida(self):
        self.respuesta(self.client.get("/api/terrenos/"), 401)
        tokens = self.respuesta(self.client.post("/api/token/", {
            "username": "trabajador", "password": "prueba-local-smartconnect",
        }), 200)
        token = self.respuesta(self.client.post("/api/token/refresh/", {"refresh": tokens["refresh"]}), 200)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token["access"]}')
        lista = self.respuesta(self.client.get("/api/terrenos/"), 200)
        self.assertEqual([x["id"] for x in lista["results"]], [self.terreno.pk])

    def test_cruds_y_relaciones_protegidas(self):
        self.client.force_authenticate(self.root)
        nuevo = self.respuesta(self.client.post("/api/terrenos/", {
            "nombre": "Lote de prueba", "administrador": self.personas["admin"].pk,
        }), 201)
        for maestro, datos in (
            ("personas", {"terreno": nuevo["id"]}),
            ("viviendas", {"terreno": nuevo["id"]}),
            ("accesos", {"terreno": nuevo["id"]}),
        ):
            with self.subTest(maestro=maestro):
                base = f"/api/{maestro}/"
                self.respuesta(self.client.post(base, {"nombre": "ab", **datos}), 400)
                item = self.respuesta(self.client.post(base, {"nombre": "Dato prueba", **datos}), 201)
                ruta = f'{base}{item["id"]}/'
                self.respuesta(self.client.get(base), 200)
                self.respuesta(self.client.get(ruta), 200)
                self.assertEqual(self.respuesta(self.client.patch(ruta, {"nombre": "Editado"}), 200)["nombre"], "Editado")
                self.respuesta(self.client.delete(ruta), 204)
                self.respuesta(self.client.get(ruta), 404)
        ruta = f'/api/terrenos/{nuevo["id"]}/'
        self.respuesta(self.client.get(ruta), 200)
        self.respuesta(self.client.patch(ruta, {"nombre": "Terreno editado"}), 200)
        self.respuesta(self.client.delete(ruta), 204)
        self.respuesta(self.client.delete(f"/api/terrenos/{self.terreno.pk}/"), 409)

    def test_alcance_de_maestros_y_permisos_de_operador(self):
        self.as_user("operador")
        maestros = self.respuesta(self.client.get("/api/accesos/"), 200)
        self.assertEqual({r["id"] for r in maestros["results"]}, {self.puerta.pk, self.peatonal.pk})
        self.respuesta(self.client.get(f"/api/accesos/{self.ajena.pk}/"), 404)
        self.respuesta(self.client.patch(f"/api/accesos/{self.puerta.pk}/", {"nombre": "Cambio"}), 403)
        self.respuesta(self.client.post("/api/accesos/", {"terreno": self.otro.pk, "nombre": "Intraterreno"}), 403)
        self.respuesta(self.client.post("/api/terrenos/", {"nombre": "Nuevo lote"}), 403)
        self.as_user("dueño")
        self.respuesta(self.client.get(f"/api/viviendas/{self.otra_vivienda.pk}/"), 404)

    def test_asignacion_valida_duplicada_y_fuera_de_alcance(self):
        self.as_user("dueño")
        datos = {"persona": self.personas["trabajador"].pk, "vivienda": self.vivienda.pk, "rol": "arrendatario"}
        self.respuesta(self.client.post("/api/asignaciones/", datos), 400)
        datos["persona"] = self.personas["externo"].pk
        self.respuesta(self.client.post("/api/asignaciones/", datos), 400)
        datos["persona"] = self.personas["residente"].pk
        self.respuesta(self.client.post("/api/asignaciones/", datos), 400)
        datos["vivienda"] = self.otra_vivienda.pk
        self.respuesta(self.client.post("/api/asignaciones/", datos), 403)
        nuevo = Persona.objects.create(nombre="Miembro nuevo")
        VinculoTerreno.objects.create(persona=nuevo, terreno=self.terreno, rol="miembro")
        datos.update(persona=nuevo.pk, vivienda=self.vivienda.pk)
        self.respuesta(self.client.post("/api/asignaciones/", datos | {"rol": "propietario_admin"}), 403)
        item = self.respuesta(self.client.post("/api/asignaciones/", datos), 201)
        self.assertTrue(Ocupacion.objects.filter(id=item["id"]).exists())

    def test_uid_valida_lector_puerta_y_credencial(self):
        ruta = "/api/accesos/uid/"
        self.as_user("trabajador")
        self.respuesta(self.client.post(ruta, {"acceso": self.puerta.pk, "uid": "UID-ACTIVA"}), 401)
        cliente = APIClient()
        clave = {"HTTP_AUTHORIZATION": "Lector demo:secreto-lector-para-pruebas"}
        self.respuesta(cliente.post(ruta, {"acceso": self.peatonal.pk, "uid": "UID-ACTIVA"}, **clave), 403)
        for uid, esperado in [("uid-activa", "permitido"), ("UID-BLOQUEADA", "denegado"), ("NO-EXISTE", "denegado")]:
            resultado = self.respuesta(cliente.post(ruta, {"acceso": self.puerta.pk, "uid": uid}, **clave), 201)
            fila = Intento.objects.get(pk=resultado["intento_id"])
            self.assertEqual((resultado["resultado"], fila.resultado, fila.medio), (esperado, esperado, "uid"))
            self.assertEqual(fila.persona_id, None if uid == "NO-EXISTE" else self.personas["trabajador"].pk)

    def test_movil_identidad_permiso_y_errores_sin_evento(self):
        ruta = "/api/accesos/movil/"
        self.respuesta(self.client.post(ruta, {"acceso": self.puerta.pk}), 401)
        self.as_user("trabajador")
        self.respuesta(self.client.post(ruta, {}), 400)
        self.respuesta(self.client.post(ruta, {"acceso": 9999}), 404)
        self.respuesta(self.client.post(ruta, {"acceso": self.puerta.pk, "persona": self.personas["externo"].pk}), 400)
        self.assertEqual(Intento.objects.count(), 0)
        for puerta, esperado in [(self.puerta, "permitido"), (self.peatonal, "denegado")]:
            resultado = self.respuesta(self.client.post(ruta, {"acceso": puerta.pk}), 201)
            self.assertEqual(resultado["resultado"], esperado)
            self.assertEqual(Intento.objects.get(pk=resultado["intento_id"]).persona_id, self.personas["trabajador"].pk)
        self.assertFalse(Ocupacion.objects.filter(persona=self.personas["trabajador"]).exists())

    def test_invitaciones_autoridad_imagen_uso_y_privacidad(self):
        ruta = "/api/invitaciones/"
        info = {"acceso": self.puerta.pk, "nombre_invitado": "Camila Soto"}
        self.as_user("residente")
        self.respuesta(self.client.post(ruta, info), 403)
        self.as_user("dueño")
        self.respuesta(self.client.post(ruta, info | {"acceso": self.peatonal.pk}), 403)
        self.respuesta(self.client.post(ruta, info | {"duracion_minutos": 999}), 400)
        invitacion = self.invitar()
        qr = f'{ruta}{invitacion["id"]}/qr/'
        codigo = invitacion["codigo_qr"]
        imagen = self.client.get(qr)
        self.assertEqual(imagen.status_code, 200)
        self.assertEqual(imagen.headers["Content-Type"], "image/png")
        self.assertTrue(imagen.content.startswith(b"\x89PNG"))
        self.as_user("residente")
        self.respuesta(self.client.get(qr), 404)
        self.as_user("externo")
        self.respuesta(self.client.get(qr), 404)
        self.as_user("admin")
        self.assertEqual(self.client.get(qr).status_code, 200)
        self.assertEqual(self.canje(codigo, self.peatonal.pk)["resultado"], "denegado")
        self.assertIsNone(Invitacion.objects.get(pk=invitacion["id"]).usada_en)
        resultado = self.canje(codigo)
        self.assertEqual(resultado["persona"], {"nombre": "Camila Soto", "tipo": "invitado"})
        self.assertEqual(resultado["invitacion_estado"], "utilizada")
        fila = Intento.objects.get(pk=resultado["intento_id"])
        self.assertEqual((fila.invitacion_id, fila.solicitante_id, fila.nombre_invitado), (
            invitacion["id"], self.personas["dueño"].pk, "Camila Soto",
        ))
        for intento in (self.canje(codigo), self.canje("codigo-inexistente")):
            self.assertEqual(intento["resultado"], "denegado")
            self.assertNotIn("persona", intento)
        self.assertTrue(Intento.objects.filter(invitacion__isnull=True, medio="qr", persona__isnull=True).exists())

    def test_duracion_auditoria_expiracion_y_revocacion(self):
        inv = self.invitar()
        original = Invitacion.objects.get(id=inv["id"])
        self.assertEqual(original.vence_en - original.creada_en, timedelta(minutes=30))
        ajuste = f'/api/invitaciones/{inv["id"]}/duracion/'
        self.respuesta(self.client.patch(ajuste, {"duracion_minutos": 45}), 403)
        self.as_user("admin")
        self.respuesta(self.client.patch(f"/api/terrenos/{self.terreno.pk}/", {"duracion_invitaciones": 45}), 400)
        predeterminada = f"/api/terrenos/{self.terreno.pk}/duracion/"
        self.respuesta(self.client.patch(predeterminada, {"duracion_minutos": 0}), 400)
        self.respuesta(self.client.patch(predeterminada, {"duracion_minutos": 45}), 200)
        segunda = self.invitar()
        self.assertEqual(segunda["duracion_minutos"], 45)
        self.assertEqual(Invitacion.objects.get(id=inv["id"]).duracion_minutos, 30)
        self.as_user("admin")
        self.respuesta(self.client.patch(ajuste, {"duracion_minutos": 75}), 200)
        original.refresh_from_db()
        self.assertEqual(original.vence_en - original.creada_en, timedelta(minutes=75))
        self.assertEqual(original.codigo_qr, inv["codigo_qr"])
        self.assertEqual(list(CambioDuracion.objects.order_by("id").values_list("anterior", "nueva")), [(30, 45), (30, 75)])
        self.assertEqual(self.canje(inv["codigo_qr"])["resultado"], "permitido")
        self.respuesta(self.client.patch(ajuste, {"duracion_minutos": 90}), 409)
        Invitacion.objects.filter(pk=segunda["id"]).update(vence_en=timezone.now() - timedelta(seconds=5))
        self.assertEqual(self.canje(segunda["codigo_qr"])["motivo"], "Invitación vencida")
        self.respuesta(self.client.patch(f'/api/invitaciones/{segunda["id"]}/duracion/', {"duracion_minutos": 60}), 409)
        revocable = self.invitar()
        self.respuesta(self.client.post(f'/api/invitaciones/{revocable["id"]}/revocar/', {}), 200)
        self.assertEqual(self.canje(revocable["codigo_qr"])["motivo"], "Invitación revocada")

    def test_canje_usa_el_plazo_ajustado_con_el_mismo_codigo(self):
        invitacion = self.invitar()
        emision = timezone.now() - timedelta(minutes=10)
        Invitacion.objects.filter(pk=invitacion["id"]).update(
            creada_en=emision, vence_en=emision + timedelta(minutes=30),
        )
        self.as_user("admin")
        ajuste = self.respuesta(self.client.patch(
            f'/api/invitaciones/{invitacion["id"]}/duracion/', {"duracion_minutos": 5},
        ), 200)
        self.assertEqual(ajuste["codigo_qr"], invitacion["codigo_qr"])
        self.assertEqual(ajuste["estado"], "vencida")
        self.assertEqual(self.canje(invitacion["codigo_qr"])["motivo"], "Invitación vencida")

    def test_historial_paginado_solo_en_su_ambito(self):
        invitacion = self.invitar()
        derivado = self.canje(invitacion["codigo_qr"], self.ajena.pk)
        self.as_user("externo")
        historial = self.respuesta(self.client.get(f'/api/intentos/{derivado["intento_id"]}/'), 200)
        for atributo in ("nombre_invitado", "solicitante", "invitacion"):
            self.assertIsNone(historial[atributo])
        for _ in range(12):
            Intento.objects.create(
                acceso=self.puerta, medio="movil", resultado="permitido",
                persona=self.personas["trabajador"], motivo="Autorización vigente",
            )
        Intento.objects.create(
            acceso=self.puerta, medio="movil", resultado="denegado",
            persona=self.personas["residente"], motivo="Sin permiso para este acceso",
        )
        self.as_user("trabajador")
        lista = self.respuesta(self.client.get("/api/intentos/?ordering=id"), 200)
        self.assertEqual((lista["count"], len(lista["results"])), (12, 10))
        self.assertIsNotNone(lista["next"])
        otra = self.respuesta(self.client.get("/api/intentos/?ordering=id&page=2"), 200)
        self.assertEqual(len(otra["results"]), 2)
        invertida = self.respuesta(self.client.get("/api/intentos/?ordering=-id"), 200)
        self.assertEqual(invertida["results"][0]["id"], otra["results"][-1]["id"])
        self.respuesta(self.client.delete(f'/api/intentos/{lista["results"][0]["id"]}/'), 405)

    def test_limite_del_canje_publico(self):
        for _ in range(30):
            self.canje("codigo-desconocido")
        self.respuesta(APIClient().post("/api/accesos/invitacion/", {
            "acceso": self.puerta.pk, "codigo_qr": "codigo-desconocido",
        }), 429)
        self.assertEqual(Intento.objects.filter(medio="qr").count(), 30)


class ConcurrenciaTests(APITransactionTestCase):
    def test_solo_un_canje_simultaneo_y_dos_intentos(self):
        cache.clear()
        personas, _, _, puerta, *_ = fixture()
        cliente = APIClient()
        cliente.force_authenticate(personas["dueño"].usuario)
        invitacion = cliente.post("/api/invitaciones/", {
            "acceso": puerta.pk, "nombre_invitado": "Invitada prueba",
        })
        self.assertEqual(invitacion.status_code, 201, invitacion.content)
        codigo = invitacion.json()["codigo_qr"]
        barrera = Barrier(2, timeout=10)

        def canjear(_):
            close_old_connections()
            try:
                barrera.wait()
                respuesta = APIClient().post("/api/accesos/invitacion/", {
                    "acceso": puerta.pk, "codigo_qr": codigo,
                })
                return respuesta.status_code, respuesta.json()["resultado"]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as hilos:
            resultados = list(hilos.map(canjear, range(2)))
        self.assertCountEqual(resultados, [(201, "permitido"), (201, "denegado")])
        self.assertEqual(Intento.objects.filter(invitacion_id=invitacion.json()["id"]).count(), 2)
