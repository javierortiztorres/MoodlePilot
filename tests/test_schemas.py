# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests para validación y normalización del CSV de usuarios"""
import pytest
from automations.users.schemas import (
    UserRow, normalizar_username, normalizar_nombre,
    normalizar_apellido, normalizar_mail, _es_dni, _es_pasaporte
)


class TestNormalizarUsername:
    def test_dni_sin_puntos(self):
        assert normalizar_username("12345678") == "12345678"

    def test_dni_con_puntos(self):
        assert normalizar_username("12.345.678") == "12345678"

    def test_dni_con_espacios(self):
        assert normalizar_username("12 345 678") == "12345678"

    def test_dni_con_guion(self):
        assert normalizar_username("1234-5678") == "12345678"

    def test_pasaporte_ya_limpio(self):
        assert normalizar_username("ab123456") == "ab123456"

    def test_pasaporte_mayusculas(self):
        assert normalizar_username("AB123456") == "ab123456"

    def test_pasaporte_con_guiones(self):
        assert normalizar_username("AB-123.456") == "ab123456"

    def test_pasaporte_con_espacios(self):
        assert normalizar_username("AB 123456") == "ab123456"


class TestNormalizarNombre:
    def test_minusculas(self):
        assert normalizar_nombre("juan pablo") == "Juan Pablo"

    def test_mayusculas(self):
        assert normalizar_nombre("JUAN PABLO") == "Juan Pablo"

    def test_mixto(self):
        assert normalizar_nombre("juAN pABLO") == "Juan Pablo"

    def test_una_palabra(self):
        assert normalizar_nombre("ANA") == "Ana"

    def test_con_espacios_extra(self):
        assert normalizar_nombre("  María  ") == "María"


class TestNormalizarApellido:
    def test_minusculas(self):
        assert normalizar_apellido("pérez") == "PÉREZ"

    def test_mixto(self):
        assert normalizar_apellido("García López") == "GARCÍA LÓPEZ"

    def test_ya_mayusculas(self):
        assert normalizar_apellido("MARTINEZ") == "MARTINEZ"


class TestNormalizarMail:
    def test_mayusculas(self):
        assert normalizar_mail("Juan@TEST.COM") == "juan@test.com"

    def test_espacios(self):
        assert normalizar_mail("  juan@test.com  ") == "juan@test.com"


class TestEsDni:
    def test_7_digitos(self):
        assert _es_dni("1234567") is True

    def test_8_digitos(self):
        assert _es_dni("12345678") is True

    def test_6_digitos(self):
        assert _es_dni("123456") is False

    def test_con_letras(self):
        assert _es_dni("1234567a") is False


class TestEsPasaporte:
    def test_valido(self):
        assert _es_pasaporte("ab123456") is True

    def test_solo_digitos(self):
        assert _es_pasaporte("12345678") is False

    def test_muy_corto(self):
        assert _es_pasaporte("ab123") is False

    def test_muy_largo(self):
        assert _es_pasaporte("ab" * 15) is False


class TestUserRowValidate:
    def _user(self, **kwargs):
        defaults = dict(
            username="12345678", password="Pass1234!",
            nombre="Juan", apellido="PÉREZ", mail="juan@test.com"
        )
        defaults.update(kwargs)
        return UserRow(**defaults)

    def test_valido(self):
        assert self._user().validate() is None

    def test_username_invalido(self):
        assert self._user(username="abc").validate() is not None

    def test_mail_invalido(self):
        assert self._user(mail="no-es-mail").validate() is not None

    def test_password_corta_manual(self):
        # Password ingresada manualmente y corta -> error
        assert self._user(password="1234", password_autogenerada=False).validate() is not None

    def test_password_corta_autogenerada(self):
        # Password autogenerada (DNI de 7 dígitos) -> no debe fallar por longitud
        assert self._user(username="1234567", password="1234567",
                          password_autogenerada=True).validate() is None

    def test_nombre_vacio(self):
        assert self._user(nombre="").validate() is not None

    def test_apellido_vacio(self):
        assert self._user(apellido="").validate() is not None

    def test_dni_7_digitos(self):
        assert self._user(username="1234567").validate() is None

    def test_pasaporte_valido(self):
        assert self._user(username="ab123456").validate() is None

    def test_password_autogenerada_usa_username(self):
        user = self._user(username="12345678", password="12345678", password_autogenerada=True)
        assert user.validate() is None
        assert user.password == user.username
