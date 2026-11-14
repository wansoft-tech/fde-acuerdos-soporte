import pytest

from src.contratos import TipoError
from src.precios import ModeloSinPrecio, precio_de
from src.proveedores import crear_proveedor, traducir_error_gemini


def error_gemini(codigo: int, mensaje: str):
    from google.genai import errors

    cuerpo = {"error": {"code": codigo, "message": mensaje, "status": "X"}}
    clase = errors.ServerError if codigo >= 500 else errors.ClientError
    return clase(codigo, cuerpo)


@pytest.mark.parametrize("codigo, mensaje, tipo", [
    (429, "Resource exhausted", TipoError.limite_de_uso),
    (400, "API key not valid. Please pass a valid API key.", TipoError.clave_invalida),
    (403, "Permission denied", TipoError.clave_invalida),
    (404, "models/x is not found", TipoError.modelo_no_disponible),
    (503, "Unavailable", TipoError.error_proveedor),
])
def test_traduce_errores_http_de_gemini(codigo, mensaje, tipo):
    assert traducir_error_gemini(error_gemini(codigo, mensaje)).tipo == tipo


def test_traduce_falta_de_conexion():
    class ConnectError(Exception):  # misma jerarquía que httpx / httpx2
        pass

    class TransportError(Exception):
        pass

    class ErrorDeRed(ConnectError, TransportError):
        pass

    assert traducir_error_gemini(ErrorDeRed("sin red")).tipo == TipoError.sin_conexion


def test_modelo_sin_precio_falla_antes_de_llamar():
    with pytest.raises(ModeloSinPrecio):
        precio_de("modelo-inventado")


def test_gemini_sin_clave_da_error_claro(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from src.proveedores import ErrorProveedor

    with pytest.raises(ErrorProveedor) as exc:
        crear_proveedor("gemini")
    assert exc.value.tipo == TipoError.clave_invalida
