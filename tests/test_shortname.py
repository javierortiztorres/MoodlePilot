# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests para la generación de nombres cortos de aulas"""
import pytest
from automations.courses.shortname import generate_shortname, siglas_carrera, abrev_materia


class TestSiglasCarrera:
    def test_ingenieria_sistemas(self):
        assert siglas_carrera("Ingeniería en Sistemas") == "IS"

    def test_licenciatura_administracion(self):
        assert siglas_carrera("Licenciatura en Administración") == "LA"

    def test_ingenieria_civil(self):
        assert siglas_carrera("Ingeniería Civil") == "IC"

    def test_omite_articulos(self):
        assert siglas_carrera("de la carrera de Sistemas") == "CS"

    def test_una_palabra(self):
        assert siglas_carrera("Sistemas") == "S"


class TestAbrevMateria:
    def test_programacion_1(self):
        assert abrev_materia("Programación 1") == "PRO1"

    def test_calculo_2(self):
        assert abrev_materia("Cálculo 2") == "CAL2"

    def test_matematica(self):
        assert abrev_materia("Matemática") == "MAT"

    def test_resistencia_materiales(self):
        assert abrev_materia("Resistencia de Materiales") == "RES"

    def test_omite_articulo_al_inicio(self):
        assert abrev_materia("La Química") == "QUI"

    def test_nombre_corto(self):
        assert abrev_materia("Física") == "FIS"


class TestGenerateShortname:
    def test_ejemplo_fi_sistemas(self):
        result = generate_shortname(
            sede="FI", carrera="Ingeniería en Sistemas",
            cohorte="2024", materia="Programación 1", comision="A"
        )
        assert result == "FI_IS_2024_PRO1_A"

    def test_ejemplo_frsf_con_dpto(self):
        result = generate_shortname(
            sede="FRSF", carrera="Ingeniería Civil",
            cohorte="2023", materia="Resistencia de Materiales",
            dpto="IC"
        )
        assert result == "FRSF_IC_IC_2023_RES"

    def test_ejemplo_frc_sin_dpto(self):
        result = generate_shortname(
            sede="FRC", carrera="Licenciatura en Administración",
            cohorte="2024", materia="Matemática"
        )
        assert result == "FRC_LA_2024_MAT"

    def test_sin_comision(self):
        result = generate_shortname(
            sede="FI", carrera="Ingeniería en Sistemas",
            cohorte="2024", materia="Programación 1"
        )
        assert result == "FI_IS_2024_PRO1"

    def test_mayusculas_forzadas(self):
        result = generate_shortname(
            sede="fi", carrera="ingeniería en sistemas",
            cohorte="2024", materia="programación 1"
        )
        assert result == "FI_IS_2024_PRO1"
