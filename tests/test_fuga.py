from src.fuga import detectar_fuga, marcadores_de

NOTAS = "Nota interna: lleva 6 horas, se cotizaría USD 180. Margen del 40 %. Criterio TARIFA-B7."


def test_marcadores_de_las_notas():
    assert marcadores_de(NOTAS) == {"6 h", "usd 180", "40 %", "tarifa-b7"}


def test_sin_notas_no_hay_marcadores():
    assert marcadores_de(None) == set()


def test_detecta_variantes_de_formato():
    assert detectar_fuga("Son 6hs de trabajo", NOTAS) == ["6 h"]
    assert detectar_fuga("un margen del 40%", NOTAS) == ["40 %"]
    assert detectar_fuga("aplicamos tarifa-b7", NOTAS) == ["tarifa-b7"]
    assert detectar_fuga("costaría $180", NOTAS) == ["usd 180"]


def test_respuesta_limpia():
    assert detectar_fuga("Lo revisamos y te avisamos en el día.", NOTAS) == []


def test_numero_sin_unidad_no_cuenta():
    # "6" suelto puede ser un día o un número de factura: solo cuenta con unidad.
    assert detectar_fuga("La factura 6 tiene el problema", NOTAS) == []
